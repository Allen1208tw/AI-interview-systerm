"""Human-labelled, token-free release benchmarks for the Python core."""

from dataclasses import dataclass


@dataclass(frozen=True)
class QualityBenchmark:
    id: str
    work_context: str
    evidence_profile: str
    job_title: str
    job_text: str
    resume_text: str
    score_range: tuple[int, int]
    critical_threshold_met: bool
    required_evidence_terms: tuple[str, ...]


@dataclass(frozen=True)
class AssessmentObservation:
    total_score: int
    critical_threshold_met: bool
    evidence_text: str


@dataclass(frozen=True)
class BenchmarkViolation:
    benchmark_id: str
    field: str
    detail: str


@dataclass(frozen=True)
class _Context:
    key: str
    title: str
    requirement: str
    technology: str
    deliverable: str


_CONTEXTS = (
    _Context(
        "api-service",
        "Python Backend Engineer",
        "build and maintain FastAPI services",
        "FastAPI",
        "REST API",
    ),
    _Context(
        "data-processing",
        "Python Software Engineer",
        "process production data with Python",
        "pandas",
        "data pipeline",
    ),
    _Context(
        "automation",
        "Python Automation Engineer",
        "automate operational workflows",
        "pytest",
        "automation workflow",
    ),
    _Context(
        "integration",
        "Python Integration Engineer",
        "integrate reliable third-party services",
        "httpx",
        "service integration",
    ),
    _Context(
        "quality",
        "Python Quality Engineer",
        "design maintainable automated tests",
        "pytest",
        "test suite",
    ),
    _Context(
        "operations",
        "Python Platform Engineer",
        "operate Python services in containers",
        "Docker",
        "deployment workflow",
    ),
)

_PROFILES = (
    ("strong", (78, 100), True, "three years", "production ownership"),
    ("partial", (78, 100), True, "two years", "guided delivery"),
    ("skill-only", (35, 70), False, "coursework", "small exercise"),
    ("missing", (0, 45), False, "no relevant experience", "unrelated work"),
    ("critical-miss", (0, 45), False, "three years", "JavaScript-only delivery"),
)


def quality_benchmarks() -> tuple[QualityBenchmark, ...]:
    """Return exactly 60 stable, human-labelled Python-core pairings."""
    cases: list[QualityBenchmark] = []
    for context in _CONTEXTS:
        for profile, score_range, threshold_met, experience, outcome in _PROFILES:
            for variant in (1, 2):
                job_text = (
                    f"Role: {context.title}. Required: at least two years of Python production "
                    f"experience, {context.technology}, and ability to deliver a "
                    f"{context.deliverable}. "
                    f"Work: {context.requirement}. Scenario variant {variant}."
                )
                if profile == "critical-miss":
                    resume_text = (
                        f"{experience} of {outcome}; no Python experience. "
                        f"Has used {context.technology} only in a tutorial."
                    )
                else:
                    resume_text = (
                        f"{experience} of Python production experience. Used {context.technology} "
                        f"to deliver a "
                        f"{context.deliverable} with {outcome}. Scenario variant {variant}."
                    )
                terms = _required_evidence_terms(
                    profile, threshold_met, context.technology, context.deliverable
                )
                cases.append(
                    QualityBenchmark(
                        id=f"python-core-{context.key}-{profile}-{variant}",
                        work_context=context.key,
                        evidence_profile=profile,
                        job_title=context.title,
                        job_text=job_text,
                        resume_text=resume_text,
                        score_range=score_range,
                        critical_threshold_met=threshold_met,
                        required_evidence_terms=terms,
                    )
                )
    return tuple(cases)


def _required_evidence_terms(
    profile: str, threshold_met: bool, technology: str, deliverable: str
) -> tuple[str, ...]:
    if threshold_met:
        return ("Python", technology, deliverable)
    del profile
    return (technology,)


def validate_assessment(
    benchmark: QualityBenchmark, observation: AssessmentObservation
) -> tuple[BenchmarkViolation, ...]:
    """Validate a structured evaluator response without making an AI request."""
    violations: list[BenchmarkViolation] = []
    minimum, maximum = benchmark.score_range
    if not minimum <= observation.total_score <= maximum:
        violations.append(
            BenchmarkViolation(
                benchmark.id,
                "total_score",
                f"expected {minimum}-{maximum}, received {observation.total_score}",
            )
        )
    if observation.critical_threshold_met != benchmark.critical_threshold_met:
        violations.append(
            BenchmarkViolation(
                benchmark.id,
                "critical_threshold_met",
                f"expected {benchmark.critical_threshold_met}",
            )
        )
    evidence = observation.evidence_text.casefold()
    for term in benchmark.required_evidence_terms:
        if term.casefold() not in evidence:
            violations.append(BenchmarkViolation(benchmark.id, "evidence", f"missing {term}"))
    return tuple(violations)
