"""Deterministic arithmetic for Python software-engineer match results."""

from dataclasses import dataclass
from decimal import Decimal
from enum import IntEnum


class EvidenceStatus(IntEnum):
    """The only evidence strengths accepted by the matching policy."""

    NONE = 0
    PARTIAL = 50
    DIRECT = 100


@dataclass(frozen=True)
class EvidenceSource:
    """A traceable resume or repository source used to support an assessment."""

    source_kind: str
    source_reference: str
    summary: str


@dataclass(frozen=True)
class CapabilityAssessment:
    """Structured evidence for one capability after extraction has completed."""

    capability: str
    status: EvidenceStatus
    evidence: tuple[EvidenceSource, ...]
    is_critical: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.status, EvidenceStatus):
            raise ValueError(f"Unsupported evidence status: {self.status!r}")


@dataclass(frozen=True)
class MatchInput:
    """The fixed input contract for calculating a formal match score."""

    language_fundamentals: CapabilityAssessment
    data_processing: CapabilityAssessment
    execution_model: CapabilityAssessment
    ecosystem_basics: CapabilityAssessment
    required_technologies: tuple[CapabilityAssessment, ...]
    practical_experience: CapabilityAssessment
    verifiable_outcomes: CapabilityAssessment


@dataclass(frozen=True)
class MatchScore:
    """A reproducible score; values are decimals to preserve half-point weights."""

    total_score: Decimal
    python_core_score: Decimal
    required_technology_score: Decimal
    practical_experience_score: Decimal
    conclusion: str
    critical_requirements_passed: bool


_PYTHON_CORE_WEIGHT = Decimal("7.5")
_PRACTICAL_WEIGHT = Decimal("12.5")
_REQUIRED_TECHNOLOGY_WEIGHT = Decimal("45")
_MATCHED = "matched"
_NOT_MATCHED = "not_matched"


def calculate_match(match_input: MatchInput) -> MatchScore:
    """Calculate the formal score without AI, persistence, or transport concerns."""
    python_core_score = sum(
        (
            _weighted(assessment.status, _PYTHON_CORE_WEIGHT)
            for assessment in _python_core(match_input)
        ),
        start=Decimal("0"),
    )
    required_technology_score = _required_technology_score(match_input.required_technologies)
    practical_experience_score = sum(
        (
            _weighted(match_input.practical_experience.status, _PRACTICAL_WEIGHT),
            _weighted(match_input.verifiable_outcomes.status, _PRACTICAL_WEIGHT),
        ),
        start=Decimal("0"),
    )
    critical_requirements_passed = all(
        assessment.status is not EvidenceStatus.NONE
        for assessment in match_input.required_technologies
        if assessment.is_critical
    )
    total_score = python_core_score + required_technology_score + practical_experience_score
    return MatchScore(
        total_score=total_score,
        python_core_score=python_core_score,
        required_technology_score=required_technology_score,
        practical_experience_score=practical_experience_score,
        conclusion=_MATCHED if critical_requirements_passed else _NOT_MATCHED,
        critical_requirements_passed=critical_requirements_passed,
    )


def _python_core(match_input: MatchInput) -> tuple[CapabilityAssessment, ...]:
    return (
        match_input.language_fundamentals,
        match_input.data_processing,
        match_input.execution_model,
        match_input.ecosystem_basics,
    )


def _required_technology_score(
    assessments: tuple[CapabilityAssessment, ...],
) -> Decimal:
    if not assessments:
        return Decimal("0")
    average_status = sum(
        (Decimal(assessment.status) for assessment in assessments), start=Decimal("0")
    ) / len(assessments)
    return _weighted_percentage(average_status, _REQUIRED_TECHNOLOGY_WEIGHT)


def _weighted(status: EvidenceStatus, weight: Decimal) -> Decimal:
    return _weighted_percentage(Decimal(status), weight)


def _weighted_percentage(percentage: Decimal, weight: Decimal) -> Decimal:
    return percentage * weight / Decimal("100")
