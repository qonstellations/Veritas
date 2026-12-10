"""100% offline unit tests for GroqLLMClient, FakeLLMClient, JSON repair, and telemetry."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest

from veritas.agents.llm import (
    FakeLLMClient,
    GroqLLMClient,
    LLMClient,
    LLMConfigurationError,
    LLMInvocationError,
    LLMJsonParseError,
    estimate_groq_cost_usd,
)
from veritas.config import Settings
from veritas.schemas.debate import CatalystBrief, ChairThesis, ForensicBrief, RedTeamAudit


def _make_completion(
    content: str,
    *,
    model: str = "llama-3.1-8b-instant",
    prompt_tokens: int = 100,
    completion_tokens: int = 50,
) -> SimpleNamespace:
    return SimpleNamespace(
        model=model,
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


def _make_status_error(
    exc_cls: type[openai.APIStatusError],
    status_code: int,
    message: str,
) -> openai.APIStatusError:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(status_code=status_code, request=req)
    return exc_cls(message, response=resp, body={"error": {"message": message}})


class _StubCompletions:
    def __init__(self, script: list[Any]) -> None:
        self._script = list(script)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self._script:
            raise AssertionError("Stub completions script exhausted unexpectedly")
        nxt = self._script.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


class _StubResponses:
    def __init__(self, script: list[Any]) -> None:
        self._script = list(script)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self._script:
            raise AssertionError("No remaining scripted responses.")
        nxt = self._script.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


class _StubOpenAIClient:
    def __init__(self, script: list[Any], *, responses_script: list[Any] | None = None) -> None:
        self.completions = _StubCompletions(script)
        self.chat = SimpleNamespace(completions=self.completions)
        active_responses = responses_script if responses_script is not None else script
        self.responses = _StubResponses(active_responses)


def _modular_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "LLM_BASE_URL": "https://api.example.com/v1",
        "LLM_API_KEY": "sk-test-modular-key-123456",
        "LLM_API_MODE": "chat_completions",
        "LLM_ANALYST_MODEL": "custom-analyst-model",
        "LLM_CHAIR_MODEL": "custom-chair-model",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_responses_obj(
    text: str,
    *,
    model: str = "custom-analyst-model",
    input_tokens: int = 100,
    output_tokens: int = 50,
) -> SimpleNamespace:
    return SimpleNamespace(
        model=model,
        output_text=text,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def test_missing_modular_llm_config_raises_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing LLM_BASE_URL, LLM_API_KEY, or models fails loudly with LLMConfigurationError."""
    for var in (
        "LLM_BASE_URL",
        "GROQ_BASE_URL",
        "LLM_API_KEY",
        "GROQ_API_KEY",
        "LLM_MODEL",
        "LLM_ANALYST_MODEL",
        "LLM_CHAIR_MODEL",
        "GROQ_ANALYST_MODEL",
        "GROQ_CHAIR_MODEL",
    ):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(LLMConfigurationError, match="LLM_BASE_URL"):
        GroqLLMClient(settings=Settings(_env_file=None))

    with pytest.raises(LLMConfigurationError, match="LLM_API_KEY"):
        GroqLLMClient(
            settings=Settings(_env_file=None, LLM_BASE_URL="https://api.example.com/v1")
        )

    with pytest.raises(LLMConfigurationError, match="LLM_ANALYST_MODEL"):
        GroqLLMClient(
            settings=Settings(
                _env_file=None,
                LLM_BASE_URL="https://api.example.com/v1",
                LLM_API_KEY="sk-valid-key-12345",
            )
        )

    with pytest.raises(LLMConfigurationError, match="LLM_CHAIR_MODEL"):
        GroqLLMClient(
            settings=Settings(
                _env_file=None,
                LLM_BASE_URL="https://api.example.com/v1",
                LLM_API_KEY="sk-valid-key-12345",
                LLM_ANALYST_MODEL="only-analyst-set",
            )
        )


def test_responses_api_mode_and_modular_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Supports any custom OpenAI Responses API server URL and env-driven models."""
    created_clients: list[dict[str, Any]] = []
    stub = _StubOpenAIClient(
        [],
        responses_script=[
            _make_responses_obj(
                json.dumps({"summary": "Responses API upside", "upside_thin": False, "claims": []}),
                model="my-custom-fast",
                input_tokens=140,
                output_tokens=60,
            ),
            _make_responses_obj(
                json.dumps(
                    {
                        "plain_english_summary": "Responses API chair thesis.",
                        "direction": "NEUTRAL",
                        "probability_pct": 55,
                        "horizon_weeks": 4,
                        "forecast_statement": "55% neutral over 4 weeks.",
                        "invalidation_triggers": ["Margin < 10%"],
                        "disclosures": ["Educational research only."],
                    }
                ),
                model="my-custom-strong",
                input_tokens=300,
                output_tokens=110,
            ),
        ],
    )

    def _fake_openai(**kwargs: Any) -> Any:
        created_clients.append(kwargs)
        return stub

    monkeypatch.setattr(openai, "OpenAI", _fake_openai)
    settings = _modular_settings(
        LLM_BASE_URL="http://127.0.0.1:9090/v1",
        LLM_API_MODE="responses",
        LLM_ANALYST_MODEL="my-custom-fast",
        LLM_CHAIR_MODEL="my-custom-strong",
    )
    llm = GroqLLMClient(settings=settings)

    cat, cat_resp = llm.complete_json(
        role="catalyst",
        system_prompt="Analyze.",
        user_prompt="Check TCS.",
        response_model=CatalystBrief,
    )
    chr_res, chr_resp = llm.complete_json(
        role="chair",
        system_prompt="Synthesize.",
        user_prompt="Decide TCS.",
        response_model=ChairThesis,
    )

    assert len(created_clients) == 1
    assert created_clients[0]["base_url"] == "http://127.0.0.1:9090/v1"
    assert len(stub.responses.calls) == 2
    assert stub.responses.calls[0]["model"] == "my-custom-fast"
    assert stub.responses.calls[0]["text"] == {"format": {"type": "json_object"}}
    assert stub.responses.calls[1]["model"] == "my-custom-strong"
    assert cat.summary == "Responses API upside"
    assert cat_resp.prompt_tokens == 140
    assert cat_resp.completion_tokens == 60
    assert chr_res.direction == "NEUTRAL"
    assert chr_resp.model == "my-custom-strong"


def test_groq_client_repr_and_errors_never_leak_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """repr(), str(), init errors, and invocation errors never expose API keys."""
    secret = "gsk_super_secret_key_998877"
    settings = _modular_settings(LLM_API_KEY=secret)

    # Real OpenAI client init is local/offline (no network requests made in __init__).
    llm = GroqLLMClient(settings=settings)
    serialized = f"{llm!r} {llm!s}"
    assert secret not in serialized
    assert "configured=True" in repr(llm)

    # Invocation error echoing secret & Bearer token must be redacted.
    stub_client = _StubOpenAIClient(
        [RuntimeError(f"Upstream rejected Authorization: Bearer {secret} ({secret})")]
    )
    injected = GroqLLMClient(settings=settings, client=stub_client)
    with pytest.raises(LLMInvocationError) as exc_info:
        injected.complete_json(
            role="catalyst",
            system_prompt="Return JSON.",
            user_prompt="Analyze TCS.",
            response_model=CatalystBrief,
        )
    assert secret not in str(exc_info.value)
    assert "[REDACTED" in str(exc_info.value)

    # Init error from OpenAI SDK echoing secret must also be redacted.
    def _boom(**_kwargs: Any) -> Any:
        raise openai.OpenAIError(f"Bad config for key {secret}")

    monkeypatch.setattr(openai, "OpenAI", _boom)
    with pytest.raises(LLMConfigurationError) as init_exc:
        GroqLLMClient(settings=settings)
    assert secret not in str(init_exc.value)


def test_groq_client_reuses_single_openai_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    """GroqLLMClient constructs one OpenAI client and reuses it across all 4 roles."""
    created_clients: list[dict[str, Any]] = []
    stub_client = _StubOpenAIClient(
        [
            _make_completion(
                json.dumps({"summary": "Upside", "upside_thin": False, "claims": []}),
                model="llama-3.1-8b-instant",
            ),
            _make_completion(
                json.dumps({"summary": "Risks", "claims": []}),
                model="llama-3.1-8b-instant",
            ),
            _make_completion(
                json.dumps({"summary": "Audit", "rulings": []}),
                model="llama-3.1-8b-instant",
            ),
            _make_completion(
                json.dumps(
                    {
                        "plain_english_summary": "Balanced thesis.",
                        "direction": "NEUTRAL",
                        "probability_pct": 52,
                        "horizon_weeks": 4,
                        "forecast_statement": "52% neutral",
                        "invalidation_triggers": ["Margin below 15%"],
                        "disclosures": ["Educational research only."],
                    }
                ),
                model="llama-3.3-70b-versatile",
            ),
        ]
    )

    def _fake_openai(**kwargs: Any) -> Any:
        created_clients.append(kwargs)
        return stub_client

    monkeypatch.setattr(openai, "OpenAI", _fake_openai)
    settings = _modular_settings(
        LLM_BASE_URL="https://api.groq.com/openai/v1",
        LLM_API_KEY="gsk_reuse_test",
    )
    llm = GroqLLMClient(settings=settings)

    llm.complete_json(
        role="catalyst",
        system_prompt="Return JSON.",
        user_prompt="Prompt 1",
        response_model=CatalystBrief,
    )
    llm.complete_json(
        role="forensic",
        system_prompt="Return JSON.",
        user_prompt="Prompt 2",
        response_model=ForensicBrief,
    )
    llm.complete_json(
        role="red_team",
        system_prompt="Return JSON.",
        user_prompt="Prompt 3",
        response_model=RedTeamAudit,
    )
    llm.complete_json(
        role="chair",
        system_prompt="Return JSON.",
        user_prompt="Prompt 4",
        response_model=ChairThesis,
    )

    assert len(created_clients) == 1
    assert created_clients[0]["base_url"] == "https://api.groq.com/openai/v1"
    assert created_clients[0]["api_key"] == "gsk_reuse_test"
    assert created_clients[0]["timeout"] == 45.0
    assert len(stub_client.completions.calls) == 4


def test_model_routing_and_groq_compatible_request_payload() -> None:
    """Routes analyst vs chair models and excludes Groq-unsupported fields."""
    stub = _StubOpenAIClient(
        [
            _make_completion(
                json.dumps({"summary": "Catalyst", "claims": []}),
                model="llama-3.1-8b-instant",
            ),
            _make_completion(
                json.dumps({"summary": "Forensic", "claims": []}),
                model="llama-3.1-8b-instant",
            ),
            _make_completion(
                json.dumps({"summary": "Red team", "rulings": []}),
                model="llama-3.1-8b-instant",
            ),
            _make_completion(
                json.dumps(
                    {
                        "plain_english_summary": "Plain view.",
                        "direction": "NO_TRADE",
                        "probability_pct": 50,
                        "horizon_weeks": 4,
                        "forecast_statement": "No trade",
                        "invalidation_triggers": ["Revenue misses 5%"],
                        "disclosures": ["Educational research only."],
                    }
                ),
                model="llama-3.3-70b-versatile",
            ),
            _make_completion(
                json.dumps({"summary": "Override", "claims": []}),
                model="custom-override-model",
            ),
        ]
    )
    settings = _modular_settings(
        LLM_ANALYST_MODEL="llama-3.1-8b-instant",
        LLM_CHAIR_MODEL="llama-3.3-70b-versatile",
    )
    llm = GroqLLMClient(settings=settings, client=stub)

    _, resp_cat = llm.complete_json(
        role="catalyst",
        system_prompt="Act as analyst.",  # Deliberately omits word "json" to test injection guard
        user_prompt="Evaluate INFY.",
        response_model=CatalystBrief,
        temperature=0.15,
    )
    _, resp_for = llm.complete_json(
        role="forensic",
        system_prompt="Return JSON.",
        user_prompt="Evaluate INFY.",
        response_model=ForensicBrief,
    )
    _, resp_red = llm.complete_json(
        role="red_team",
        system_prompt="Return JSON.",
        user_prompt="Audit claims.",
        response_model=RedTeamAudit,
    )
    _, resp_chr = llm.complete_json(
        role="chair",
        system_prompt="Return JSON.",
        user_prompt="Synthesize.",
        response_model=ChairThesis,
    )
    _, resp_ovr = llm.complete_json(
        role="catalyst",
        system_prompt="Return JSON.",
        user_prompt="Evaluate override.",
        response_model=CatalystBrief,
        model="custom-override-model",
    )

    assert resp_cat.model == "llama-3.1-8b-instant"
    assert resp_for.model == "llama-3.1-8b-instant"
    assert resp_red.model == "llama-3.1-8b-instant"
    assert resp_chr.model == "llama-3.3-70b-versatile"
    assert resp_ovr.model == "custom-override-model"

    forbidden_keys = {"logprobs", "logit_bias", "top_logprobs", "reasoning_format"}
    for idx, call in enumerate(stub.completions.calls):
        assert call["response_format"] == {"type": "json_object"}
        assert call["n"] == 1
        assert forbidden_keys.isdisjoint(call.keys())
        for msg in call["messages"]:
            assert "name" not in msg
        if idx == 0:
            assert call["temperature"] == 0.15
            assert "json" in call["messages"][0]["content"].lower()


def test_defensive_markdown_fence_extraction() -> None:
    """Markdown code fences and inner backticks validate in 1 turn without repair."""
    fenced_payload = (
        "Here is the structured output:\n"
        "```json\n"
        '{"summary": "Notes include ```inline``` ticks", "upside_thin": true, "claims": []}\n'
        "```\n"
    )
    stub = _StubOpenAIClient(
        [_make_completion(fenced_payload, prompt_tokens=120, completion_tokens=40)]
    )
    llm = GroqLLMClient(settings=_modular_settings(), client=stub)

    parsed, resp = llm.complete_json(
        role="catalyst",
        system_prompt="Return JSON.",
        user_prompt="Analyze.",
        response_model=CatalystBrief,
    )

    assert len(stub.completions.calls) == 1
    assert parsed.upside_thin is True
    assert "```inline```" in parsed.summary
    assert resp.prompt_tokens == 120
    assert resp.completion_tokens == 40


def test_single_turn_json_repair_accumulates_telemetry() -> None:
    """Invalid first response triggers 1 repair turn with error+schema and sums telemetry."""
    ticks = iter([10.0, 10.125])
    invalid_first = '{"upside_thin": false}'  # Missing required "summary"
    valid_second = json.dumps(
        {"summary": "Repaired catalyst thesis", "upside_thin": False, "claims": []}
    )

    stub = _StubOpenAIClient(
        [
            _make_completion(
                invalid_first,
                model="llama-3.1-8b-instant",
                prompt_tokens=100,
                completion_tokens=30,
            ),
            _make_completion(
                valid_second,
                model="llama-3.1-8b-instant",
                prompt_tokens=220,
                completion_tokens=60,
            ),
        ]
    )
    llm = GroqLLMClient(
        settings=_modular_settings(LLM_ANALYST_MODEL="llama-3.1-8b-instant"),
        client=stub,
        clock_fn=lambda: next(ticks),
    )

    parsed, resp = llm.complete_json(
        role="catalyst",
        system_prompt="Return JSON.",
        user_prompt="Analyze HDFCBANK.",
        response_model=CatalystBrief,
    )

    assert parsed.summary == "Repaired catalyst thesis"
    assert len(stub.completions.calls) == 2

    repair_messages = stub.completions.calls[1]["messages"]
    assert repair_messages[2] == {"role": "assistant", "content": invalid_first}
    repair_user_msg = repair_messages[3]["content"]
    assert "summary" in repair_user_msg
    assert "Field required" in repair_user_msg
    assert '"properties"' in repair_user_msg

    assert resp.prompt_tokens == 320
    assert resp.completion_tokens == 90
    assert resp.latency_ms == 125
    expected_cost = estimate_groq_cost_usd("llama-3.1-8b-instant", 320, 90)
    assert resp.estimated_cost_usd == pytest.approx(expected_cost)


def test_json_repair_runs_at_most_once_and_raises_parse_error() -> None:
    """When repair also returns invalid JSON, raises LLMJsonParseError after 2 total calls."""
    stub = _StubOpenAIClient(
        [
            _make_completion("not-json-at-all"),
            _make_completion('{"still_missing_summary": true}'),
            _make_completion(json.dumps({"summary": "Should never be reached"})),
        ]
    )
    llm = GroqLLMClient(settings=_modular_settings(), client=stub)

    with pytest.raises(LLMJsonParseError) as exc_info:
        llm.complete_json(
            role="forensic",
            system_prompt="Return JSON.",
            user_prompt="Analyze.",
            response_model=ForensicBrief,
        )

    assert isinstance(exc_info.value, LLMInvocationError)
    assert len(stub.completions.calls) == 2


def test_rate_limit_and_5xx_exponential_backoff_and_exhaustion() -> None:
    """Retries 429 and 5xx with exponential backoff up to max_retries=2, then raises."""
    sleep_calls: list[float] = []
    rate_err_1 = _make_status_error(openai.RateLimitError, 429, "Rate limit exceeded")
    rate_err_2 = _make_status_error(openai.RateLimitError, 429, "Rate limit exceeded again")
    success = _make_completion(json.dumps({"summary": "Recovered", "claims": []}))

    stub = _StubOpenAIClient([rate_err_1, rate_err_2, success])
    llm = GroqLLMClient(
        settings=_modular_settings(),
        client=stub,
        max_retries=2,
        base_backoff_seconds=0.5,
        sleep_fn=sleep_calls.append,
    )

    parsed, _ = llm.complete_json(
        role="forensic",
        system_prompt="Return JSON.",
        user_prompt="Analyze.",
        response_model=ForensicBrief,
    )
    assert parsed.summary == "Recovered"
    assert sleep_calls == [0.5, 1.0]
    assert len(stub.completions.calls) == 3

    # 5xx transient retry
    sleep_5xx: list[float] = []
    srv_err = _make_status_error(openai.InternalServerError, 503, "Service unavailable")
    stub_5xx = _StubOpenAIClient([srv_err, success])
    llm_5xx = GroqLLMClient(
        settings=_modular_settings(),
        client=stub_5xx,
        max_retries=2,
        base_backoff_seconds=0.25,
        sleep_fn=sleep_5xx.append,
    )
    parsed_5xx, _ = llm_5xx.complete_json(
        role="forensic",
        system_prompt="Return JSON.",
        user_prompt="Analyze.",
        response_model=ForensicBrief,
    )
    assert parsed_5xx.summary == "Recovered"
    assert sleep_5xx == [0.25]

    # Exhaustion raises LLMInvocationError after 3 total attempts and 2 sleeps.
    sleep_exhaust: list[float] = []
    stub_exhaust = _StubOpenAIClient([rate_err_1, rate_err_2, rate_err_1])
    llm_exhaust = GroqLLMClient(
        settings=_modular_settings(),
        client=stub_exhaust,
        max_retries=2,
        base_backoff_seconds=0.5,
        sleep_fn=sleep_exhaust.append,
    )
    with pytest.raises(LLMInvocationError, match="after 3 attempts"):
        llm_exhaust.complete_json(
            role="forensic",
            system_prompt="Return JSON.",
            user_prompt="Analyze.",
            response_model=ForensicBrief,
        )
    assert sleep_exhaust == [0.5, 1.0]
    assert len(stub_exhaust.completions.calls) == 3

    # Non-retryable 400 fails immediately without sleeping.
    sleep_bad: list[float] = []
    bad_req = _make_status_error(openai.BadRequestError, 400, "Unsupported param")
    stub_bad = _StubOpenAIClient([bad_req, success])
    llm_bad = GroqLLMClient(
        settings=_modular_settings(),
        client=stub_bad,
        max_retries=2,
        base_backoff_seconds=0.5,
        sleep_fn=sleep_bad.append,
    )
    with pytest.raises(LLMInvocationError, match="status 400"):
        llm_bad.complete_json(
            role="forensic",
            system_prompt="Return JSON.",
            user_prompt="Analyze.",
            response_model=ForensicBrief,
        )
    assert sleep_bad == []
    assert len(stub_bad.completions.calls) == 1


def test_estimate_groq_cost_usd_rates_and_fallback() -> None:
    """Cost estimator uses Groq per-1M rates and sensible fallback for unknown models."""
    assert estimate_groq_cost_usd("llama-3.1-8b-instant", 1_000_000, 1_000_000) == pytest.approx(
        0.13
    )
    assert estimate_groq_cost_usd("llama-3.3-70b-versatile", 1_000_000, 1_000_000) == pytest.approx(
        1.38
    )
    assert estimate_groq_cost_usd("llama-3.1-8b-instant", 10_000, 5_000) == pytest.approx(
        0.0005 + 0.0004
    )
    assert estimate_groq_cost_usd("future-unknown-model", 1_000_000, 0) > 0.0
    assert estimate_groq_cost_usd("llama-3.1-8b-instant", -10, -5) == 0.0


def test_empty_choices_and_none_content_handling() -> None:
    """Empty choices raises LLMInvocationError; None content triggers 1 repair turn."""
    empty_choices_stub = _StubOpenAIClient(
        [SimpleNamespace(model="llama-3.1-8b-instant", choices=[])]
    )
    llm_empty = GroqLLMClient(settings=_modular_settings(), client=empty_choices_stub)
    with pytest.raises(LLMInvocationError, match="no choices"):
        llm_empty.complete_json(
            role="catalyst",
            system_prompt="Return JSON.",
            user_prompt="Analyze.",
            response_model=CatalystBrief,
        )

    none_then_valid_stub = _StubOpenAIClient(
        [
            SimpleNamespace(
                model="llama-3.1-8b-instant",
                choices=[SimpleNamespace(message=SimpleNamespace(content=None))],
                usage=SimpleNamespace(prompt_tokens=50, completion_tokens=0),
            ),
            _make_completion(
                json.dumps({"summary": "Repaired from None", "claims": []}),
                prompt_tokens=100,
                completion_tokens=20,
            ),
        ]
    )
    llm_none = GroqLLMClient(settings=_modular_settings(), client=none_then_valid_stub)
    parsed, resp = llm_none.complete_json(
        role="catalyst",
        system_prompt="Return JSON.",
        user_prompt="Analyze.",
        response_model=CatalystBrief,
    )
    assert parsed.summary == "Repaired from None"
    assert resp.prompt_tokens == 150
    assert resp.completion_tokens == 20


def test_fake_llm_client_fixtures_callables_and_repair_queue() -> None:
    """FakeLLMClient satisfies LLMClient and handles mappings, callables, and repair queues."""
    settings = _modular_settings()
    catalyst_queue = [
        "{bad json",
        CatalystBrief(summary="Fixed after 1 repair", upside_thin=False, claims=[]),
    ]
    fake = FakeLLMClient(
        {
            "catalyst": catalyst_queue,
            "forensic": {"summary": "Clinical valuation concern.", "claims": []},
            "chair": lambda role, _sys, _usr: ChairThesis(
                plain_english_summary=f"{role} summary",
                direction="NO_TRADE",
                probability_pct=50,
                horizon_weeks=4,
                forecast_statement="50% neutral",
                invalidation_triggers=["Margin < 10%"],
                disclosures=["Educational research only."],
            ),
        },
        settings=settings,
        prompt_tokens=200,
        completion_tokens=100,
        latency_ms=15,
    )

    assert isinstance(fake, LLMClient)
    assert isinstance(
        GroqLLMClient(settings=settings, client=_StubOpenAIClient([])),
        LLMClient,
    )

    cat_model, cat_resp = fake.complete_json(
        role="catalyst",
        system_prompt="System",
        user_prompt="User",
        response_model=CatalystBrief,
    )
    assert cat_model.summary == "Fixed after 1 repair"
    assert len(catalyst_queue) == 2  # Original list was not mutated
    assert cat_resp.model == "custom-analyst-model"
    assert cat_resp.prompt_tokens == 400
    assert cat_resp.completion_tokens == 200
    assert cat_resp.latency_ms == 30
    assert cat_resp.estimated_cost_usd == pytest.approx(
        estimate_groq_cost_usd("custom-analyst-model", 400, 200)
    )
    assert "Required JSON schema for CatalystBrief" in fake.calls[1]["user_prompt"]

    for_model, for_resp = fake.complete_json(
        role="forensic",
        system_prompt="System",
        user_prompt="User",
        response_model=ForensicBrief,
    )
    assert for_model.summary == "Clinical valuation concern."
    assert for_resp.prompt_tokens == 200

    chr_model, chr_resp = fake.complete_json(
        role="chair",
        system_prompt="System",
        user_prompt="User",
        response_model=ChairThesis,
    )
    assert chr_model.plain_english_summary == "chair summary"
    assert chr_resp.model == "custom-chair-model"

    with pytest.raises(LLMInvocationError, match="No fake response configured"):
        fake.complete_json(
            role="red_team",
            system_prompt="System",
            user_prompt="User",
            response_model=RedTeamAudit,
        )

    # Top-level callable factory and unrepairable failure
    callable_fake = FakeLLMClient(lambda _role: '{"not_a_summary": 1}')
    with pytest.raises(LLMJsonParseError):
        callable_fake.complete_json(
            role="forensic",
            system_prompt="System",
            user_prompt="User",
            response_model=ForensicBrief,
        )


def test_default_widened_backoff_and_fallback_model_on_final_retry() -> None:
    """Default backoff uses ~1.5s/3.5s+jitter and switches to LLM_FALLBACK_MODEL on final retry."""
    sleep_calls: list[float] = []
    srv_err_1 = _make_status_error(openai.InternalServerError, 503, "Service unavailable")
    srv_err_2 = _make_status_error(openai.InternalServerError, 503, "Service unavailable")
    success = _make_completion(
        json.dumps({"summary": "Fallback recovered", "claims": []}),
        model="gemini-2.5-flash-lite",
    )

    stub = _StubOpenAIClient([srv_err_1, srv_err_2, success])
    llm = GroqLLMClient(
        settings=_modular_settings(LLM_FALLBACK_MODEL="gemini-2.5-flash-lite"),
        client=stub,
        max_retries=2,
        sleep_fn=sleep_calls.append,
    )

    parsed, resp = llm.complete_json(
        role="forensic",
        system_prompt="Return JSON.",
        user_prompt="Analyze.",
        response_model=ForensicBrief,
    )
    assert parsed.summary == "Fallback recovered"
    assert resp.model == "gemini-2.5-flash-lite"
    assert len(sleep_calls) == 2
    assert 1.5 <= sleep_calls[0] <= 2.0
    assert 3.5 <= sleep_calls[1] <= 4.0
    assert [c["model"] for c in stub.completions.calls] == [
        "custom-analyst-model",
        "custom-analyst-model",
        "gemini-2.5-flash-lite",
    ]
