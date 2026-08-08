from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = Field(
        default="development", alias="APP_ENV"
    )
    database_url: str = Field(alias="DATABASE_URL")
    redis_url: str = Field(alias="REDIS_URL")
    worker_heartbeat_key: str = Field(default="health:worker", alias="WORKER_HEARTBEAT_KEY")
    auth_secret_pepper: str = Field(
        default="development-only-pepper", alias="AUTH_SECRET_PEPPER"
    )
    settings_encryption_key: str = Field(
        default="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        alias="SETTINGS_ENCRYPTION_KEY",
    )
    bootstrap_owner_email: str | None = Field(default=None, alias="BOOTSTRAP_OWNER_EMAIL")
    bootstrap_owner_password: str | None = Field(
        default=None, alias="BOOTSTRAP_OWNER_PASSWORD"
    )

    @model_validator(mode="after")
    def require_production_auth_secrets(self) -> "Settings":
        if self.app_env != "production":
            return self
        invalid = (
            self.auth_secret_pepper == "development-only-pepper"
            or self.settings_encryption_key
            == "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
            or not self.bootstrap_owner_email
            or not self.bootstrap_owner_password
        )
        if invalid:
            raise ValueError("production requires unique auth secrets and bootstrap owner")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
