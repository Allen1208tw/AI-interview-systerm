"""Shared OpenAI key runtime contract.

This module intentionally contains no storage or platform-protection details.
AI workloads depend only on this safe failure signal when the server's
encrypted configuration cannot provide a usable key.
"""


class SharedOpenAIKeyUnavailable(RuntimeError):
    """Raised when the server cannot safely use its configured OpenAI key."""
