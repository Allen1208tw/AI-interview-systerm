import json

from app.code.judging import judge_submission


def test_judging_runs_each_case_without_sending_hidden_expected_values_to_sandbox() -> None:
    received: list[str] = []

    def executor(source: str) -> dict[str, object]:
        received.append(source)
        if "wrong-type" in source:
            return {
                "status": "completed",
                "stdout": (
                    "hidden candidate output\n"
                    "__AI_INTERVIEW_ACTUAL__[{\"id\":\"valid\",\"value\":1}]"
                ),
                "stderr": "",
            }
        return {
            "status": "completed",
            "stdout": "public candidate output\n__AI_INTERVIEW_ACTUAL__[]",
            "stderr": "",
        }

    result = judge_submission(
        executor, "def prepare_records(records): return records", "prepare-records-v1"
    )

    assert len(received) == 4
    hidden_source = next(source for source in received if "wrong-type" in source)
    assert '"expected"' not in hidden_source
    assert "保留結構正確的紀錄" not in hidden_source
    assert result["status"] == "test_failed"
    assert result["stdout"] == (
        "public candidate output\npublic candidate output\npublic candidate output"
    )
    assert result["test_summary"] == {"passed": 2, "total": 4}
    assert result["test_cases"] == [
        {"name": "保留結構正確的紀錄", "kind": "public", "passed": False},
        {"name": "排除缺漏欄位與非數值資料", "kind": "hidden", "passed": True},
        {"name": "空集合", "kind": "edge", "passed": True},
        {"name": "數值精度", "kind": "edge", "passed": False},
    ]


def test_judging_compares_numeric_results_on_server_with_tolerance() -> None:
    source = "def prepare_records(records): return records\n"
    generated: list[str] = []

    def executor(program: str) -> dict[str, object]:
        generated.append(program)
        if "latency" in program:
            actual = [{"id": "latency", "value": 0.3005}]
        elif "wrong-type" in program:
            actual = [{"id": "valid", "value": 1}]
        elif "api-1" in program:
            actual = [{"id": "api-1", "value": 2}, {"id": "api-2", "value": 4}]
        else:
            actual = []
        return {
            "status": "completed",
            "stdout": "__AI_INTERVIEW_ACTUAL__" + json.dumps(actual),
            "stderr": "",
        }

    result = judge_submission(executor, source, "prepare-records-v1")

    assert result["status"] == "completed"
    assert result["test_summary"] == {"passed": 4, "total": 4}
    assert all('"expected"' not in program for program in generated)


def test_judging_preserves_syntax_or_runtime_error_without_false_test_feedback() -> None:
    def executor(source: str) -> dict[str, object]:
        del source
        return {"status": "syntax_error", "stdout": "", "stderr": "SyntaxError: invalid syntax"}

    result = judge_submission(executor, "if", "prepare-records-v1")

    assert result["status"] == "syntax_error"
    assert result["test_summary"] == {"passed": 0, "total": 4}
    assert result["test_cases"] == []
