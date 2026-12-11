
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    app_name: str = "RouteForge"

    app_env: str = "development"

    debug: bool = False

    api_v1_prefix: str = "/api/v1"

    database_url: str = Field(
        default="sqlite:///./data/routeforge.db",
        validation_alias="DATABASE_URL",
    )

    geocoder_user_agent: str = Field(
        default="",
        validation_alias="ROUTEFORGE_GEOCODER_USER_AGENT",
    )

    jwt_secret_key: str = Field(
        default="",
        validation_alias="JWT_SECRET_KEY",
    )

    jwt_algorithm: Literal["HS256"] = Field(
        default="HS256",
        validation_alias="JWT_ALGORITHM",
    )

    access_token_expire_minutes: int = Field(
        default=30,
        validation_alias="ACCESS_TOKEN_EXPIRE_MINUTES",
        gt=0,
        le=1440,
    )

    login_attempt_window_minutes: int = Field(
        default=15,
        validation_alias="LOGIN_ATTEMPT_WINDOW_MINUTES",
        gt=0,
        le=1440,
    )

    login_email_ip_max_attempts: int = Field(
        default=5,
        validation_alias="LOGIN_EMAIL_IP_MAX_ATTEMPTS",
        gt=0,
        le=100,
    )

    login_ip_max_attempts: int = Field(
        default=30,
        validation_alias="LOGIN_IP_MAX_ATTEMPTS",
        gt=0,
        le=1000,
    )

    login_lockout_minutes: int = Field(
        default=15,
        validation_alias="LOGIN_LOCKOUT_MINUTES",
        gt=0,
        le=1440,
    )

    model_config = SettingsConfigDict(
        case_sensitive=False,
        extra="ignore",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
    )

    @field_validator("app_env")
    @classmethod
    def normalize_app_env(cls, value: str) -> str:
        value = value.strip().lower()

        if value not in {"development", "production"}:
            raise ValueError(
                "APP_ENV must be either 'development' or 'production'."
            )

        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def normalize_jwt_secret(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        if self.app_env == "production":
            if self.debug:
                raise ValueError(
                    "DEBUG must be false when APP_ENV is production."
                )

            if len(self.jwt_secret_key) < 32:
                raise ValueError(
                    "Production requires a JWT_SECRET_KEY "
                    "of at least 32 characters."
                )

            if self.jwt_secret_key.startswith("REPLACE_"):
                raise ValueError(
                    "Replace the example JWT secret before production."
                )

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
