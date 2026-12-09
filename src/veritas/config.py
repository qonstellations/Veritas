"""Application settings and risk/cache defaults for VERITAS."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_ENV_FILE = _REPO_ROOT / ".env"


class Settings(BaseSettings):
    """Typed environment settings with secret redaction and deterministic risk limits."""

    model_config = SettingsConfigDict(
        env_file=_DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Secrets (read strictly from env / .env, never serialized in plain text)
    upstox_access_token: SecretStr | None = Field(default=None, alias="UPSTOX_ACCESS_TOKEN")
    groq_api_key: SecretStr | None = Field(default=None, alias="GROQ_API_KEY")

    # Groq OpenAI-compatible client routing
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_analyst_model: str = "llama-3.1-8b-instant"
    groq_chair_model: str = "llama-3.3-70b-versatile"

    # Local storage & TTLs (seconds)
    cache_db_path: Path = Path(".cache/veritas.sqlite")
    quote_ttl_seconds: int = 300
    candles_ttl_seconds: int = 86400
    fundamentals_ttl_seconds: int = 86400
    rss_ttl_seconds: int = 1800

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

    def has_groq_key(self) -> bool:
        """Return True when a non-empty Groq API key is configured."""
        key = self.groq_api_key
        return bool(key and key.get_secret_value().strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
