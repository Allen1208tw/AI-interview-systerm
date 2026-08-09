from typing import cast

from redis import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.health.service import HealthService
from app.settings import Settings, get_settings


def _database_connect_args(database_url: str) -> dict[str, int]:
    backend = make_url(database_url).get_backend_name()
    if backend in {"mysql", "mariadb"}:
        return {"connect_timeout": 2}
    if backend == "sqlite":
        return {"timeout": 2}
    return {}


def build_health_service(settings: Settings) -> HealthService:
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args=_database_connect_args(settings.database_url),
    )
    redis_client = Redis.from_url(settings.redis_url, socket_connect_timeout=2)

    def database_is_ready() -> bool:
        with engine.connect() as connection:
            return cast(int, connection.execute(text("SELECT 1")).scalar_one()) == 1

    def redis_is_ready() -> bool:
        return bool(redis_client.ping())

    def worker_is_ready() -> bool:
        return bool(redis_client.exists(settings.worker_heartbeat_key))

    return HealthService(
        {"database": database_is_ready, "redis": redis_is_ready, "worker": worker_is_ready}
    )


def get_health_service() -> HealthService:
    return build_health_service(get_settings())
