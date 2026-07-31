import pytest
from pydantic import ValidationError

from app.settings import Settings


def test_settings_requires_service_urls() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_reads_explicit_values() -> None:
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        DATABASE_URL="mysql+pymysql://app:secret@mysql/app",
        REDIS_URL="redis://redis:6379/0",
        WORKER_HEARTBEAT_KEY="health:worker",
    )
    assert settings.app_env == "test"
    assert settings.worker_heartbeat_key == "health:worker"
