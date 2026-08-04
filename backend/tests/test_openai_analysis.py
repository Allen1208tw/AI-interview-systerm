import json

from app.jobs.openai import OpenAIResumeAnalyzer


class FakeResponse:
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def read(self) -> bytes:
        return b'{"output_text":"{\\\"score\\\": 70}"}'


def test_openai_analysis_request_disables_response_storage(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_urlopen(request, timeout: int) -> FakeResponse:
        del timeout
        captured.update(json.loads(request.data.decode("utf-8")))
        return FakeResponse()

    monkeypatch.setattr("app.jobs.openai.urlopen", fake_urlopen)

    OpenAIResumeAnalyzer("test-key")("Python", "Python 工程師")

    assert captured["store"] is False
