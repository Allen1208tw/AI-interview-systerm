import signal
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from time import sleep
from types import FrameType
from typing import NoReturn, Protocol

from redis import Redis

from app.auth.mailer import SmtpMailer
from app.auth.service import AuthService
from app.backups.service import BackupService
from app.github.factory import github_client_from_settings
from app.matches.runner import (
    DeterministicCapabilityAssessmentAdapter,
    MatchAnalysisRunner,
)
from app.matches.service import MatchService
from app.settings import Settings, get_settings


class AnalysisRunner(Protocol):
    def run_once(self) -> bool: ...


def request_worker_stop(_signum: int, _frame: FrameType | None) -> None:
    """Turn Docker's normal SIGTERM shutdown into the loop's graceful path."""
    raise KeyboardInterrupt


def write_heartbeat(client: Redis, key: str, ttl_seconds: int = 30) -> None:
    client.set(key, "ok", ex=ttl_seconds)


def run_worker(
    settings: Settings,
    interval_seconds: int = 10,
    analysis_runner: AnalysisRunner | None = None,
    backup_runner: Callable[[], None] | None = None,
    shutdown_backup: Callable[[], None] | None = None,
) -> NoReturn:
    client = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=2,
        decode_responses=True,
    )
    try:
        while True:
            write_heartbeat(client, settings.worker_heartbeat_key)
            if analysis_runner is not None:
                analysis_runner.run_once()
            if backup_runner is not None:
                backup_runner()
            sleep(interval_seconds)
    finally:
        if shutdown_backup is not None:
            shutdown_backup()


def build_analysis_runner(settings: Settings) -> MatchAnalysisRunner:
    owner = None
    if settings.bootstrap_owner_email and settings.bootstrap_owner_password:
        owner = (settings.bootstrap_owner_email, settings.bootstrap_owner_password)
    auth = AuthService(
        settings.database_url,
        SmtpMailer(),
        lambda: datetime.now(UTC),
        lambda: "000000",
        bootstrap_owner=owner,
        smtp_ready=False,
        secret_pepper=settings.auth_secret_pepper,
        settings_encryption_key=settings.settings_encryption_key,
    )
    github = github_client_from_settings(settings)
    service = MatchService(auth, lambda: datetime.now(UTC))
    assessor = DeterministicCapabilityAssessmentAdapter(auth)
    return MatchAnalysisRunner(auth, service, github, assessor)


if __name__ == "__main__":
    worker_settings = get_settings()
    runner = build_analysis_runner(worker_settings)
    backups = BackupService(runner.auth, worker_settings.backup_directory)
    signal.signal(signal.SIGTERM, request_worker_stop)
    with suppress(KeyboardInterrupt):
        run_worker(
            worker_settings,
            analysis_runner=runner,
            backup_runner=backups.scheduled_backups,
            shutdown_backup=backups.create_shutdown_backup,
        )
