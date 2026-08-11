from datetime import UTC, datetime, timedelta

from app.auth.service import AuthService
from app.interviews.models import InterviewSession
from app.interviews.service import InterviewService
from app.matches.runner import MatchAnalysisRunner
from app.matches.service import AnalysisJobDraft, JobPreflightDraft, MatchService


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


def _auth() -> AuthService:
    return AuthService(
        "sqlite+pysqlite:///:memory:",
        Mailer(),
        lambda: datetime(2026, 8, 10, 12, 0, tzinfo=UTC),
        lambda: "000000",
        ("owner@example.com", "Owner-password-123"),
        False,
    )


def _queue_job(service: MatchService, token: str) -> int:
    scope = service.create_scope(
        token,
        resume_version_id=1,
        job_version_id=2,
        repositories=[],
    )
    scope_id = int(scope["id"])
    service.save_preflight(
        token,
        scope_id,
        JobPreflightDraft(
            None,
            "Python software engineer",
            "Build Python services",
            "supported",
            None,
            [{"name": "Python"}],
            [{"name": "Python"}],
            {},
        ),
    )
    estimate = service.estimate_analysis(token, scope_id)
    job = service.queue_analysis(
        token,
        scope_id,
        AnalysisJobDraft(int(estimate["min_seconds"]), int(estimate["max_seconds"])),
    )
    return int(job["id"])


def test_five_members_ten_queued_analyses_and_two_interviews_remain_isolated() -> None:
    auth = _auth()
    service = MatchService(auth, auth.now)
    tokens: list[str] = []
    user_ids: list[int] = []
    for index in range(5):
        email = f"load-member-{index}@example.com"
        auth.request_registration(email, "Member-password-123", f"10.0.0.{index}")
        user, token = auth.login(email, "Member-password-123")
        tokens.append(token)
        user_ids.append(user.id)

    queued_ids = [
        job_id
        for token in tokens
        for job_id in (_queue_job(service, token), _queue_job(service, token))
    ]
    now = auth.now()
    with auth.sessions.begin() as db:
        for user_id in user_ids[:2]:
            db.add(
                InterviewSession(
                    user_id=user_id,
                    selected_job_id=1,
                    resume_version_id=1,
                    status="active",
                    duration_minutes=15,
                    remaining_seconds=900,
                    source_snapshot={"active_since": now.isoformat()},
                    capabilities=["Python"],
                    current_question="請描述 Python 實作。",
                    created_at=now,
                    expires_at=now + timedelta(hours=24),
                    updated_at=now,
                )
            )
        db.flush()
        interview_ids = [
            row.id for row in db.query(InterviewSession).order_by(InterviewSession.id).all()
        ]

    runner = MatchAnalysisRunner(auth, service, object(), object())  # type: ignore[arg-type]
    claimed = [runner.claim_next_queued_job() for _ in range(10)]

    assert claimed == queued_ids
    assert runner.claim_next_queued_job() is None
    interview_service = InterviewService(auth, auth.now)
    assert interview_service.get(tokens[0], interview_ids[0])["status"] == "active"
    assert interview_service.get(tokens[1], interview_ids[1])["status"] == "active"
