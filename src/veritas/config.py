"""Application settings and risk/cache defaults for VERITAS."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_ENV_FILE = _REPO_ROOT / ".env"


def _clean_opt(val: str | None) -> str | None:
    if val is None:
        return None
    stripped = val.strip()
    return stripped or None


class Settings(BaseSettings):
    """Typed environment settings with secret redaction and deterministic risk limits."""

    model_config = SettingsConfigDict(
        env_file=_DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Secrets (read strictly from env / .env, never serialized in plain text)
    upstox_access_token: SecretStr | None = Field(default=None, alias="UPSTOX_ACCESS_TOKEN")
    llm_api_key: SecretStr | None = Field(default=None, alias="LLM_API_KEY")
    groq_api_key: SecretStr | None = Field(default=None, alias="GROQ_API_KEY")

    # Modular OpenAI-compatible / Responses API client routing (no hardcoded model defaults)
    llm_base_url: str | None = Field(default=None, alias="LLM_BASE_URL")
    groq_base_url: str | None = Field(default=None, alias="GROQ_BASE_URL")
    llm_api_mode: Literal["responses", "chat_completions"] = Field(
        default="responses",
        alias="LLM_API_MODE",
    )
    llm_model: str | None = Field(default=None, alias="LLM_MODEL")
    llm_analyst_model: str | None = Field(default=None, alias="LLM_ANALYST_MODEL")
    llm_chair_model: str | None = Field(default=None, alias="LLM_CHAIR_MODEL")
    chair_model: str | None = Field(default=None, alias="CHAIR_MODEL")
    llm_fallback_model: str | None = Field(default=None, alias="LLM_FALLBACK_MODEL")
    groq_analyst_model: str | None = Field(default=None, alias="GROQ_ANALYST_MODEL")
    groq_chair_model: str | None = Field(default=None, alias="GROQ_CHAIR_MODEL")

    # Local storage & TTLs (seconds)
    cache_db_path: Path = Path(".cache/veritas.sqlite")
    quote_ttl_seconds: int = 300
    candles_ttl_seconds: int = 86400
    fundamentals_ttl_seconds: int = 86400
    rss_ttl_seconds: int = 1800
    research_cache_ttl_seconds: int = 86400

    # Repository metadata for self-hosting guidance
    repo_url: str = Field(
        default="https://github.com/qonstellations/Veritas",
        alias="VERITAS_REPO_URL",
    )

    # Paper portfolio deterministic risk bounds
    paper_capital_inr: float = 1_000_000.0
    max_single_position_weight: float = 0.20
    max_sector_weight: float = 0.35
    max_drawdown_circuit_breaker: float = 0.10
    min_conviction_for_trade: int = 55

    # Runtime feature toggles
    enable_live_network: bool = True

    def has_upstox_token(self) -> bool:
        """Return True when a non-empty Upstox access token is configured."""
        token = self.upstox_access_token
        return bool(token and token.get_secret_value().strip())

    def resolved_llm_api_key(self) -> SecretStr | None:
        """Return configured LLM API key (LLM_API_KEY primary, GROQ_API_KEY fallback)."""
        for candidate in (self.llm_api_key, self.groq_api_key):
            if candidate is not None and candidate.get_secret_value().strip():
                return SecretStr(candidate.get_secret_value().strip())
        return None

    def resolved_llm_base_url(self) -> str | None:
        """Return configured OpenAI-compatible server base URL without hardcoded fallback."""
        return _clean_opt(self.llm_base_url) or _clean_opt(self.groq_base_url)

    def resolved_analyst_model(self) -> str | None:
        """Return configured analyst model without hardcoded fallback."""
        return (
            _clean_opt(self.llm_analyst_model)
            or _clean_opt(self.groq_analyst_model)
            or _clean_opt(self.llm_model)
        )

    def resolved_chair_model(self) -> str | None:
        """Return configured chair model without hardcoded fallback."""
        return (
            _clean_opt(self.chair_model)
            or _clean_opt(self.llm_chair_model)
            or _clean_opt(self.groq_chair_model)
            or _clean_opt(self.llm_model)
        )

    def resolved_fallback_model(self) -> str | None:
        """Return optional fallback model to try on final retry attempt."""
        return _clean_opt(self.llm_fallback_model)

    def missing_llm_env_vars(self) -> list[str]:
        """List required modular LLM environment variables that are missing."""
        missing: list[str] = []
        if self.resolved_llm_base_url() is None:
            missing.append("LLM_BASE_URL")
        if self.resolved_llm_api_key() is None:
            missing.append("LLM_API_KEY")
        if self.resolved_analyst_model() is None:
            missing.append("LLM_ANALYST_MODEL")
        if self.resolved_chair_model() is None:
            missing.append("LLM_CHAIR_MODEL")
        return missing

    def has_llm_key(self) -> bool:
        """Return True when a non-empty LLM API key is configured."""
        return self.resolved_llm_api_key() is not None

    def has_groq_key(self) -> bool:
        """Backward-compatible alias for has_llm_key()."""
        return self.has_llm_key()

    def has_llm_config(self) -> bool:
        """Return True when base URL, API key, analyst model, and chair model are all set."""
        return len(self.missing_llm_env_vars()) == 0


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
