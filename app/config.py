"""Application configuration."""

from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    """Settings loaded from environment variables."""

    app_name: str = "AtlasGuard"
    environment: str = "development"
    debug: bool = False
    database_url: str
    api_key: SecretStr | None = None
    ai_base_url: str | None = None
    ai_api_key: SecretStr | None = None
    ai_model: str | None = None
    ai_timeout_seconds: float = Field(default=20.0, gt=0, le=120)

    model_config = SettingsConfigDict(
        env_prefix="ATLASGUARD_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    @field_validator("database_url")
    @classmethod
    def normalize_postgres_url(cls, value: str) -> str:
        """Accept standard hosted PostgreSQL URLs and adapt them for asyncpg."""

        url = make_url(value)
        if url.drivername not in {"postgres", "postgresql"}:
            return value
        query = dict(url.query)
        sslmode = query.pop("sslmode", None)
        query.pop("channel_binding", None)
        if sslmode is not None:
            query["ssl"] = sslmode
        return url.set(
            drivername="postgresql+asyncpg",
            query=query,
        ).render_as_string(hide_password=False)

    @model_validator(mode="after")
    def require_production_api_key(self) -> "Settings":
        if self.environment.casefold() == "production" and (
            self.api_key is None or not self.api_key.get_secret_value()
        ):
            raise ValueError("ATLASGUARD_API_KEY is required in production.")
        return self

    @field_validator("ai_base_url")
    @classmethod
    def validate_ai_base_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("AI base URL must be an absolute HTTP(S) URL.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("AI base URL must not contain credentials, query, or fragment.")
        if parsed.scheme != "https" and parsed.hostname not in {
            "localhost",
            "127.0.0.1",
            "::1",
            "host.docker.internal",
        }:
            raise ValueError("Non-local AI providers must use HTTPS.")
        return value.rstrip("/")

    @field_validator("ai_model")
    @classmethod
    def normalize_ai_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @property
    def ai_configured(self) -> bool:
        """Whether every required OpenAI-compatible provider setting is present."""

        return bool(
            self.ai_base_url
            and self.ai_api_key
            and self.ai_api_key.get_secret_value()
            and self.ai_model
        )

    @property
    def ai_partially_configured(self) -> bool:
        """Whether a provider setting exists without a complete configuration."""

        has_api_key = bool(self.ai_api_key and self.ai_api_key.get_secret_value())
        return any((self.ai_base_url, has_api_key, self.ai_model)) and not self.ai_configured


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""

    return Settings()
