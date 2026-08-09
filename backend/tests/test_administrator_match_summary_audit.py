from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.auth.service import AuthService
from app.main import create_app
from app.matches.engine import CapabilityAssessment, EvidenceSource, EvidenceStatus, MatchInput
from app.matches.service import (
    AnalysisCompletion,
    AnalysisJobDraft,
    JobPreflightDraft,
    MatchService,
)


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


def _input() -> MatchInput:
    evidence = (
        EvidenceSource("github", "octo/private-repository:src/private.py", "Private evidence"),
    )
    direct = lambda capability: CapabilityAssessment(  # noqa: E731
        capability, EvidenceStatus.DIRECT, evidence
    )
    return MatchInput(
        language_fundamentals=direct("language"),
        data_processing=direct("data"),
        execution_model=direct("execution"),
        ecosystem_basics=direct("ecosystem"),
        required_technologies=(direct("FastAPI"),),
        practical_experience=direct("experience"),
        verifiable_outcomes=direct("outcomes"),
    )


def _completed_result(service: MatchService, owner_token: str) -> int:
    scope = service.create_scope(
        owner_token,
        resume_version_id=1,
        job_version_id=2,
        repositories=[],
    )
    scope_id = int(scope["id"])
    service.save_preflight(
        owner_token,
        scope_id,
        JobPreflightDraft(
            selected_job_id=None,
            title="Python engineer",
            content="Build Python services",
            support_status="supported",
            reason=None,
            requirements=[{"name": "Python", "critical": False}],
            critical_thresholds=[],
            extractor_metadata={},
        ),
    )
    estimate = service.estimate_analysis(owner_token, scope_id)
    job = service.queue_analysis(
        owner_token,
        scope_id,
        AnalysisJobDraft(
            estimated_min_seconds=int(estimate["min_seconds"]),
            estimated_max_seconds=int(estimate["max_seconds"]),
        ),
    )
    completed = service.complete_analysis(
        int(job["id"]), AnalysisCompletion(_input(), "Safe support summary")
    )
    return int(completed["result"]["id"])


def test_administrator_summary_is_safe_and_every_summary_attempt_is_audited(tmp_path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'match-summary.db'}"
    now = lambda: datetime(2026, 8, 8, 12, 0, tzinfo=UTC)  # noqa: E731
    auth = AuthService(
        database_url,
        Mailer(),
        now,
        lambda: "000000",
        ("owner@example.com", "Owner-password-123"),
        True,
    )
    _, owner_token = auth.login("owner@example.com", "Owner-password-123")
    auth.request_registration("member@example.com", "Member-password-123", "127.0.0.1")
    auth.verify_registration("member@example.com", "000000")
    _, member_token = auth.login("member@example.com", "Member-password-123")
    result_id = _completed_result(MatchService(auth, now), owner_token)

    app = create_app(
        auth_database_url=database_url,
        mailer=Mailer(),
        now=now,
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
    )
    with TestClient(app) as client:
        client.cookies.set("session", member_token)
        assert client.get(f"/api/v1/admin/match-results/{result_id}/summary").status_code == 403
        assert client.get("/api/v1/admin/match-summary-audit-events").status_code == 403

        client.cookies.set("session", owner_token)
        response = client.get(f"/api/v1/admin/match-results/{result_id}/summary")
        assert response.status_code == 200
        summary = response.json()
        assert summary == {
            "id": result_id,
            "user_id": 1,
            "version": 1,
            "total_score": "100.00",
            "python_core_score": "30.00",
            "required_technology_score": "45.00",
            "practical_experience_score": "25.00",
            "conclusion": "matched",
            "summary": "Safe support summary",
            "github_disconnected": False,
            "partial_analysis": False,
            "excluded_repository_count": 0,
            "created_at": "2026-08-08T12:00:00",
        }
        assert "private-repository" not in response.text
        assert "src/private.py" not in response.text
        assert "source_reference" not in response.text
        assert "token" not in response.text

        client.cookies.clear()
        assert client.get(f"/api/v1/admin/match-results/{result_id}/summary").status_code == 401
        client.cookies.set("session", owner_token)
        audits = client.get("/api/v1/admin/match-summary-audit-events")
        assert audits.status_code == 200
        rows = audits.json()
        assert [(row["outcome"], row["reason"]) for row in rows] == [
            ("denied", "authentication_required"),
            ("granted", "summary_viewed"),
            ("denied", "administrator_required"),
        ]
        assert rows[0]["actor_id"] is None
        assert rows[1]["actor_id"] == 1
        assert rows[2]["actor_id"] == 2
        assert all(row["requested_result_id"] == result_id for row in rows)
        assert all("repository" not in row for row in rows)
