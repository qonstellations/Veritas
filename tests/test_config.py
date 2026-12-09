"""Tests verifying configuration loading and secret redaction."""

from __future__ import annotations

from veritas.config import Settings, get_settings


def test_settings_defaults_and_secret_redaction(monkeypatch) -> None:
    """Secrets and modular LLM fields load from env and never leak via repr/str."""
    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "super-secret-upstox-token")
    monkeypatch.setenv("LLM_API_KEY", "sk-super-secret-custom-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("LLM_ANALYST_MODEL", "custom-fast-model")
    monkeypatch.setenv("LLM_CHAIR_MODEL", "custom-strong-model")

    settings = Settings(_env_file=None)
    assert settings.has_upstox_token()
    assert settings.has_llm_key()
    assert settings.has_llm_config()
    assert settings.resolved_llm_base_url() == "https://api.example.com/v1"
    assert settings.resolved_analyst_model() == "custom-fast-model"
    assert settings.resolved_chair_model() == "custom-strong-model"
    assert settings.max_single_position_weight == 0.20
    assert settings.max_sector_weight == 0.35
    assert settings.max_drawdown_circuit_breaker == 0.10
    assert settings.min_conviction_for_trade == 55

    serialized = f"{settings!r} {settings!s}"
    assert "super-secret-upstox-token" not in serialized
    assert "sk-super-secret-custom-key" not in serialized


def test_settings_no_hardcoded_models_or_base_url(monkeypatch) -> None:
    """Model names and server address default to None unless explicitly provided."""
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

    settings = Settings(_env_file=None)
    assert settings.resolved_llm_base_url() is None
    assert settings.resolved_analyst_model() is None
    assert settings.resolved_chair_model() is None
    assert not settings.has_llm_config()
    assert settings.missing_llm_env_vars() == [
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_ANALYST_MODEL",
        "LLM_CHAIR_MODEL",
    ]


def test_get_settings_returns_settings_instance() -> None:
    """Cached accessor returns a Settings object."""
    get_settings.cache_clear()
    settings = get_settings()
    assert isinstance(settings, Settings)
    assert settings.paper_capital_inr == 1_000_000.0


def test_settings_resolves_repo_env_file_from_any_cwd(monkeypatch, tmp_path) -> None:
    """Settings points at the absolute repo-root .env regardless of cwd."""
    monkeypatch.chdir(tmp_path)
    env_file = Settings.model_config.get("env_file")
    assert env_file is not None
    assert str(env_file).endswith("Veritas/.env")
