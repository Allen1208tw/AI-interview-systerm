"""Server-side test cases and behaviour-based Python submission judging."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from .service import CodeExecutor

_RESULT_MARKER = "__AI_INTERVIEW_ACTUAL__"
_MISSING = object()


@dataclass(frozen=True)
class TestCase:
    name: str
    kind: str
    records: list[object]
    expected: list[object]
    tolerance: float = 0.0


@dataclass(frozen=True)
class CodingTaskDefinition:
    identifier: str
    test_cases: tuple[TestCase, ...]

    def public_payload(self) -> list[dict[str, object]]:
        return [
            {"name": case.name, "records": case.records, "expected": case.expected}
            for case in self.test_cases
            if case.kind == "public"
        ]


_PREPARE_RECORDS = CodingTaskDefinition(
    identifier="prepare-records-v1",
    test_cases=(
        TestCase(
            "保留結構正確的紀錄",
            "public",
            [{"id": "api-1", "value": 2}, {"id": "api-2", "value": 4}],
            [{"id": "api-1", "value": 2}, {"id": "api-2", "value": 4}],
        ),
        TestCase(
            "排除缺漏欄位與非數值資料",
            "hidden",
            [
                {"id": "valid", "value": 1},
                {"id": "", "value": 2},
                {"id": "missing"},
                {"id": "wrong-type", "value": "2"},
            ],
            [{"id": "valid", "value": 1}],
        ),
        TestCase("空集合", "edge", [], []),
        TestCase(
            "數值精度",
            "edge",
            [{"id": "latency", "value": 0.1 + 0.2}],
            [{"id": "latency", "value": 0.3}],
            tolerance=0.001,
        ),
    ),
)


def prepare_records_task() -> CodingTaskDefinition:
    return _PREPARE_RECORDS


def judge_submission(executor: CodeExecutor, source: str, task_id: str) -> dict[str, object]:
    task = _task_for(task_id)
    results: list[dict[str, object]] = []
    visible_stdout: list[str] = []
    for case in task.test_cases:
        execution = executor(_case_source(source, case.records))
        status = str(execution.get("status", "exception"))
        stdout = str(execution.get("stdout", ""))
        actual, candidate_stdout = _read_actual(stdout)
        if case.kind != "hidden" and candidate_stdout:
            visible_stdout.append(candidate_stdout)
        if actual is _MISSING:
            if status != "completed":
                return {
                    **execution,
                    "test_summary": {"passed": 0, "total": len(task.test_cases)},
                    "test_cases": [],
                }
            result: dict[str, object] = {
                "name": case.name,
                "kind": case.kind,
                "passed": False,
            }
            if case.kind != "hidden":
                result["error"] = "未能將函式回傳值轉為可判定的資料"
            results.append(result)
            continue
        results.append(
            {
                "name": case.name,
                "kind": case.kind,
                "passed": _equal(actual, case.expected, case.tolerance),
            }
        )
    passed = sum(item["passed"] is True for item in results)
    return {
        "status": "completed" if passed == len(task.test_cases) else "test_failed",
        "stdout": "\n".join(visible_stdout),
        "stderr": "",
        "test_summary": {"passed": passed, "total": len(task.test_cases)},
        "test_cases": results,
    }


def _task_for(task_id: str) -> CodingTaskDefinition:
    if task_id != _PREPARE_RECORDS.identifier:
        raise ValueError("Unknown coding task")
    return _PREPARE_RECORDS


def _read_actual(stdout: str) -> tuple[object, str]:
    marker_index = stdout.rfind(_RESULT_MARKER)
    if marker_index < 0:
        return _MISSING, stdout.rstrip()
    raw_actual = stdout[marker_index + len(_RESULT_MARKER) :].strip()
    try:
        return json.loads(raw_actual), stdout[:marker_index].rstrip()
    except json.JSONDecodeError:
        return _MISSING, stdout[:marker_index].rstrip()


def _equal(actual: object, expected: object, tolerance: float) -> bool:
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(actual, expected, abs_tol=tolerance, rel_tol=tolerance)
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _equal(left, right, tolerance) for left, right in zip(actual, expected, strict=True)
        )
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            _equal(actual[key], expected[key], tolerance) for key in actual
        )
    return actual == expected


def _case_source(source: str, records: list[object]) -> str:
    serialized_records = json.dumps(records, ensure_ascii=False)
    return f'''{source}

# Expected results remain in the API process and are never sent to this sandbox.
import json as _judge_json
_judge_actual = prepare_records({serialized_records})
print("{_RESULT_MARKER}" + _judge_json.dumps(_judge_actual, ensure_ascii=False))
'''
