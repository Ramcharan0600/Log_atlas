"""Application settings loaded from environment variables / .env (never from frontend code)."""
import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # empty values ("DATABASE_URL=") mean "use the default". ATLAS_NO_ENV_FILE keeps tests independent of a developer's .env
    model_config = SettingsConfigDict(env_file=None if os.environ.get("ATLAS_NO_ENV_FILE") else (".env", "../.env"), env_ignore_empty=True, extra="ignore")

    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'logmind.db').as_posix()}"
    upload_dir: str = str(BASE_DIR / "data" / "uploads")
    cache_dir: str = str(BASE_DIR / "data" / "cache")
    dataset_dir: str = str(BASE_DIR / "data" / "datasets")
    sample_dir: str = str(BASE_DIR / "sample_data")
    max_upload_mb: int = 50
    cors_origins: str = "http://localhost:5173,http://localhost:8080,http://localhost:3000"
    rate_limit_per_minute: int = 600
    # privacy: mask sensitive values in stored messages (comma list of rules, or "none")
    mask_rules: str = "email,phone,token,password,apikey"
    # Embeddings
    embedding_model: str = "all-MiniLM-L6-v2"  # any Hugging Face sentence-embedding model id
    hf_token: str = ""  # Hugging Face access token (private/gated models, higher rate limits)
    embeddings_enabled: bool = True
    # LLM gateway (all provider credentials stay on the backend)
    groq_api_key: str = ""
    groq_model: str = ""  # optional extra model id to offer
    sarvam_api_key: str = ""
    openrouter_api_key: str = ""
    openrouter_model: str = ""  # optional extra model id to offer
    provider_cooldown_seconds: int = 600  # a provider that rejects the key or runs out of credit is skipped this long
    model_cooldown_seconds: int = 90
    ollama_enabled: bool = True
    ollama_model: str = ""  # offer only this installed model; empty = every installed model
    ollama_url: str = "http://localhost:11434"
    ollama_context_tokens: int = 8192
    llm_timeout_seconds: float = 60.0
    ollama_timeout_seconds: float = 300.0  # local CPU inference is slow
    llm_backoff_seconds: float = 1.0
    llm_cache_enabled: bool = True
    max_evidence_tokens: int = Field(3000, validation_alias=AliasChoices("max_evidence_tokens", "chunk_tokens"))  # larger evidence is deduplicated, then chunked
    max_chunks: int = Field(4, ge=1, le=20)
    project_budget_usd: float = 1.0
    user_daily_budget_usd: float = Field(0.25, validation_alias=AliasChoices("user_daily_budget_usd", "user_budget_usd"))
    allow_fault_injection: bool = Field(False, validation_alias=AliasChoices("allow_fault_injection", "enable_fault_injection"))  # evaluation simulations, admin only
    # authentication
    auth_enabled: bool = True  # false = no sign-in: every request acts as a built-in local admin (private, single-user machines only)
    auth_secret: str = ""  # signs login tokens; generated and stored in the cache dir when empty
    admin_username: str = "admin"
    admin_password: str = ""  # when set, this admin account is created at startup
    log_level: str = "INFO"

    @field_validator("database_url")
    @classmethod
    def _driver(cls, v: str) -> str:
        """Hosts such as Render/Heroku hand out postgres:// or postgresql://; SQLAlchemy would then look for psycopg2, which is not installed."""
        v = v.strip()
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def auth_key(self) -> str:
        return self.auth_secret

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    for d in (s.upload_dir, s.cache_dir, s.dataset_dir):
        Path(d).mkdir(parents=True, exist_ok=True)
    if not s.auth_secret:
        f = Path(s.cache_dir) / ".auth_secret"
        if not f.exists():
            f.write_text(secrets.token_hex(32), encoding="utf-8")
        s.auth_secret = f.read_text(encoding="utf-8").strip()
    return s
