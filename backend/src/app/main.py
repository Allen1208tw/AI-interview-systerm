from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI

from app.auth.admin_routes import create_admin_router
from app.auth.mailer import SmtpMailer
from app.auth.routes import create_auth_router
from app.auth.service import AuthService, Mailer
from app.code.routes import create_code_router
from app.code.service import CodeExecutor, controller_executor
from app.documents.routes import create_documents_router
from app.github.client import (
    GitHubAppClient,
    LazyGitHubAppClient,
)
from app.github.factory import github_client_from_settings
from app.github.routes import create_github_router
from app.health.probes import get_health_service
from app.health.routes import create_health_router
from app.health.service import HealthService
from app.interviews.openai import OpenAIInterviewQuestionGenerator
from app.interviews.routes import create_interviews_router
from app.interviews.service import InterviewProcessor
from app.jobs.openai import OpenAIResumeAnalyzer, unavailable_analyzer
from app.jobs.provider import JobSearchProvider, default_job_search_provider
from app.jobs.routes import create_jobs_router
from app.matches.openai import OpenAIJobPreflightExtractor, OpenAIPreflightError
from app.matches.preflight import Extractor
from app.matches.routes import create_matches_router
from app.settings import get_settings

type JobAnalyzer = Callable[[str, str], dict[str, object]]


def _github_client_from_settings() -> GitHubAppClient:
    return github_client_from_settings(get_settings())


def _preflight_extractor_from_settings() -> Extractor | None:
    settings = get_settings()
    api_key = (settings.openai_api_key or "").strip()
    if not api_key:
        return None
    return OpenAIJobPreflightExtractor.from_api_key(api_key, settings.openai_model)


def _lazy_preflight_extractor(request: dict[str, object]) -> object:
    extractor = _preflight_extractor_from_settings()
    if extractor is None:
        raise OpenAIPreflightError("OpenAI preflight is not configured")
    return extractor(request)


def _lazy_interview_question_generator(request: dict[str, object]) -> str:
    settings = get_settings()
    api_key = (settings.openai_api_key or "").strip()
    if not api_key:
        raise RuntimeError("OpenAI interview questions are not configured")
    return OpenAIInterviewQuestionGenerator.from_api_key(api_key, settings.openai_model)(request)


def _lazy_code_executor(source: str) -> dict[str, object]:
    return controller_executor(get_settings().sandbox_controller_url)(source)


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
    github_client: GitHubAppClient | None = None,
    preflight_extractor: Extractor | None = None,
    interview_processor: InterviewProcessor | None = None,
    interview_question_generator: Callable[[dict[str, object]], str] | None = None,
    code_executor: CodeExecutor | None = None,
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
    if github_client is None:
        github_client = LazyGitHubAppClient(_github_client_from_settings)
    app.include_router(
        create_matches_router(
            auth_provider,
            github_client,
            preflight_extractor or _lazy_preflight_extractor,
        )
    )
    app.include_router(create_github_router(auth_provider, github_client))
    app.include_router(
        create_jobs_router(
            auth_provider,
            job_search_provider or default_job_search_provider(),
            job_analyzer,
            github_client,
        )
    )
    app.include_router(
        create_interviews_router(auth_provider, interview_processor, interview_question_generator)
    )
    app.include_router(
        create_code_router(auth_provider, code_executor or _lazy_code_executor)
    )

    @app.get("/api/v1/health/live")
    def liveness() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app(
    job_analyzer=OpenAIResumeAnalyzer.from_env() or unavailable_analyzer,
    interview_question_generator=_lazy_interview_question_generator,
)
