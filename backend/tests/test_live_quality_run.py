import json

from app.quality.benchmarks import AssessmentObservation, quality_benchmarks
from app.quality.live_run import (
    product_assessment_evaluator,
    run_quality_evaluation,
    save_summary,
)


def test_product_evaluator_uses_product_score_and_evidence() -> None:
    def analyze(_: str, __: str) -> dict[str, object]:
        return {
            "score": 80,
            "matched_terms": ["Python", "FastAPI", "REST API"],
            "missing_terms": [],
            "job_requirement_evidence": ["at least two years of Python production experience"],
            "explanation": "production ownership",
            "critical_threshold_met": True,
        }

    observation = product_assessment_evaluator(analyze)(quality_benchmarks()[0])

    assert observation.total_score == 80
    assert observation.critical_threshold_met is True
    assert "Python" in observation.evidence_text


def test_run_quality_evaluation_collects_failures_without_stopping() -> None:
    cases = quality_benchmarks()[:2]

    def evaluator(case: object) -> AssessmentObservation:
        del case
        return AssessmentObservation(0, False, "no Python FastAPI")

    violations = run_quality_evaluation(evaluator, cases)

    assert {item.benchmark_id for item in violations} == {case.id for case in cases}


def test_save_summary_keeps_only_aggregate_result(tmp_path: object) -> None:
    target = save_summary(str(tmp_path), "test-model", (), 60)
    saved = json.loads(target.read_text(encoding="utf-8"))

    assert saved["total"] == 60
    assert saved["passed"] == 60
    assert "resume" not in target.read_text(encoding="utf-8")
