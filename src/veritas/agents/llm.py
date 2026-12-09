"""Groq OpenAI-compatible LLM client, JSON repair loop, telemetry, and FakeLLMClient."""

from __future__ import annotations

import inspect
import json
import logging
import re
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol, TypeVar, runtime_checkable

import openai
from pydantic import BaseModel, Field, SecretStr, ValidationError

from veritas.config import Settings, get_settings
from veritas.schemas.debate import AgentRole

logger = logging.getLogger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)

_ANALYST_ROLES: frozenset[str] = frozenset({"catalyst", "forensic", "red_team"})
_VALID_ROLES: frozenset[str] = _ANALYST_ROLES | frozenset({"chair"})
_RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})

# Groq published per-1M token pricing (USD): (input_per_1m, output_per_1m)
GROQ_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "llama-3.1-8b-instant": (0.05, 0.08),
    "llama-3.3-70b-versatile": (0.59, 0.79),
}
DEFAULT_GROQ_PRICING_PER_1M: tuple[float, float] = (0.59, 0.79)

_FENCED_OBJECT_RE = re.compile(
    r"```(?:json)?\s*\n?(\{.*\})\s*\n?```",
    re.IGNORECASE | re.DOTALL,
)
_FENCED_GENERIC_RE = re.compile(
    r"```(?:json)?\s*\n?(.*?)\n?```",
    re.IGNORECASE | re.DOTALL,
)
_BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9._-]+", re.IGNORECASE)
_GROQ_KEY_RE = re.compile(r"gsk_[A-Za-z0-9_-]+")


class LLMConfigurationError(RuntimeError):
    """Raised when required LLM credentials or client configuration are missing/invalid."""


class LLMInvocationError(RuntimeError):
    """Raised when an LLM request fails after retries or returns an unusable API response."""


class LLMJsonParseError(LLMInvocationError):
    """Raised when LLM output fails JSON parsing or Pydantic schema validation after repair."""


class LLMResponse(BaseModel):
    """Normalized LLM output and per-call telemetry."""

    content: str
    model: str
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)


@runtime_checkable
class LLMClient(Protocol):
    """Protocol implemented by live Groq and deterministic fake LLM clients."""

    def complete_json(
        self,
        *,
        role: AgentRole,
        system_prompt: str,
        user_prompt: str,
        response_model: type[TModel],
        model: str | None = None,
        temperature: float = 0.2,
    ) -> tuple[TModel, LLMResponse]:
        """Execute a structured JSON completion and return validated model + telemetry."""
        ...


def estimate_groq_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Estimate USD inference cost from Groq per-1M input/output token rates."""
    safe_prompt = max(0, prompt_tokens)
    safe_completion = max(0, completion_tokens)
    input_rate, output_rate = GROQ_MODEL_PRICING_PER_1M.get(model, DEFAULT_GROQ_PRICING_PER_1M)
    cost = (safe_prompt / 1_000_000.0) * input_rate + (
        safe_completion / 1_000_000.0
    ) * output_rate
    return round(cost, 10)


def _resolve_model_for_role(
    role: AgentRole,
    settings: Settings,
    override_model: str | None,
) -> str:
    """Resolve model name from explicit override or agent role routing."""
    if role not in _VALID_ROLES:
        raise ValueError(f"Unsupported agent role: {role!r}")
    if override_model is not None and override_model.strip():
        return override_model.strip()
    if role == "chair":
        return settings.groq_chair_model
    return settings.groq_analyst_model


def _ensure_json_instruction(system_prompt: str, user_prompt: str) -> str:
    """Ensure Groq's json_object constraint is met ('json' must appear in messages)."""
    if "json" in system_prompt.lower() or "json" in user_prompt.lower():
        return system_prompt
    if system_prompt.strip():
        return f"{system_prompt.rstrip()}\n\nRespond with a valid JSON object only."
    return "Respond with a valid JSON object only."


def _extract_json_text(raw: str) -> str:
    """Extract JSON payload defensively, stripping optional markdown code fences."""
    text = raw.strip()
    if not text:
        return ""
    if (text.startswith("{") and text.endswith("}")) or (
        text.startswith("[") and text.endswith("]")
    ):
        return text

    first_brace = text.find("{")
    fence_pos = text.find("```")
    if fence_pos != -1 and (first_brace == -1 or fence_pos < first_brace):
        tail = text[fence_pos:]
        generic_match = _FENCED_GENERIC_RE.search(tail)
        if generic_match:
            inner = generic_match.group(1).strip()
            if inner:
                try:
                    json.loads(inner)
                    return inner
                except json.JSONDecodeError:
                    pass
        obj_match = _FENCED_OBJECT_RE.search(tail)
        if obj_match:
            inner = obj_match.group(1).strip()
            if inner:
                return inner
        if generic_match:
            inner = generic_match.group(1).strip()
            if inner:
                return inner

    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        return text[first_brace : last_brace + 1].strip()

    return text


def _build_repair_prompt(response_model: type[BaseModel], error: Exception) -> str:
    """Build deterministic schema-repair instruction from exact validation failure."""
    schema_json = json.dumps(response_model.model_json_schema(), indent=2)
    return (
        "Your previous response failed JSON/schema validation.\n\n"
        f"Exact validation error:\n{error}\n\n"
        f"Required JSON schema for {response_model.__name__}:\n{schema_json}\n\n"
        "Return ONLY a corrected valid JSON object conforming strictly to the schema."
    )


def _sanitize_error_text(text: str, secret: str | None = None) -> tuple[str, bool]:
    """Redact API keys and Bearer tokens from error strings; report if explicit secret matched."""
    had_secret = False
    cleaned = text
    if secret and secret in cleaned:
        cleaned = cleaned.replace(secret, "[REDACTED]")
        had_secret = True
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", cleaned)
    cleaned = _GROQ_KEY_RE.sub("[REDACTED_GROQ_KEY]", cleaned)
    return cleaned, had_secret


def _is_retryable_error(exc: Exception) -> bool:
    """Identify transient rate-limit (429), 5xx, timeout, and connection failures."""
    if isinstance(
        exc,
        (
            openai.RateLimitError,
            openai.InternalServerError,
            openai.APIConnectionError,
            openai.APITimeoutError,
        ),
    ):
        return True
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and status in _RETRYABLE_STATUS_CODES


def _validate_payload[T: BaseModel](raw: Any, response_model: type[T]) -> tuple[T, str]:
    """Validate raw string, dict, or BaseModel against response_model."""
    if isinstance(raw, str):
        extracted = _extract_json_text(raw)
        parsed = response_model.model_validate_json(extracted)
        return parsed, extracted
    parsed = response_model.model_validate(raw)
    return parsed, parsed.model_dump_json()


class GroqLLMClient:
    """OpenAI-compatible Groq client reusing one OpenAI instance with backoff and repair."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        client: Any | None = None,
        timeout: float = 30.0,
        max_retries: int = 2,
        base_backoff_seconds: float = 0.5,
        sleep_fn: Callable[[float], None] | None = None,
        clock_fn: Callable[[], float] | None = None,
    ) -> None:
        if timeout <= 0:
            raise LLMConfigurationError("timeout must be positive.")
        if max_retries < 0:
            raise LLMConfigurationError("max_retries must be >= 0.")
        if base_backoff_seconds < 0:
            raise LLMConfigurationError("base_backoff_seconds must be >= 0.")

        self._settings = settings or get_settings()
        raw_base_url = base_url if base_url is not None else self._settings.groq_base_url
        self._base_url = raw_base_url.strip()
        if not self._base_url:
            raise LLMConfigurationError("Groq base_url must not be empty.")

        self._timeout = float(timeout)
        self._max_retries = max_retries
        self._base_backoff_seconds = float(base_backoff_seconds)
        self._sleep_fn = sleep_fn
        self._clock_fn = clock_fn

        raw_key = ""
        if api_key is not None:
            raw_key = api_key.strip()
        elif self._settings.has_groq_key() and self._settings.groq_api_key is not None:
            raw_key = self._settings.groq_api_key.get_secret_value().strip()

        self._api_key_secret: SecretStr | None = SecretStr(raw_key) if raw_key else None
        self._has_key = bool(raw_key)

        if client is not None:
            self._client = client
        else:
            if not raw_key:
                raise LLMConfigurationError(
                    "GROQ_API_KEY is not configured. Set GROQ_API_KEY in the environment or .env."
                )
            try:
                # Disable inner SDK retries so backoff timing uses this client's retry policy.
                self._client = openai.OpenAI(
                    base_url=self._base_url,
                    api_key=raw_key,
                    timeout=self._timeout,
                    max_retries=0,
                )
            except openai.OpenAIError as exc:
                sanitized, _ = _sanitize_error_text(str(exc), raw_key)
                raise LLMConfigurationError(
                    f"Failed to initialize Groq OpenAI client: {sanitized}"
                ) from None

    def __repr__(self) -> str:
        return (
            "GroqLLMClient("
            f"base_url={self._base_url!r}, "
            f"analyst_model={self._settings.groq_analyst_model!r}, "
            f"chair_model={self._settings.groq_chair_model!r}, "
            f"configured={self._has_key}"
            ")"
        )

    def _sleep(self, seconds: float) -> None:
        if self._sleep_fn is not None:
            self._sleep_fn(seconds)
        else:
            time.sleep(seconds)

    def _now(self) -> float:
        return float(self._clock_fn() if self._clock_fn is not None else time.perf_counter())

    def _secret_value(self) -> str | None:
        if self._api_key_secret is None:
            return None
        return self._api_key_secret.get_secret_value()

    def _create_completion_with_retry(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
    ) -> Any:
        secret = self._secret_value()
        for attempt in range(self._max_retries + 1):
            try:
                return self._client.chat.completions.create(
                    model=model,
                    messages=messages,
                    response_format={"type": "json_object"},
                    temperature=temperature,
                    n=1,
                )
            except Exception as exc:
                if _is_retryable_error(exc) and attempt < self._max_retries:
                    delay = self._base_backoff_seconds * (2**attempt)
                    logger.warning(
                        "Groq transient failure on model=%s attempt=%d/%d; backing off %.2fs",
                        model,
                        attempt + 1,
                        self._max_retries + 1,
                        delay,
                    )
                    self._sleep(delay)
                    continue

                sanitized, had_secret = _sanitize_error_text(str(exc), secret)
                status = getattr(exc, "status_code", None)
                status_note = f" (status {status})" if status is not None else ""
                if _is_retryable_error(exc):
                    msg = (
                        f"Groq request failed after {self._max_retries + 1} attempts"
                        f"{status_note}: {sanitized}"
                    )
                else:
                    msg = f"Groq request failed{status_note}: {sanitized}"

                if had_secret:
                    raise LLMInvocationError(msg) from None
                raise LLMInvocationError(msg) from exc

        raise LLMInvocationError("Groq completion retry loop terminated unexpectedly.")

    @staticmethod
    def _unpack_completion(completion: Any, fallback_model: str) -> tuple[str, str, int, int]:
        choices = getattr(completion, "choices", None)
        if not choices:
            raise LLMInvocationError("Groq completion response contained no choices.")
        message = getattr(choices[0], "message", None)
        raw_content = getattr(message, "content", None)
        content = raw_content if isinstance(raw_content, str) else (str(raw_content or ""))

        usage = getattr(completion, "usage", None)
        prompt_tokens = max(0, int(getattr(usage, "prompt_tokens", 0) or 0))
        completion_tokens = max(0, int(getattr(usage, "completion_tokens", 0) or 0))
        actual_model = getattr(completion, "model", None) or fallback_model
        return content, str(actual_model), prompt_tokens, completion_tokens

    def complete_json(
        self,
        *,
        role: AgentRole,
        system_prompt: str,
        user_prompt: str,
        response_model: type[TModel],
        model: str | None = None,
        temperature: float = 0.2,
    ) -> tuple[TModel, LLMResponse]:
        """Call Groq chat completions in JSON mode with at most 1 automatic schema repair turn."""
        resolved_model = _resolve_model_for_role(role, self._settings, model)
        effective_system = _ensure_json_instruction(system_prompt, user_prompt)
        messages: list[dict[str, str]] = [
            {"role": "system", "content": effective_system},
            {"role": "user", "content": user_prompt},
        ]

        start = self._now()
        completion_1 = self._create_completion_with_retry(
            model=resolved_model,
            messages=messages,
            temperature=temperature,
        )
        raw_1, model_1, p_tokens_1, c_tokens_1 = self._unpack_completion(
            completion_1, resolved_model
        )
        cost_1 = estimate_groq_cost_usd(model_1, p_tokens_1, c_tokens_1)

        try:
            parsed, extracted = _validate_payload(raw_1, response_model)
            elapsed_ms = max(0, int(round((self._now() - start) * 1000)))
            return parsed, LLMResponse(
                content=extracted,
                model=model_1,
                prompt_tokens=p_tokens_1,
                completion_tokens=c_tokens_1,
                latency_ms=elapsed_ms,
                estimated_cost_usd=cost_1,
            )
        except (ValidationError, ValueError) as first_err:
            logger.info(
                "Groq response failed validation for role=%s model=%s; running 1 repair turn",
                role,
                model_1,
            )
            repair_prompt = _build_repair_prompt(response_model, first_err)
            repair_messages: list[dict[str, str]] = [*messages]
            if raw_1.strip():
                repair_messages.append({"role": "assistant", "content": raw_1})
            repair_messages.append({"role": "user", "content": repair_prompt})

        completion_2 = self._create_completion_with_retry(
            model=resolved_model,
            messages=repair_messages,
            temperature=temperature,
        )
        raw_2, model_2, p_tokens_2, c_tokens_2 = self._unpack_completion(
            completion_2, resolved_model
        )
        total_prompt = p_tokens_1 + p_tokens_2
        total_completion = c_tokens_1 + c_tokens_2
        total_cost = round(cost_1 + estimate_groq_cost_usd(model_2, p_tokens_2, c_tokens_2), 10)
        elapsed_ms = max(0, int(round((self._now() - start) * 1000)))

        try:
            parsed, extracted = _validate_payload(raw_2, response_model)
        except (ValidationError, ValueError) as second_err:
            raise LLMJsonParseError(
                f"Failed to validate {response_model.__name__} JSON after 1 repair turn: "
                f"{second_err}"
            ) from second_err

        return parsed, LLMResponse(
            content=extracted,
            model=model_2,
            prompt_tokens=total_prompt,
            completion_tokens=total_completion,
            latency_ms=elapsed_ms,
            estimated_cost_usd=total_cost,
        )


def _invoke_fake_callable(
    fn: Callable[..., Any],
    *,
    role: AgentRole,
    system_prompt: str,
    user_prompt: str,
    response_model: type[BaseModel],
    attempt: int,
) -> Any:
    """Call a user-supplied fake response factory supporting flexible signatures."""
    sig = inspect.signature(fn)
    params = sig.parameters
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    available = {
        "role": role,
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        "response_model": response_model,
        "attempt": attempt,
    }
    if has_var_kw:
        return fn(**available)

    named_kwargs = {name: available[name] for name in params if name in available}
    positional_params = [
        p
        for p in params.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    unmatched_positional = [p for p in positional_params if p.name not in named_kwargs]
    if not unmatched_positional and (named_kwargs or not params):
        return fn(**named_kwargs)

    positional_count = len(positional_params)
    if positional_count == 0:
        return fn()
    if positional_count == 1:
        return fn(role)
    if positional_count == 2:
        return fn(system_prompt, user_prompt)
    if positional_count == 3:
        return fn(role, system_prompt, user_prompt)
    return fn(role, system_prompt, user_prompt, response_model)


class FakeLLMClient:
    """Deterministic offline LLMClient supporting per-role fixtures, queues, and repair tests."""

    def __init__(
        self,
        responses: Mapping[AgentRole, Any] | Callable[..., Any] | None = None,
        *,
        settings: Settings | None = None,
        prompt_tokens: int = 250,
        completion_tokens: int = 120,
        latency_ms: int = 25,
    ) -> None:
        self._settings = settings or get_settings()
        self._prompt_tokens = max(0, prompt_tokens)
        self._completion_tokens = max(0, completion_tokens)
        self._latency_ms = max(0, latency_ms)
        self.calls: list[dict[str, Any]] = []

        self._callable: Callable[..., Any] | None = None
        self._responses: dict[AgentRole, Any] = {}
        if callable(responses):
            self._callable = responses
        elif responses is not None:
            for role_key, value in responses.items():
                if (
                    isinstance(value, Sequence)
                    and not isinstance(value, (str, bytes, bytearray))
                ) or isinstance(value, deque):
                    self._responses[role_key] = deque(value)
                else:
                    self._responses[role_key] = value

    def _next_payload(
        self,
        *,
        role: AgentRole,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
        attempt: int,
    ) -> Any:
        if self._callable is not None:
            return _invoke_fake_callable(
                self._callable,
                role=role,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=response_model,
                attempt=attempt,
            )

        if role not in self._responses:
            raise LLMInvocationError(f"No fake response configured for role {role!r}.")

        entry = self._responses[role]
        if isinstance(entry, deque):
            if not entry:
                raise LLMInvocationError(f"Fake response queue exhausted for role {role!r}.")
            item = entry.popleft()
        else:
            item = entry

        if callable(item):
            return _invoke_fake_callable(
                item,
                role=role,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=response_model,
                attempt=attempt,
            )
        return item

    def complete_json(
        self,
        *,
        role: AgentRole,
        system_prompt: str,
        user_prompt: str,
        response_model: type[TModel],
        model: str | None = None,
        temperature: float = 0.2,
    ) -> tuple[TModel, LLMResponse]:
        """Return deterministic validated output + telemetry with 1-turn repair simulation."""
        resolved_model = _resolve_model_for_role(role, self._settings, model)

        self.calls.append(
            {
                "role": role,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "response_model": response_model,
                "model": resolved_model,
                "temperature": temperature,
                "attempt": 1,
            }
        )
        raw_1 = self._next_payload(
            role=role,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=response_model,
            attempt=1,
        )

        try:
            parsed, content = _validate_payload(raw_1, response_model)
            cost_1 = estimate_groq_cost_usd(
                resolved_model, self._prompt_tokens, self._completion_tokens
            )
            return parsed, LLMResponse(
                content=content,
                model=resolved_model,
                prompt_tokens=self._prompt_tokens,
                completion_tokens=self._completion_tokens,
                latency_ms=self._latency_ms,
                estimated_cost_usd=cost_1,
            )
        except (ValidationError, ValueError) as first_err:
            repair_prompt = _build_repair_prompt(response_model, first_err)
            self.calls.append(
                {
                    "role": role,
                    "system_prompt": system_prompt,
                    "user_prompt": repair_prompt,
                    "response_model": response_model,
                    "model": resolved_model,
                    "temperature": temperature,
                    "attempt": 2,
                }
            )
            try:
                raw_2 = self._next_payload(
                    role=role,
                    system_prompt=system_prompt,
                    user_prompt=repair_prompt,
                    response_model=response_model,
                    attempt=2,
                )
            except LLMInvocationError as queue_err:
                raise LLMJsonParseError(
                    f"Initial fake response failed validation and repair unavailable: {queue_err}"
                ) from first_err

        try:
            parsed, content = _validate_payload(raw_2, response_model)
        except (ValidationError, ValueError) as second_err:
            raise LLMJsonParseError(
                f"Failed to validate {response_model.__name__} JSON after 1 repair turn: "
                f"{second_err}"
            ) from second_err

        total_prompt = self._prompt_tokens * 2
        total_completion = self._completion_tokens * 2
        total_latency = self._latency_ms * 2
        total_cost = estimate_groq_cost_usd(resolved_model, total_prompt, total_completion)
        return parsed, LLMResponse(
            content=content,
            model=resolved_model,
            prompt_tokens=total_prompt,
            completion_tokens=total_completion,
            latency_ms=total_latency,
            estimated_cost_usd=total_cost,
        )
