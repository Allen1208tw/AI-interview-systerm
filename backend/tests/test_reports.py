from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.auth.service import AuthService
from app.documents.models import DocumentVersion, SourceSnapshot
from app.interviews.models import InterviewEvidenceCard, InterviewSession
from app.jobs import models as job_models  # noqa: F401
from app.matches.models import (
    AnalysisJob,
    CapabilityEvidence,
    CriticalRequirement,
    JobPreflightSnapshot,
    MatchResult,
    MatchScope,
    RepositorySnapshot,
)
from app.reports.service import ReportError, ReportService


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


def _setup() -> tuple[AuthService, ReportService, str, int, int]:
    now = lambda: datetime(2026, 8, 10, tzinfo=UTC)  # noqa: E731
    auth = AuthService("sqlite+pysqlite:///:memory:", Mailer(), now, lambda: "000000", None, False)
    auth.request_registration("member@example.com", "Member-password-123", "127.0.0.1")
    _, token = auth.login("member@example.com", "Member-password-123")
    user = auth.authenticate(token)
    with auth.sessions.begin() as db:
        resume_source = SourceSnapshot(
            user_id=user.id,
            kind="resume",
            source_type="text",
            filename=None,
            source_uri=None,
            raw_text="resume",
            content_hash="r",
            created_at=now(),
        )
        job_source = SourceSnapshot(
            user_id=user.id,
            kind="job",
            source_type="text",
            filename=None,
            source_uri=None,
            raw_text="job",
            content_hash="j",
            created_at=now(),
        )
        db.add_all([resume_source, job_source])
        db.flush()
        resume = DocumentVersion(
            user_id=user.id,
            kind="resume",
            version=2,
            source_snapshot_id=resume_source.id,
            parsed_text="resume",
            parsed_structure="{}",
            content_hash="resume-hash",
            confidence=100,
            confirmed_at=now(),
            created_at=now(),
        )
        job_version = DocumentVersion(
            user_id=user.id,
            kind="job",
            version=3,
            source_snapshot_id=job_source.id,
            parsed_text="job",
            parsed_structure="{}",
            content_hash="job-hash",
            confidence=100,
            confirmed_at=now(),
            created_at=now(),
        )
        db.add_all([resume, job_version])
        db.flush()
        scope = MatchScope(
            user_id=user.id,
            resume_version_id=resume.id,
            job_version_id=job_version.id,
            selected_job_id=None,
            created_at=now(),
        )
        db.add(scope)
        db.flush()
        db.add_all(
            [
                RepositorySnapshot(
                    scope_id=scope.id,
                    repository="octo/portfolio",
                    visibility="private",
                    branch="main",
                    commit_sha="abc",
                    selected_paths=["src/private.py"],
                    github_connection_id=None,
                    created_at=now(),
                ),
                JobPreflightSnapshot(
                    scope_id=scope.id,
                    selected_job_id=None,
                    title="Python 後端工程師",
                    content="secret job text",
                    support_status="supported",
                    reason=None,
                    requirements=[{"requirement": "FastAPI"}],
                    critical_thresholds=[{"requirement": "兩年經驗"}],
                    extractor_metadata={},
                    created_at=now(),
                ),
                AnalysisJob(
                    user_id=user.id,
                    scope_id=scope.id,
                    status="completed",
                    stage="result_generation",
                    estimated_min_seconds=60,
                    estimated_max_seconds=120,
                    excluded_repositories=[],
                    partial_analysis=False,
                    created_at=now(),
                    updated_at=now(),
                ),
            ]
        )
        result = MatchResult(
            user_id=user.id,
            scope_id=scope.id,
            version=1,
            total_score=Decimal("82"),
            python_core_score=Decimal("28"),
            required_technology_score=Decimal("34"),
            practical_experience_score=Decimal("20"),
            conclusion="符合",
            summary="固定摘要",
            source_versions={"suggestions": ["補強測試", "補強監控", "不應顯示第四項", "更多"]},
            github_disconnected=False,
            partial_analysis=False,
            excluded_repositories=[],
            created_at=now(),
        )
        db.add(result)
        db.flush()
        db.add_all(
            [
                CapabilityEvidence(
                    result_id=result.id,
                    capability="FastAPI",
                    status=2,
                    source_kind="github",
                    source_reference="octo/portfolio",
                    summary="專案證據",
                ),
                CriticalRequirement(
                    result_id=result.id,
                    requirement="兩年經驗",
                    status=1,
                    job_excerpt="至少兩年",
                    analysis_snapshot={},
                ),
            ]
        )
        interview = InterviewSession(
            user_id=user.id,
            selected_job_id=1,
            resume_version_id=resume.id,
            status="completed",
            duration_minutes=15,
            remaining_seconds=0,
            source_snapshot={"full_capabilities": ["FastAPI", "測試"], "coverage_target": 60},
            capabilities=["FastAPI", "測試"],
            current_capability_index=0,
            current_question=None,
            created_at=now(),
            expires_at=now(),
            updated_at=now(),
        )
        db.add(interview)
        db.flush()
        db.add(
            InterviewEvidenceCard(
                session_id=interview.id,
                sequence=1,
                capability="FastAPI",
                question="如何設計 API？",
                answer_excerpt="我會先界定契約",
                score=80,
                rationale="具體",
                confidence="high",
                created_at=now(),
            )
        )
        return auth, ReportService(auth, now), token, result.id, interview.id


def test_report_is_an_immutable_safe_snapshot() -> None:
    auth, service, token, result_id, interview_id = _setup()
    report = service.create(token, result_id, interview_id)
    snapshot = report["snapshot"]
    assert snapshot["sources"]["github_repositories"] == [
        {"repository": "octo/portfolio", "visibility": "private", "branch": "main", "commit": "abc"}
    ]
    assert "selected_paths" not in str(snapshot)
    assert "secret job text" not in str(snapshot)
    assert snapshot["analysis"]["suggestions"] == ["補強測試", "補強監控", "不應顯示第四項"]
    assert snapshot["interview"]["coverage"] == 50
    assert snapshot["interview"]["answer_depth"] == 80

    with auth.sessions.begin() as db:
        result = db.get(MatchResult, result_id)
        assert result is not None
        result.summary = "已變更"
    assert service.get(token, int(report["id"]))["snapshot"]["analysis"]["summary"] == "固定摘要"


def test_report_requires_completed_sources_and_owner_access() -> None:
    auth, service, token, result_id, interview_id = _setup()
    with auth.sessions.begin() as db:
        interview = db.get(InterviewSession, interview_id)
        assert interview is not None
        interview.status = "active"
    with pytest.raises(ReportError, match="已結束"):
        service.create(token, result_id, interview_id)

    report = service.create(token, result_id, None)
    auth.request_registration("other@example.com", "Other-password-123", "127.0.0.2")
    _, other_token = auth.login("other@example.com", "Other-password-123")
    assert service.list(other_token) == []
    for read_other_report in (
        service.get,
        service.compare_latest,
        service.pdf,
        service.comparison_pdf,
    ):
        with pytest.raises(ReportError) as error:
            read_other_report(other_token, int(report["id"]))
        assert error.value.status_code == 404


def test_latest_report_compares_only_its_immediately_previous_snapshot() -> None:
    auth, service, token, result_id, interview_id = _setup()
    first = service.create(token, result_id, interview_id)

    with auth.sessions.begin() as db:
        result = db.get(MatchResult, result_id)
        requirement = db.scalar(
            select(CriticalRequirement).where(CriticalRequirement.result_id == result_id)
        )
        evidence = db.scalar(
            select(CapabilityEvidence).where(CapabilityEvidence.result_id == result_id)
        )
        assert result is not None and requirement is not None and evidence is not None
        result.total_score = Decimal("90")
        requirement.status = 100
        evidence.status = 100
    second = service.create(token, result_id, interview_id)

    comparison = service.compare_latest(token, int(second["id"]))
    assert comparison["current"]["id"] == second["id"]
    assert comparison["previous"]["id"] == first["id"]
    assert comparison["changes"]["scores"]["total"] == {
        "previous": "82.00", "current": "90.00", "delta": 8.0
    }
    assert comparison["changes"]["critical_requirements"] == [
        {"name": "兩年經驗", "previous": 1, "current": 100}
    ]
    assert comparison["changes"]["evidence"] == [
        {"name": "FastAPI", "previous": 2, "current": 100}
    ]

    with pytest.raises(ReportError, match="最新報告"):
        service.compare_latest(token, int(first["id"]))


def test_pdf_export_uses_only_saved_report_snapshot() -> None:
    auth, service, token, result_id, interview_id = _setup()
    report = service.create(token, result_id, interview_id)

    exported = service.pdf(token, int(report["id"]))

    assert exported.startswith(b"%PDF-")
    assert b"private.py" not in exported
    assert b"secret job text" not in exported
    assert b"selected_paths" not in exported
