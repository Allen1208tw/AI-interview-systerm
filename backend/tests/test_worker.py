from contextlib import suppress
from unittest.mock import Mock, patch

import pytest

from app.worker import request_worker_stop, run_worker, write_heartbeat


def test_write_heartbeat_sets_expiring_key() -> None:
    client = Mock()
    write_heartbeat(client, "health:worker", ttl_seconds=30)
    client.set.assert_called_once_with("health:worker", "ok", ex=30)


def test_worker_consumes_one_analysis_job_per_loop_iteration() -> None:
    settings = Mock(redis_url="redis://example", worker_heartbeat_key="health:worker")
    redis_client = Mock()
    runner = Mock()
    with (
        patch("app.worker.Redis.from_url", return_value=redis_client),
        patch("app.worker.sleep", side_effect=KeyboardInterrupt),
        suppress(KeyboardInterrupt),
    ):
        run_worker(settings, interval_seconds=1, analysis_runner=runner)
    runner.run_once.assert_called_once_with()


def test_worker_creates_a_final_backup_when_stopped_normally() -> None:
    settings = Mock(redis_url="redis://example", worker_heartbeat_key="health:worker")
    redis_client = Mock()
    shutdown_backup = Mock()
    with (
        patch("app.worker.Redis.from_url", return_value=redis_client),
        patch("app.worker.sleep", side_effect=KeyboardInterrupt),
        suppress(KeyboardInterrupt),
    ):
        run_worker(settings, interval_seconds=1, shutdown_backup=shutdown_backup)
    shutdown_backup.assert_called_once_with()


def test_docker_stop_signal_uses_the_graceful_shutdown_path() -> None:
    with pytest.raises(KeyboardInterrupt):
        request_worker_stop(15, None)
