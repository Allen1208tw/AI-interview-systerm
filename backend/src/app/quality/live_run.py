"""Run the release-quality benchmark through the product's real analyzer."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from app.auth.mailer import SmtpMailer
from app.auth.service import AuthService
from app.jobs.openai import OpenAIResumeAnalyzer
from app.quality.benchmarks import (
    AssessmentObservation,
    BenchmarkViolation,
    QualityBenchmark,
    quality_benchmarks,
    validate_assessment,
)
from app.settings import get_settings

Analysis = Callable[[str, str], Mapping[str, object]]


class QualityEvaluationError(Exception):
    pass


def product_assessment_evaluator(
    analyze: Analysis,
) -> Callable[[QualityBenchmark], AssessmentObservation]:
    """Convert the same analysis response used by the product into benchmark evidence."""

    def evaluate(benchmark: QualityBenchmark) -> AssessmentObservation:
        try:
            result = analyze(benchmark.resume_text, benchmark.job_text)
            score = int(str(result["score"]))
        except (KeyError, TypeError, ValueError) as error:
            raise QualityEvaluationError("product analyzer returned an invalid result") from error
        evidence_parts = [
            *_string_list(result, "matched_terms"),
            *_string_list(result, "missing_terms"),
            *_string_list(result, "resume_skills"),
            *_string_list(result, "required_skills"),
            *_string_list(result, "job_requirement_evidence"),
            str(result.get("explanation", "")),
        ]
        threshold_met = result.get("critical_threshold_met")
        if not isinstance(threshold_met, bool):
            raise QualityEvaluationError("product analyzer omitted critical threshold status")
        return AssessmentObservation(
            total_score=score,
            critical_threshold_met=threshold_met,
            evidence_text=" ".join(evidence_parts),
        )

    return evaluate


def _string_list(result: Mapping[str, object], key: str) -> list[str]:
    value = result.get(key, [])
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def run_quality_evaluation(
    evaluator: Callable[[QualityBenchmark], AssessmentObservation],
    benchmarks: Sequence[QualityBenchmark] | None = None,
) -> tuple[BenchmarkViolation, ...]:
    violations: list[BenchmarkViolation] = []
    for benchmark in benchmarks or quality_benchmarks():
        try:
            observation = evaluator(benchmark)
        except Exception as error:
            violations.append(BenchmarkViolation(benchmark.id, "request", str(error)))
            continue
        violations.extend(validate_assessment(benchmark, observation))
    return tuple(violations)


def save_summary(
    directory: str, model: str, violations: Sequence[BenchmarkViolation], total: int
) -> Path:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = Path(directory) / f"quality-{timestamp}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    failed = {item.benchmark_id for item in violations}
    target.write_text(
        json.dumps(
            {
                "created_at": timestamp,
                "model": model,
                "total": total,
                "passed": total - len(failed),
                "failed": len(failed),
                "violations": [asdict(item) for item in violations],
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding="utf-8",
    )
    return target


def main() -> None:
    settings = get_settings()
    owner = None
    if settings.bootstrap_owner_email and settings.bootstrap_owner_password:
        owner = (settings.bootstrap_owner_email, settings.bootstrap_owner_password)
    auth = AuthService(
        settings.database_url,
        SmtpMailer(),
        lambda: datetime.now(UTC),
        lambda: "000000",
        bootstrap_owner=owner,
        smtp_ready=False,
        secret_pepper=settings.auth_secret_pepper,
        settings_encryption_key=settings.settings_encryption_key,
    )
    cases = quality_benchmarks()
    analyzer = OpenAIResumeAnalyzer(auth.shared_openai_key_for_runtime(), settings.openai_model)
    violations = run_quality_evaluation(product_assessment_evaluator(analyzer), cases)
    summary = save_summary(settings.backup_directory, settings.openai_model, violations, len(cases))
    print(
        json.dumps(
            {
                "total": len(cases),
                "failed": len({item.benchmark_id for item in violations}),
                "summary": summary.name,
            }
        )
    )


if __name__ == "__main__":
    main()
