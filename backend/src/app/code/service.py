import json
from typing import Protocol
from urllib.error import URLError
from urllib.request import Request, urlopen


class CodeExecutionError(RuntimeError):
    def __init__(self, detail: str, status_code: int = 503) -> None:
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


class CodeExecutor(Protocol):
    def __call__(self, source: str) -> dict[str, object]: ...


def controller_executor(url: str) -> CodeExecutor:
    def execute(source: str) -> dict[str, object]:
        request = Request(
            f"{url.rstrip('/')}/v1/executions",
            data=json.dumps({"source": source}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=190) as response:
                payload = json.loads(response.read())
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            raise CodeExecutionError("程式執行服務暫時無法使用，請稍後再試。") from error
        expected_keys = ("status", "stdout", "stderr")
        if not isinstance(payload, dict) or not all(
            isinstance(payload.get(key), str) for key in expected_keys
        ):
            raise CodeExecutionError("程式執行服務回傳了無效結果。")
        result: dict[str, object] = {key: payload[key] for key in expected_keys}
        if isinstance(payload.get("reason"), str):
            result["reason"] = payload["reason"]
        return result
    return execute
