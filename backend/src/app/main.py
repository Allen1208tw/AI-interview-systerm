from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI

from app.auth.admin_routes import create_admin_router
from app.auth.mailer import SmtpMailer
from app.auth.routes import create_auth_router
from app.auth.service import AuthService, Mailer
from app.documents.routes import create_documents_router
from app.health.probes import get_health_service
from app.health.routes import create_health_router
from app.health.service import HealthService
from app.jobs.openai import OpenAIResumeAnalyzer, unavailable_analyzer
from app.jobs.provider import JobSearchProvider, default_job_search_provider
from app.jobs.routes import create_jobs_router
from app.settings import get_settings

type JobAnalyzer = Callable[[str, str], dict[str, object]]


def create_app(
    health_service: HealthService | None = None,
    *,
    auth_database_url: str | None = None,
    mailer: Mailer | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    verification_code: Callable[[], str] | None = None,
    bootstrap_owner: tuple[str, str] | None = None,
    smtp_ready: bool = False,
    settings_encryption_key: str = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    job_search_provider: JobSearchProvider | None = None,
    job_analyzer: JobAnalyzer | None = None,
) -> FastAPI:
    auth_service: AuthService | None = None

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        if auth_service is not None:
            auth_service.close()

    app = FastAPI(
        title="AI 履歷分析與模擬面試系統",
        version="0.1.0",
        lifespan=lifespan,
    )

    def fixed_provider() -> HealthService:
        assert health_service is not None
        return health_service

    provider = get_health_service if health_service is None else fixed_provider
    app.include_router(create_health_router(provider))

    if auth_database_url is not None:
        import secrets

        auth_service = AuthService(
            auth_database_url,
            mailer or SmtpMailer(),
            now,
            verification_code or (lambda: f"{secrets.randbelow(1_000_000):06d}"),
            bootstrap_owner,
            smtp_ready,
            settings_encryption_key=settings_encryption_key,
        )

    def auth_provider() -> AuthService:
        nonlocal auth_service
        if auth_service is None:
            import secrets

            settings = get_settings()
            owner = None
            if settings.bootstrap_owner_email and settings.bootstrap_owner_password:
                owner = (
                    settings.bootstrap_owner_email,
                    settings.bootstrap_owner_password,
                )
            auth_service = AuthService(
                settings.database_url,
                SmtpMailer(),
                now,
                verification_code or (lambda: f"{secrets.randbelow(1_000_000):06d}"),
                owner,
                False,
                secret_pepper=settings.auth_secret_pepper,
                settings_encryption_key=settings.settings_encryption_key,
            )
        return auth_service

    app.include_router(create_auth_router(auth_provider))
    app.include_router(create_admin_router(auth_provider))
    app.include_router(create_documents_router(auth_provider))
    app.include_router(
        create_jobs_router(
            auth_provider,
            job_search_provider or default_job_search_provider(),
            job_analyzer,
        )
    )

    @app.get("/api/v1/health/live")
    def liveness() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app(job_analyzer=OpenAIResumeAnalyzer.from_env() or unavailable_analyzer)
