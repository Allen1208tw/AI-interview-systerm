import json

import pytest

from app.matches.openai import OpenAIJobPreflightExtractor, OpenAIPreflightError
from app.matches.preflight import PreflightInput, evaluate_job_preflight


def _request() -> dict[str, object]:
    return {
        "instructions": "internal instructions are deliberately ignored by the adapter",
        "job": {
            "title": "Python Engineer",
            "content": "Build Python services with FastAPI and PostgreSQL for our platform.",
        },
    }


def _output() -> dict[str, object]:
    return {
        "support_status": "supported",
        "reason": "The posting has Python engineering requirements.",
        "requirements": [
            {"name": "Python", "job_excerpt": "Python services", "critical": True},
            {"name": "FastAPI", "job_excerpt": "FastAPI", "critical": False},
        ],
    }


def test_responses_adapter_uses_strict_schema_and_keeps_job_as_data() -> None:
    captured: list[dict[str, object]] = []

    def transport(payload: dict[str, object]) -> dict[str, object]:
        captured.append(payload)
        return {"output_text": json.dumps(_output())}

    result = OpenAIJobPreflightExtractor("test-model", transport)(_request())

    assert result == _output()
    payload = captured[0]
    assert payload["store"] is False
    assert "Python services" not in str(payload["instructions"])
    assert payload["text"] == {
        "format": {
            "type": "json_schema",
            "name": "python_job_preflight",
            "strict": True,
            "schema": payload["text"]["format"]["schema"],  # type: ignore[index]
        }
    }
    input_value = payload["input"]
    assert isinstance(input_value, list)
    assert "Python services" in str(input_value)


def test_responses_adapter_rejects_missing_or_non_object_output() -> None:
    def invalid(_: dict[str, object]) -> dict[str, object]:
        return {"output_text": "[]"}

    with pytest.raises(OpenAIPreflightError, match="must be an object"):
        OpenAIJobPreflightExtractor("test-model", invalid)(_request())


def test_responses_adapter_reads_the_standard_raw_responses_output_shape() -> None:
    def transport(_: dict[str, object]) -> dict[str, object]:
        return {
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(_output())}],
                }
            ]
        }

    assert OpenAIJobPreflightExtractor("test-model", transport)(_request()) == _output()


def test_preflight_retries_once_when_transport_response_is_invalid() -> None:
    calls = 0

    def invalid(_: dict[str, object]) -> dict[str, object]:
        nonlocal calls
        calls += 1
        return {"output_text": "not JSON"}

    extractor = OpenAIJobPreflightExtractor("test-model", invalid)
    with pytest.raises(Exception, match="extraction failed"):
        evaluate_job_preflight(
            PreflightInput(
                "Python Engineer",
                "Build Python services with FastAPI and PostgreSQL for our platform.",
            ),
            extractor,
        )
    assert calls == 2
