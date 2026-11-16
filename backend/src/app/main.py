import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI

from app.auth.admin_routes import create_admin_router
from app.auth.mailer import SmtpMailer
from app.auth.openai_key_validation import openai_key_validator
from app.auth.routes import create_auth_router
from app.auth.service import AuthService, Mailer
from app.auth.shared_openai_key import SharedOpenAIKeyUnavailable
from app.backups.routes import create_backup_router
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
from app.interviews.routes import create_interviews_router
from app.interviews.service import InterviewProcessor
from app.jobs.provider import JobSearchProvider, default_job_search_provider
from app.jobs.routes import create_jobs_router
from app.matches.preflight import Extractor
from app.matches.routes import create_matches_router
from app.openai_runtime import (
    OpenAIKeyFactory,
    shared_key_interview_question_generator,
    shared_key_job_analyzer,
    shared_key_preflight_extractor,
)
from app.reports.routes import create_reports_router
from app.settings import get_settings

type JobAnalyzer = Callable[[str, str], dict[str, object]]


def _github_client_from_settings() -> GitHubAppClient:
    return github_client_from_settings(get_settings())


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
    shared_openai_key_validator: Callable[[str], None] | None = None,
    openai_key_factory: OpenAIKeyFactory | None = None,
    use_shared_openai_runtime: bool = False,
    backup_directory: str = "/var/lib/ai-interview-backups",
    expose_api_docs: bool = True,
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
        docs_url="/docs" if expose_api_docs else None,
        redoc_url="/redoc" if expose_api_docs else None,
        openapi_url="/openapi.json" if expose_api_docs else None,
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
        app.state.auth_service = auth_service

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
            app.state.auth_service = auth_service
        return auth_service

    def runtime_openai_key() -> str:
        """Resolve the saved server-encrypted key at the time of AI work."""
        if openai_key_factory is not None:
            return openai_key_factory()
        try:
            return auth_provider().shared_openai_key_for_runtime()
        except SharedOpenAIKeyUnavailable:
            raise
        except RuntimeError as error:
            raise SharedOpenAIKeyUnavailable(
                "shared OpenAI key is unavailable"
            ) from error

    def shared_job_analyzer(resume: str, job: str) -> dict[str, object]:
        return shared_key_job_analyzer(runtime_openai_key, get_settings().openai_model)(
            resume, job
        )

    def shared_preflight_extractor(request: dict[str, object]) -> object:
        return shared_key_preflight_extractor(runtime_openai_key, get_settings().openai_model)(
            request
        )

    def shared_interview_question_generator(request: dict[str, object]) -> str:
        return shared_key_interview_question_generator(
            runtime_openai_key, get_settings().openai_model
        )(request)

    use_shared_runtime = use_shared_openai_runtime or openai_key_factory is not None
    runtime_job_analyzer = (
        job_analyzer or shared_job_analyzer if use_shared_runtime else job_analyzer
    )
    runtime_preflight_extractor = (
        preflight_extractor or shared_preflight_extractor
        if use_shared_runtime
        else preflight_extractor
    )
    runtime_interview_question_generator = (
        interview_question_generator or shared_interview_question_generator
        if use_shared_runtime
        else interview_question_generator
    )

    def default_openai_key_validator(api_key: str) -> None:
        openai_key_validator(model=get_settings().openai_model)(api_key)

    app.include_router(create_auth_router(auth_provider))
    app.include_router(create_reports_router(auth_provider))
    app.include_router(
        create_admin_router(
            auth_provider,
            shared_openai_key_validator=shared_openai_key_validator
            or default_openai_key_validator,
        )
    )
    app.include_router(create_backup_router(auth_provider, backup_directory))
    app.include_router(create_documents_router(auth_provider))
    if github_client is None:
        github_client = LazyGitHubAppClient(_github_client_from_settings)
    app.include_router(
        create_matches_router(
            auth_provider,
            github_client,
            runtime_preflight_extractor,
        )
    )
    app.include_router(create_github_router(auth_provider, github_client))
    app.include_router(
        create_jobs_router(
            auth_provider,
            job_search_provider or default_job_search_provider(),
            runtime_job_analyzer,
            github_client,
        )
    )
    app.include_router(
        create_interviews_router(
            auth_provider, interview_processor, runtime_interview_question_generator
        )
    )
    app.include_router(
        create_code_router(auth_provider, code_executor or _lazy_code_executor)
    )

    @app.get("/api/v1/health/live")
    def liveness() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app(
    use_shared_openai_runtime=True,
    expose_api_docs=os.getenv("APP_ENV", "development") != "production",
)
