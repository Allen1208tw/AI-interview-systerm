from time import sleep
from typing import NoReturn

from redis import Redis

from app.settings import Settings, get_settings


def write_heartbeat(client: Redis, key: str, ttl_seconds: int = 30) -> None:
    client.set(key, "ok", ex=ttl_seconds)


def run_worker(settings: Settings, interval_seconds: int = 10) -> NoReturn:
    client = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=2,
        decode_responses=True,
    )
    while True:
        write_heartbeat(client, settings.worker_heartbeat_key)
        sleep(interval_seconds)


if __name__ == "__main__":
    run_worker(get_settings())
