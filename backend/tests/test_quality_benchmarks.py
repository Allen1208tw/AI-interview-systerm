from app.quality.benchmarks import (
    AssessmentObservation,
    quality_benchmarks,
    validate_assessment,
)


def test_release_benchmark_set_has_60_human_labelled_python_core_cases() -> None:
    cases = quality_benchmarks()

    assert len(cases) == 60
    assert len({case.id for case in cases}) == 60
    assert {case.work_context for case in cases} == {
        "api-service",
        "data-processing",
        "automation",
        "integration",
        "quality",
        "operations",
    }
    assert {case.evidence_profile for case in cases} == {
        "strong",
        "partial",
        "skill-only",
        "missing",
        "critical-miss",
    }
    assert all(case.job_title for case in cases)
    assert all(case.job_text.startswith("Role:") for case in cases)
    assert all(case.score_range[0] <= case.score_range[1] for case in cases)


def test_assessment_validation_reports_score_threshold_and_evidence_failures() -> None:
    benchmark = quality_benchmarks()[0]

    violations = validate_assessment(
        benchmark,
        AssessmentObservation(
            total_score=0,
            critical_threshold_met=False,
            evidence_text="no relevant experience",
        ),
    )

    assert {violation.field for violation in violations} == {
        "total_score",
        "critical_threshold_met",
        "evidence",
    }


def test_assessment_validation_accepts_a_result_inside_the_human_labelled_range() -> None:
    benchmark = quality_benchmarks()[0]
    evidence = " ".join(benchmark.required_evidence_terms)

    assert validate_assessment(
        benchmark,
        AssessmentObservation(
            total_score=benchmark.score_range[0],
            critical_threshold_met=benchmark.critical_threshold_met,
            evidence_text=evidence,
        ),
    ) == ()
