"""Modular OpenAI-compatible (Responses + Chat Completions) LLM client & telemetry."""

from __future__ import annotations

import inspect
import json
import logging
import random
import re
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal, Protocol, TypeVar, runtime_checkable

import openai
from pydantic import BaseModel, Field, SecretStr, ValidationError

from veritas.config import Settings, get_settings
from veritas.schemas.debate import AgentRole

logger = logging.getLogger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)

_ANALYST_ROLES: frozenset[str] = frozenset({"triage", "catalyst", "forensic", "red_team"})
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
_PROVIDER_KEY_RE = re.compile(r"(?:gsk_|sk-(?:proj-|svcacct-)?)[A-Za-z0-9_-]{8,}")


class LLMConfigurationError(RuntimeError):
    """Raised when required LLM credentials or client configuration are missing/invalid."""


class LLMInvocationError(RuntimeError):
    """Raised when an LLM request fails after retries or returns an unusable API response."""


QuotaErrorCode = Literal["RATE_LIMIT_MINUTE", "QUOTA_EXHAUSTED_DAILY"]


class LLMQuotaExceededError(LLMInvocationError):
    """Structured error raised when upstream LLM hits per-minute rate limit or daily quota."""

    def __init__(
        self,
        *,
        error_code: QuotaErrorCode,
        message: str,
        retry_after_seconds: int = 30,
        detail: str | None = None,
    ) -> None:
        super().__init__(detail or message)
        self.error_code: QuotaErrorCode = error_code
        self.message = message
        self.retry_after_seconds = retry_after_seconds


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


def estimate_llm_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Estimate USD inference cost from known per-1M input/output rates (0 for unknown/custom)."""
    safe_prompt = max(0, prompt_tokens)
    safe_completion = max(0, completion_tokens)
    rates = GROQ_MODEL_PRICING_PER_1M.get(model)
    if rates is None:
        input_rate, output_rate = DEFAULT_GROQ_PRICING_PER_1M
    else:
        input_rate, output_rate = rates
    cost = (safe_prompt / 1_000_000.0) * input_rate + (
        safe_completion / 1_000_000.0
    ) * output_rate
    return round(cost, 10)


estimate_groq_cost_usd = estimate_llm_cost_usd


def _resolve_model_for_role(
    role: AgentRole,
    settings: Settings,
    override_model: str | None,
    *,
    strict: bool = True,
) -> str:
    """Resolve model name from explicit override or mandatory environment settings."""
    if role not in _VALID_ROLES:
        raise ValueError(f"Unsupported agent role: {role!r}")
    if override_model is not None and override_model.strip():
        return override_model.strip()

    if role == "chair":
        configured = settings.resolved_chair_model()
        if configured:
            return configured
        if strict:
            raise LLMConfigurationError(
                "LLM_CHAIR_MODEL is not configured. Set LLM_CHAIR_MODEL (or LLM_MODEL) in .env."
            )
        return "fake-chair-model"

    configured = settings.resolved_analyst_model()
    if configured:
        return configured
    if strict:
        raise LLMConfigurationError(
            "LLM_ANALYST_MODEL is not configured. Set LLM_ANALYST_MODEL (or LLM_MODEL) in .env."
        )
    return "fake-analyst-model"


def _ensure_json_instruction(system_prompt: str, user_prompt: str) -> str:
    """Ensure JSON mode prompt constraint is met ('json' appears in instructions/messages)."""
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
    cleaned = _PROVIDER_KEY_RE.sub("[REDACTED_API_KEY]", cleaned)
    return cleaned, had_secret


_DAILY_QUOTA_MARKERS: tuple[str, ...] = (
    "insufficient_quota",
    "exceeded your current quota",
    "quota exhausted",
    "resource_exhausted",
    "requests per day",
    "tokens per day",
    "per day",
    "daily limit",
    "rpd",
    "tpd",
    "billing",
    "credit balance",
)
_MINUTE_LIMIT_MARKERS: tuple[str, ...] = (
    "per minute",
    "requests per minute",
    "tokens per minute",
    "rpm",
    "tpm",
    "rate_limit",
    "rate limit",
    "too many requests",
)


def _extract_retry_after_seconds(exc: Exception, default: int = 30) -> int:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is not None:
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw is not None:
            try:
                parsed = int(round(float(str(raw).strip())))
                return max(5, min(3600, parsed))
            except ValueError:
                pass
    text = str(exc)
    match = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds|m|min)?", text, re.I)
    if match:
        val = float(match.group(1))
        unit = (match.group(2) or "s").lower()
        if unit == "ms":
            val = val / 1000.0
        elif unit in ("m", "min"):
            val = val * 60.0
        return max(5, min(3600, int(round(val))))
    return default


def _classify_quota_error(exc: Exception) -> QuotaErrorCode | None:
    """Classify 429/quota exceptions into daily exhaustion vs transient per-minute limit."""
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    is_rate_exc = isinstance(exc, openai.RateLimitError) or status == 429
    has_daily = any(marker in text for marker in _DAILY_QUOTA_MARKERS)
    has_minute = any(marker in text for marker in _MINUTE_LIMIT_MARKERS)

    if has_daily and not has_minute:
        return "QUOTA_EXHAUSTED_DAILY"
    if is_rate_exc or has_minute:
        return "RATE_LIMIT_MINUTE"
    if "quota" in text:
        return "QUOTA_EXHAUSTED_DAILY"
    return None


def _is_retryable_error(exc: Exception) -> bool:
    """Identify transient rate-limit (429), 5xx, timeout, and connection failures."""
    if _classify_quota_error(exc) == "QUOTA_EXHAUSTED_DAILY":
        return False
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


class OpenAILLMClient:
    """Modular OpenAI-compatible (Responses + Chat Completions) client with retries & repair."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        api_mode: str | None = None,
        client: Any | None = None,
        timeout: float = 45.0,
        max_retries: int = 2,
        base_backoff_seconds: float | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        clock_fn: Callable[[], float] | None = None,
    ) -> None:
        if timeout <= 0:
            raise LLMConfigurationError("timeout must be positive.")
        if max_retries < 0:
            raise LLMConfigurationError("max_retries must be >= 0.")
        if base_backoff_seconds is not None and base_backoff_seconds < 0:
            raise LLMConfigurationError("base_backoff_seconds must be >= 0.")

        self._settings = settings or get_settings()
        raw_base_url = (
            base_url.strip()
            if base_url is not None
            else (self._settings.resolved_llm_base_url() or "")
        )
        self._base_url = raw_base_url
        if client is None and not self._base_url:
            raise LLMConfigurationError(
                "LLM_BASE_URL is not configured. Set LLM_BASE_URL in .env or environment "
                "(e.g. https://api.openai.com/v1, https://api.groq.com/openai/v1, or local URL)."
            )

        raw_mode = (api_mode or self._settings.llm_api_mode).strip().lower()
        if raw_mode not in ("responses", "chat_completions"):
            raise LLMConfigurationError(
                f"Unsupported LLM_API_MODE {raw_mode!r}; "
                "expected 'responses' or 'chat_completions'."
            )
        self._api_mode = raw_mode

        self._timeout = float(timeout)
        self._max_retries = max_retries
        self._explicit_backoff = base_backoff_seconds is not None
        self._base_backoff_seconds = (
            float(base_backoff_seconds) if base_backoff_seconds is not None else 1.5
        )
        self._sleep_fn = sleep_fn
        self._clock_fn = clock_fn

        raw_key = ""
        if api_key is not None:
            raw_key = api_key.strip()
        else:
            secret_key = self._settings.resolved_llm_api_key()
            if secret_key is not None:
                raw_key = secret_key.get_secret_value().strip()

        self._api_key_secret: SecretStr | None = SecretStr(raw_key) if raw_key else None
        self._has_key = bool(raw_key)

        if client is not None:
            self._client = client
        else:
            if not raw_key:
                raise LLMConfigurationError(
                    "LLM_API_KEY is not configured. Set LLM_API_KEY (or GROQ_API_KEY) in .env."
                )
            missing_models = []
            if self._settings.resolved_analyst_model() is None:
                missing_models.append("LLM_ANALYST_MODEL")
            if self._settings.resolved_chair_model() is None:
                missing_models.append("LLM_CHAIR_MODEL")
            if missing_models:
                joined = ", ".join(missing_models)
                raise LLMConfigurationError(
                    f"Required model variable(s) missing: {joined}. "
                    "Set explicit model names in .env; no default models are hardcoded."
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
                    f"Failed to initialize OpenAI client: {sanitized}"
                ) from None

    def __repr__(self) -> str:
        return (
            "OpenAILLMClient("
            f"base_url={self._base_url!r}, "
            f"api_mode={self._api_mode!r}, "
            f"analyst_model={self._settings.resolved_analyst_model()!r}, "
            f"chair_model={self._settings.resolved_chair_model()!r}, "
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

    def _backoff_delay(self, attempt: int) -> float:
        if self._explicit_backoff:
            return self._base_backoff_seconds * (2**attempt)
        base = 1.5 if attempt == 0 else (3.5 if attempt == 1 else 1.5 * (2**attempt))
        return round(base + random.uniform(0.05, 0.35), 2)

    def _call_with_retry(
        self,
        fn: Callable[[str], Any],
        *,
        model: str,
        fallback_model: str | None = None,
    ) -> Any:
        secret = self._secret_value()
        for attempt in range(self._max_retries + 1):
            use_fallback = (
                fallback_model is not None
                and fallback_model != model
                and self._max_retries >= 1
                and attempt == self._max_retries
            )
            active_model = fallback_model if use_fallback and fallback_model else model
            try:
                return fn(active_model)
            except Exception as exc:
                sanitized_exc, _ = _sanitize_error_text(str(exc), secret)
                status_code = getattr(exc, "status_code", None)
                if _is_retryable_error(exc) and attempt < self._max_retries:
                    delay = self._backoff_delay(attempt)
                    logger.warning(
                        "LLM transient failure mode=%s model=%s status=%s attempt=%d/%d; "
                        "backing off %.2fs: %s (%s)",
                        self._api_mode,
                        active_model,
                        status_code if status_code is not None else "n/a",
                        attempt + 1,
                        self._max_retries + 1,
                        delay,
                        type(exc).__name__,
                        sanitized_exc[:180],
                    )
                    self._sleep(delay)
                    continue

                sanitized = sanitized_exc
                had_secret = (
                    secret is not None and secret in str(exc) and "[REDACTED]" in sanitized_exc
                )
                quota_code = _classify_quota_error(exc)
                if quota_code == "QUOTA_EXHAUSTED_DAILY":
                    raise LLMQuotaExceededError(
                        error_code="QUOTA_EXHAUSTED_DAILY",
                        message=(
                            "Today's shared demo quota has been reached. Explore the pre-loaded "
                            "demo portfolio or self-host VERITAS locally with your own key."
                        ),
                        retry_after_seconds=3600,
                    ) from (None if had_secret else exc)
                if quota_code == "RATE_LIMIT_MINUTE":
                    retry_after = _extract_retry_after_seconds(exc, default=30)
                    user_msg = (
                        f"Shared demo is busy right now — please try again in about "
                        f"{retry_after}s."
                    )
                    raise LLMQuotaExceededError(
                        error_code="RATE_LIMIT_MINUTE",
                        message=user_msg,
                        retry_after_seconds=retry_after,
                        detail=(
                            f"LLM request failed after {self._max_retries + 1} attempts: "
                            f"{user_msg}"
                        ),
                    ) from (None if had_secret else exc)

                status = getattr(exc, "status_code", None)
                status_note = f" (status {status})" if status is not None else ""
                if _is_retryable_error(exc):
                    msg = (
                        f"LLM request failed after {self._max_retries + 1} attempts"
                        f"{status_note}: {sanitized}"
                    )
                else:
                    msg = f"LLM request failed{status_note}: {sanitized}"

                if had_secret:
                    raise LLMInvocationError(msg) from None
                raise LLMInvocationError(msg) from exc

        raise LLMInvocationError("LLM completion retry loop terminated unexpectedly.")

    def _execute_turn(
        self,
        *,
        model: str,
        instructions: str,
        messages: list[dict[str, str]],
        temperature: float,
    ) -> tuple[str, str, int, int]:
        fallback_model = self._settings.resolved_fallback_model()
        if self._api_mode == "responses":
            response_input: str | list[dict[str, str]]
            if len(messages) == 1:
                response_input = messages[0]["content"]
            else:
                response_input = messages

            def _call_responses(target_model: str) -> Any:
                return self._client.responses.create(
                    model=target_model,
                    instructions=instructions,
                    input=response_input,
                    text={"format": {"type": "json_object"}},
                    temperature=temperature,
                )

            raw_resp = self._call_with_retry(
                _call_responses, model=model, fallback_model=fallback_model
            )
            return self._unpack_responses_api(raw_resp, model)

        chat_messages = [{"role": "system", "content": instructions}, *messages]

        def _call_chat(target_model: str) -> Any:
            return self._client.chat.completions.create(
                model=target_model,
                messages=chat_messages,
                response_format={"type": "json_object"},
                temperature=temperature,
                n=1,
            )

        raw_chat = self._call_with_retry(
            _call_chat, model=model, fallback_model=fallback_model
        )
        return self._unpack_completion(raw_chat, model)

    @staticmethod
    def _unpack_responses_api(response: Any, fallback_model: str) -> tuple[str, str, int, int]:
        output_text = getattr(response, "output_text", None)
        content = ""
        if isinstance(output_text, str) and output_text:
            content = output_text
        else:
            fragments: list[str] = []
            for item in getattr(response, "output", None) or []:
                for part in getattr(item, "content", None) or []:
                    part_text = getattr(part, "text", None)
                    if isinstance(part_text, str) and part_text:
                        fragments.append(part_text)
            content = "".join(fragments)
            if not content and isinstance(output_text, str):
                content = output_text

        if not content and not (getattr(response, "output", None) or output_text is not None):
            raise LLMInvocationError("Responses API returned no output text.")

        usage = getattr(response, "usage", None)
        raw_in = getattr(usage, "input_tokens", None) or getattr(usage, "prompt_tokens", 0) or 0
        raw_out = (
            getattr(usage, "output_tokens", None) or getattr(usage, "completion_tokens", 0) or 0
        )
        prompt_tokens = max(0, int(raw_in))
        completion_tokens = max(0, int(raw_out))
        actual_model = getattr(response, "model", None) or fallback_model
        return content, str(actual_model), prompt_tokens, completion_tokens

    @staticmethod
    def _unpack_completion(completion: Any, fallback_model: str) -> tuple[str, str, int, int]:
        choices = getattr(completion, "choices", None)
        if not choices:
            raise LLMInvocationError("Chat completion response contained no choices.")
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
        """Call OpenAI-compatible endpoint with at most 1 automatic schema repair turn."""
        resolved_model = _resolve_model_for_role(role, self._settings, model, strict=True)
        effective_system = _ensure_json_instruction(system_prompt, user_prompt)
        turn_messages: list[dict[str, str]] = [{"role": "user", "content": user_prompt}]

        start = self._now()
        raw_1, model_1, p_tokens_1, c_tokens_1 = self._execute_turn(
            model=resolved_model,
            instructions=effective_system,
            messages=turn_messages,
            temperature=temperature,
        )
        cost_1 = estimate_llm_cost_usd(model_1, p_tokens_1, c_tokens_1)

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
                "LLM response failed validation for role=%s model=%s; running 1 repair turn",
                role,
                model_1,
            )
            repair_prompt = _build_repair_prompt(response_model, first_err)
            repair_messages: list[dict[str, str]] = [*turn_messages]
            if raw_1.strip():
                repair_messages.append({"role": "assistant", "content": raw_1})
            repair_messages.append({"role": "user", "content": repair_prompt})

        raw_2, model_2, p_tokens_2, c_tokens_2 = self._execute_turn(
            model=resolved_model,
            instructions=effective_system,
            messages=repair_messages,
            temperature=temperature,
        )
        total_prompt = p_tokens_1 + p_tokens_2
        total_completion = c_tokens_1 + c_tokens_2
        total_cost = round(cost_1 + estimate_llm_cost_usd(model_2, p_tokens_2, c_tokens_2), 10)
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


GroqLLMClient = OpenAILLMClient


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
        resolved_model = _resolve_model_for_role(role, self._settings, model, strict=False)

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
