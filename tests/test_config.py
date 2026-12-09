"""Tests verifying configuration loading and secret redaction."""

from __future__ import annotations

from veritas.config import Settings, get_settings


def test_settings_defaults_and_secret_redaction(monkeypatch) -> None:
    """Secrets load from env and never leak via repr/str."""
    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "super-secret-upstox-token")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_super_secret_groq_key")

    settings = Settings(_env_file=None)
    assert settings.has_upstox_token()
    assert settings.has_groq_key()
    assert settings.max_single_position_weight == 0.20
    assert settings.max_sector_weight == 0.35
    assert settings.max_drawdown_circuit_breaker == 0.10
    assert settings.min_conviction_for_trade == 55

    serialized = f"{settings!r} {settings!s}"
    assert "super-secret-upstox-token" not in serialized
    assert "gsk_super_secret_groq_key" not in serialized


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
