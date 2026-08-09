from datetime import UTC, datetime
from time import sleep
from typing import NoReturn, Protocol

from redis import Redis

from app.auth.mailer import SmtpMailer
from app.auth.service import AuthService
from app.github.factory import github_client_from_settings
from app.matches.runner import (
    DeterministicCapabilityAssessmentAdapter,
    MatchAnalysisRunner,
)
from app.matches.service import MatchService
from app.settings import Settings, get_settings


class AnalysisRunner(Protocol):
    def run_once(self) -> bool: ...


def write_heartbeat(client: Redis, key: str, ttl_seconds: int = 30) -> None:
    client.set(key, "ok", ex=ttl_seconds)


def run_worker(
    settings: Settings,
    interval_seconds: int = 10,
    analysis_runner: AnalysisRunner | None = None,
) -> NoReturn:
    client = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=2,
        decode_responses=True,
    )
    while True:
        write_heartbeat(client, settings.worker_heartbeat_key)
        if analysis_runner is not None:
            analysis_runner.run_once()
        sleep(interval_seconds)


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
    run_worker(worker_settings, analysis_runner=build_analysis_runner(worker_settings))
