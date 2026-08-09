import json

from app.interviews.openai import OpenAIInterviewQuestionGenerator


def test_question_generator_uses_strict_schema_and_does_not_store_data() -> None:
    captured: list[dict[str, object]] = []

    def transport(payload: dict[str, object]) -> dict[str, object]:
        captured.append(payload)
        return {
            "output_text": json.dumps(
                {"question": "請說明如何在尖峰流量時驗證 FastAPI API 的回滾方案與監控指標。"}
            )
        }

    question = OpenAIInterviewQuestionGenerator("test-model", transport)(
        {"job": {"title": "Python Engineer", "content": "Build APIs"}, "previous_questions": []}
    )

    assert "FastAPI" in question
    assert captured[0]["store"] is False
    assert captured[0]["text"] == {
        "format": {
            "type": "json_schema",
            "name": "interview_question",
            "strict": True,
            "schema": captured[0]["text"]["format"]["schema"],  # type: ignore[index]
        }
    }
