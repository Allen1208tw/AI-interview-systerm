import re
from pathlib import Path


def test_goal11_acceptance_matrix_has_exactly_49_release_scenarios() -> None:
    matrix = (Path(__file__).parents[2] / "docs" / "goal-11-acceptance-matrix.md").read_text(
        encoding="utf-8"
    )
    identifiers = re.findall(r"\| ([A-E]\d{2}) \|", matrix)

    assert len(identifiers) == 49
    assert len(set(identifiers)) == 49
    assert {prefix: sum(item.startswith(prefix) for item in identifiers) for prefix in "ABCDE"} == {
        "A": 8,
        "B": 12,
        "C": 12,
        "D": 9,
        "E": 8,
    }
