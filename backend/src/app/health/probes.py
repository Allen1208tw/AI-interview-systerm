from functools import lru_cache

from redis import Redis
from sqlalchemy import create_engine, text

from app.health.service import HealthService
from app.settings import Settings, get_settings


def build_health_service(settings: Settings) -> HealthService:
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 2},
    )
    redis_client = Redis.from_url(settings.redis_url, socket_connect_timeout=2)

    def database_is_ready() -> bool:
        with engine.connect() as connection:
            return connection.execute(text("SELECT 1")).scalar_one() == 1

    def redis_is_ready() -> bool:
        return bool(redis_client.ping())

    def worker_is_ready() -> bool:
        return bool(redis_client.exists(settings.worker_heartbeat_key))

    return HealthService(
        {"database": database_is_ready, "redis": redis_is_ready, "worker": worker_is_ready}
    )


@lru_cache
def get_health_service() -> HealthService:
    return build_health_service(get_settings())
