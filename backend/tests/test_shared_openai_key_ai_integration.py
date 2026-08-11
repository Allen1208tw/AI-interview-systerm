import pytest

from app.auth.shared_openai_key import SharedOpenAIKeyUnavailable
from app.interviews.openai import OpenAIInterviewQuestionError
from app.jobs.openai import OpenAIAnalysisError
from app.matches.openai import OpenAIPreflightError
from app.openai_runtime import (
    shared_key_interview_question_generator,
    shared_key_job_analyzer,
    shared_key_preflight_extractor,
)


def _unavailable() -> str:
    raise SharedOpenAIKeyUnavailable("shared OpenAI key is unavailable")


def test_new_ai_work_fails_closed_when_the_shared_key_is_unavailable() -> None:
    with pytest.raises(OpenAIAnalysisError, match="共用 OpenAI Key"):
        shared_key_job_analyzer(_unavailable, "test-model")("resume", "job")
    with pytest.raises(OpenAIPreflightError, match="共用 OpenAI Key"):
        shared_key_preflight_extractor(_unavailable, "test-model")({})
    with pytest.raises(RuntimeError, match="共用 OpenAI Key"):
        shared_key_interview_question_generator(_unavailable, "test-model")({})


def test_analysis_uses_the_saved_runtime_key_for_each_new_request(monkeypatch) -> None:
    captured: list[tuple[str, str]] = []

    class Analyzer:
        def __init__(self, api_key: str, model: str) -> None:
            captured.append((api_key, model))

        def __call__(self, resume: str, job: str) -> dict[str, object]:
            assert (resume, job) == ("resume", "job")
            return {"score": 80}

    monkeypatch.setattr("app.openai_runtime.OpenAIResumeAnalyzer", Analyzer)

    assert shared_key_job_analyzer(lambda: "saved-key", "test-model")("resume", "job") == {
        "score": 80
    }
    assert captured == [("saved-key", "test-model")]


def test_preflight_and_interview_use_the_saved_runtime_key(monkeypatch) -> None:
    preflight_keys: list[tuple[str, str]] = []
    interview_keys: list[tuple[str, str]] = []

    class Extractor:
        @classmethod
        def from_api_key(cls, api_key: str, model: str) -> "Extractor":
            preflight_keys.append((api_key, model))
            return cls()

        def __call__(self, request: dict[str, object]) -> object:
            return {"request": request}

    class Generator:
        @classmethod
        def from_api_key(cls, api_key: str, model: str) -> "Generator":
            interview_keys.append((api_key, model))
            return cls()

        def __call__(self, request: dict[str, object]) -> str:
            return str(request["question"])

    monkeypatch.setattr("app.openai_runtime.OpenAIJobPreflightExtractor", Extractor)
    monkeypatch.setattr("app.openai_runtime.OpenAIInterviewQuestionGenerator", Generator)

    assert shared_key_preflight_extractor(lambda: "saved-key", "test-model")({"job": {}}) == {
        "request": {"job": {}}
    }
    assert shared_key_interview_question_generator(lambda: "saved-key", "test-model")(
        {"question": "question"}
    ) == "question"
    assert preflight_keys == [("saved-key", "test-model")]
    assert interview_keys == [("saved-key", "test-model")]


def test_existing_provider_errors_are_not_rewritten_as_key_configuration_errors(
    monkeypatch,
) -> None:
    class BrokenGenerator:
        @classmethod
        def from_api_key(cls, api_key: str, model: str) -> "BrokenGenerator":
            del api_key, model
            return cls()

        def __call__(self, request: dict[str, object]) -> str:
            del request
            raise OpenAIInterviewQuestionError("provider timed out")

    monkeypatch.setattr("app.openai_runtime.OpenAIInterviewQuestionGenerator", BrokenGenerator)

    with pytest.raises(OpenAIInterviewQuestionError, match="provider timed out"):
        shared_key_interview_question_generator(lambda: "saved-key", "test-model")({})
