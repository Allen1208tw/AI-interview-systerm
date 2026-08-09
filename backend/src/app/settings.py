from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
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
    github_app_id: int | None = Field(default=None, alias="GITHUB_APP_ID")
    github_app_slug: str | None = Field(default=None, alias="GITHUB_APP_SLUG")
    github_app_private_key: str | None = Field(default=None, alias="GITHUB_APP_PRIVATE_KEY")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4.1-mini", alias="OPENAI_MODEL")
    sandbox_controller_url: str = Field(
        default="http://sandbox-controller:8080",
        alias="SANDBOX_CONTROLLER_URL",
    )

    @field_validator(
        "bootstrap_owner_email",
        "bootstrap_owner_password",
        "github_app_id",
        "github_app_slug",
        "github_app_private_key",
        "openai_api_key",
        mode="before",
    )
    @classmethod
    def blank_optional_settings_are_none(cls, value: object) -> object:
        """Let optional integration settings be left blank in a local .env file."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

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
