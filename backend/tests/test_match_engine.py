from decimal import Decimal

import pytest

from app.matches.engine import (
    CapabilityAssessment,
    EvidenceSource,
    EvidenceStatus,
    MatchInput,
    calculate_match,
)


def _assessment(
    capability: str,
    status: EvidenceStatus,
    *,
    critical: bool = False,
) -> CapabilityAssessment:
    return CapabilityAssessment(
        capability=capability,
        status=status,
        evidence=(
            EvidenceSource(
                source_kind="resume",
                source_reference="resume:experience",
                summary="Relevant evidence",
            ),
        ),
        is_critical=critical,
    )


def _input(
    *,
    language: EvidenceStatus = EvidenceStatus.DIRECT,
    data: EvidenceStatus = EvidenceStatus.DIRECT,
    execution: EvidenceStatus = EvidenceStatus.DIRECT,
    ecosystem: EvidenceStatus = EvidenceStatus.DIRECT,
    required: tuple[CapabilityAssessment, ...] = (),
    experience: EvidenceStatus = EvidenceStatus.DIRECT,
    outcomes: EvidenceStatus = EvidenceStatus.DIRECT,
) -> MatchInput:
    return MatchInput(
        language_fundamentals=_assessment("language", language),
        data_processing=_assessment("data", data),
        execution_model=_assessment("execution", execution),
        ecosystem_basics=_assessment("ecosystem", ecosystem),
        required_technologies=required,
        practical_experience=_assessment("experience", experience),
        verifiable_outcomes=_assessment("outcomes", outcomes),
    )


def test_calculation_is_deterministic_and_keeps_fractional_weighting_exact() -> None:
    match_input = _input(
        language=EvidenceStatus.PARTIAL,
        required=(_assessment("FastAPI", EvidenceStatus.PARTIAL),),
        outcomes=EvidenceStatus.NONE,
    )

    first = calculate_match(match_input)
    second = calculate_match(match_input)

    assert first == second
    assert first.python_core_score == Decimal("26.25")
    assert first.required_technology_score == Decimal("22.5")
    assert first.practical_experience_score == Decimal("12.5")
    assert first.total_score == Decimal("61.25")
    assert first.conclusion == "matched"


def test_zero_critical_requirement_overrides_a_high_score_but_remains_in_the_average() -> None:
    result = calculate_match(
        _input(
            required=(
                _assessment("FastAPI", EvidenceStatus.DIRECT),
                _assessment("RAG", EvidenceStatus.NONE, critical=True),
            )
        )
    )

    assert result.required_technology_score == Decimal("22.5")
    assert result.total_score == Decimal("77.5")
    assert result.conclusion == "not_matched"
    assert result.critical_requirements_passed is False


@pytest.mark.parametrize(
    ("status", "expected_score"),
    [
        (EvidenceStatus.DIRECT, Decimal("100")),
        (EvidenceStatus.PARTIAL, Decimal("50")),
        (EvidenceStatus.NONE, Decimal("0")),
    ],
)
def test_evidence_statuses_apply_their_exact_percentage(
    status: EvidenceStatus, expected_score: Decimal
) -> None:
    result = calculate_match(
        _input(
            language=status,
            data=status,
            execution=status,
            ecosystem=status,
            required=(_assessment("FastAPI", status),),
            experience=status,
            outcomes=status,
        )
    )

    assert result.total_score == expected_score


def test_empty_non_critical_required_technology_set_scores_zero() -> None:
    result = calculate_match(_input(required=()))

    assert result.required_technology_score == Decimal("0")
    assert result.total_score == Decimal("55")
    assert result.conclusion == "matched"


def test_multiple_required_technologies_are_equally_weighted() -> None:
    result = calculate_match(
        _input(
            required=(
                _assessment("FastAPI", EvidenceStatus.DIRECT),
                _assessment("PostgreSQL", EvidenceStatus.PARTIAL),
                _assessment("Docker", EvidenceStatus.NONE),
            )
        )
    )

    assert result.required_technology_score == Decimal("22.5")
    assert result.total_score == Decimal("77.5")


def test_assessment_rejects_statuses_outside_the_supported_evidence_states() -> None:
    with pytest.raises(ValueError, match="Unsupported evidence status"):
        CapabilityAssessment("Python", 75, ())  # type: ignore[arg-type]
