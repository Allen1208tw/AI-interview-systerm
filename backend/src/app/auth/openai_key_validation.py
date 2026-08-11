"""Minimal, non-persisting validation for a proposed server OpenAI key."""

import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Protocol, cast
from urllib.request import Request, urlopen


class OpenAIKeyValidationError(RuntimeError):
    """A proposed key cannot complete the inexpensive provider check."""


class _ReadableResponse(Protocol):
    def read(self) -> bytes: ...


class _Urlopen(Protocol):
    def __call__(
        self, request: Request, *, timeout: int
    ) -> AbstractContextManager[_ReadableResponse]: ...


_DEFAULT_URLOPEN = cast(_Urlopen, urlopen)
OpenAIKeyValidator = Callable[[str], None]


def openai_key_validator(*, model: str, opener: _Urlopen = _DEFAULT_URLOPEN) -> OpenAIKeyValidator:
    """Return a validator that makes one tiny Responses request with ``store: false``."""

    def validate(api_key: str) -> None:
        request = Request(
            "https://api.openai.com/v1/responses",
            data=json.dumps(
                {
                    "model": model,
                    "input": "Reply with OK.",
                    "max_output_tokens": 16,
                    "store": False,
                }
            ).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with opener(request, timeout=20) as response:
                response.read()
        except Exception as error:
            raise OpenAIKeyValidationError("OpenAI key validation failed") from error

    return validate
