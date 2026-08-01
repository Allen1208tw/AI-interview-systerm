from email.message import EmailMessage
from typing import Any

from app.auth.mailer import SmtpMailer


class FakeSmtpClient:
    def __init__(self) -> None:
        self.started_tls = False
        self.credentials: tuple[str, str] | None = None
        self.message: EmailMessage | None = None

    def __enter__(self) -> "FakeSmtpClient":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def ehlo(self) -> None:
        return None

    def starttls(self) -> None:
        self.started_tls = True

    def login(self, username: str, password: str) -> None:
        self.credentials = (username, password)

    def send_message(self, message: EmailMessage) -> None:
        self.message = message


def test_smtp_adapter_uses_tls_authentication_and_six_digit_email() -> None:
    client = FakeSmtpClient()
    opened_with: list[tuple[str, int, float]] = []

    def factory(host: str, port: int, timeout: float) -> Any:
        opened_with.append((host, port, timeout))
        return client

    mailer = SmtpMailer(client_factory=factory)
    mailer.send_code(
        "member@example.com",
        "482913",
        {
            "host": "smtp.example.com",
            "port": 587,
            "username": "mailer@example.com",
            "password": "smtp-secret",
            "sender_email": "mailer@example.com",
            "use_tls": True,
        },
    )

    assert opened_with == [("smtp.example.com", 587, 10.0)]
    assert client.started_tls is True
    assert client.credentials == ("mailer@example.com", "smtp-secret")
    assert client.message is not None
    assert client.message["To"] == "member@example.com"
    assert "482913" in client.message.get_content()
    assert "10 分鐘" in client.message.get_content()
