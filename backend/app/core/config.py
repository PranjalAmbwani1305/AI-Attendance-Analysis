"""Central, validated configuration. Every value comes from environment variables.

No secrets are hard-coded. In production the app REFUSES to start with a weak
SECRET_KEY, wildcard CORS, or a SQLite application database.
"""
import secrets
from functools import lru_cache
from typing import Annotated, List, Literal, Optional

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_WEAK_SECRETS = {"", "changeme", "change-me", "secret", "dev", "password"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "Pulse - AI Attendance Intelligence"
    log_level: str = "INFO"

    # --- security ---
    secret_key: str = ""
    access_token_minutes: int = Field(30, ge=5, le=240)
    jwt_issuer: str = "pulse"
    password_min_length: int = Field(12, ge=8)
    max_failed_logins: int = Field(5, ge=3)
    lockout_minutes: int = Field(15, ge=1)
    cors_origins: Annotated[List[str], NoDecode] = ["http://localhost:5173"]
    allowed_hosts: Annotated[List[str], NoDecode] = ["localhost", "127.0.0.1", "testserver"]
    rate_limit_per_minute: int = Field(120, ge=10)
    login_rate_limit_per_minute: int = Field(10, ge=3)
    max_body_bytes: int = Field(100_000, ge=1_000)
    metrics_token: Optional[str] = None  # /metrics disabled unless set
    # Behind Vercel (or any proxy that OVERWRITES X-Forwarded-For) the socket peer is the proxy, not the user.
    # Only enable when the API is reachable exclusively through such a proxy, or the header can be spoofed.
    trust_forwarded_for: bool = False

    # --- application database (users, audit log) : managed by Alembic ---
    app_database_url: str = "sqlite:///./pulse_app.db"

    # --- attendance data source (read-only) ---
    data_source: Literal["sample_sql", "live"] = "sample_sql"
    sample_db_url: Optional[str] = None  # e.g. mysql+pymysql://readonly_user:***@host/db
    sample_mapping_path: str = "mapping/sample_mapping.yaml"
    # Live connector settings are deliberately NOT defined here: they are added
    # only when the client provides an authorised API/DB and its documentation.

    # --- analytics policy ---
    late_after: str = "09:30"
    full_day_hours: float = 8.0
    half_day_hours: float = 4.0
    max_range_days: int = Field(366, ge=1)
    cache_ttl_seconds: int = Field(60, ge=0)

    # --- AI ---
    llm_provider: Literal["none"] = "none"  # only the offline rule-based assistant ships

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _split_csv(cls, v):
        if isinstance(v, str) and not v.strip().startswith("["):
            return [x.strip() for x in v.split(",") if x.strip()]
        return v

    @model_validator(mode="after")
    def _production_guards(self):
        if self.app_env == "production":
            problems = []
            if self.secret_key.lower() in _WEAK_SECRETS or len(self.secret_key) < 32:
                problems.append("SECRET_KEY must be at least 32 random characters")
            if "*" in self.cors_origins:
                problems.append("CORS_ORIGINS must not contain '*'")
            if "*" in self.allowed_hosts:
                problems.append("ALLOWED_HOSTS must not contain '*'")
            if self.app_database_url.startswith("sqlite"):
                problems.append("APP_DATABASE_URL must be a server database (e.g. PostgreSQL) in production")
            if problems:
                raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        elif not self.secret_key:
            # Development/test only: ephemeral key (tokens die on restart).
            object.__setattr__(self, "secret_key", secrets.token_urlsafe(48))
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
