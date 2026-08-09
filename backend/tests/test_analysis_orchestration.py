from datetime import UTC, datetime

import pytest

from app.auth.service import AuthService
from app.documents import models as document_models  # noqa: F401
from app.jobs import models as job_models  # noqa: F401
from app.matches.engine import CapabilityAssessment, EvidenceSource, EvidenceStatus, MatchInput
from app.matches.service import (
    AnalysisCompletion,
    AnalysisJobDraft,
    JobPreflightDraft,
    MatchError,
    MatchService,
)


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


def _service() -> tuple[MatchService, str]:
    auth = AuthService(
        "sqlite+pysqlite:///:memory:",
        Mailer(),
        lambda: datetime(2026, 8, 8, tzinfo=UTC),
        lambda: "000000",
        ("owner@example.com", "Owner-password-123"),
        True,
    )
    _, token = auth.login("owner@example.com", "Owner-password-123")
    return MatchService(auth, auth.now), token


def _scope_with_supported_preflight(service: MatchService, token: str) -> int:
    scope = service.create_scope(
        token, resume_version_id=1, job_version_id=2, repositories=[]
    )
    service.save_preflight(
        token,
        int(scope["id"]),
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
    return int(scope["id"])


def _input() -> MatchInput:
    evidence = (
        EvidenceSource("resume", "resume:experience", "Direct evidence"),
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


def _queue(service: MatchService, token: str, scope_id: int) -> dict[str, object]:
    estimate = service.estimate_analysis(token, scope_id)
    return service.queue_analysis(
        token,
        scope_id,
        AnalysisJobDraft(
            estimated_min_seconds=int(estimate["min_seconds"]),
            estimated_max_seconds=int(estimate["max_seconds"]),
        ),
    )


def test_analysis_requires_confirming_the_server_estimate_and_supported_preflight() -> None:
    service, token = _service()
    scope_id = _scope_with_supported_preflight(service, token)
    with pytest.raises(MatchError, match="confirmed"):
        service.queue_analysis(token, scope_id, AnalysisJobDraft(1, 2))

    queued = _queue(service, token, scope_id)
    assert queued["status"] == "queued"
    assert queued["stage"] == "repository_reading"


def test_ignored_repository_produces_partial_analysis_with_official_decimal_score() -> None:
    service, token = _service()
    job = _queue(service, token, _scope_with_supported_preflight(service, token))
    job_id = int(job["id"])
    service.pause_for_repository_failure(job_id, "octo/unavailable", "unavailable", "try later")
    resumed = service.ignore_repository(token, job_id)
    assert resumed["status"] == "queued"
    assert resumed["partial_analysis"] is True
    assert resumed["excluded_repositories"] == ["octo/unavailable"]

    completed = service.complete_analysis(job_id, AnalysisCompletion(_input(), "Summary"))
    result = completed["result"]
    assert result["partial_analysis"] is True
    assert result["excluded_repositories"] == ["octo/unavailable"]
    assert result["total_score"] == "100.00"


def test_cancelled_job_cannot_create_a_result() -> None:
    service, token = _service()
    job = _queue(service, token, _scope_with_supported_preflight(service, token))
    service.cancel_analysis(token, int(job["id"]))
    with pytest.raises(MatchError, match="not found"):
        service.complete_analysis(int(job["id"]), AnalysisCompletion(_input(), "Summary"))


def test_repository_failure_can_retry_and_worker_stages_only_move_forward() -> None:
    service, token = _service()
    job = _queue(service, token, _scope_with_supported_preflight(service, token))
    job_id = int(job["id"])
    service.pause_for_repository_failure(job_id, "octo/retry", "timeout", "try later")
    retried = service.retry_repository(token, job_id)
    assert retried["status"] == "queued"
    assert retried["failed_repository"] is None
    assert retried["partial_analysis"] is False
    advanced = service.advance_analysis_stage(job_id, "evidence_extraction")
    assert advanced["stage"] == "evidence_extraction"
    with pytest.raises(MatchError, match="cannot move backwards"):
        service.advance_analysis_stage(job_id, "repository_reading")


def test_worker_results_keep_latest_two_versions_and_expose_evidence() -> None:
    service, token = _service()
    scope_id = _scope_with_supported_preflight(service, token)
    result_ids: list[int] = []
    for number in range(3):
        job = _queue(service, token, scope_id)
        completed = service.complete_analysis(
            int(job["id"]), AnalysisCompletion(_input(), f"Summary {number}", ("Improve",))
        )
        result_ids.append(int(completed["result"]["id"]))
    results = service.list_results(token)
    assert [item["version"] for item in results] == [3, 2]
    assert results[0]["total_score"] == "100.00"
    details = service.get_result(token, int(results[0]["id"]))
    assert details["suggestions"] == ["Improve"]
    assert details["evidence"][0]["source_reference"] == "resume:experience"
    with pytest.raises(MatchError):
        service.get_result(token, result_ids[0])
