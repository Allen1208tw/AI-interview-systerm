import smtplib
from collections.abc import Callable, Mapping
from email.message import EmailMessage
from types import TracebackType
from typing import Protocol, Self


class SmtpClient(Protocol):
    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> object: ...

    def ehlo(self) -> object: ...

    def starttls(self) -> object: ...

    def login(self, username: str, password: str) -> object: ...

    def send_message(self, message: EmailMessage) -> object: ...


def _open_smtp(host: str, port: int, timeout: float) -> SmtpClient:
    return smtplib.SMTP(host, port, timeout=timeout)


class SmtpMailer:
    def __init__(
        self,
        client_factory: Callable[[str, int, float], SmtpClient] = _open_smtp,
    ) -> None:
        self.client_factory = client_factory

    def _send(
        self,
        recipient: str,
        subject: str,
        body: str,
        smtp_settings: Mapping[str, object],
    ) -> None:
        host = str(smtp_settings["host"])
        port = int(str(smtp_settings["port"]))
        username = str(smtp_settings["username"])
        password = str(smtp_settings["password"])
        sender = str(smtp_settings["sender_email"])
        use_tls = bool(smtp_settings["use_tls"])
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = sender
        message["To"] = recipient
        message.set_content(body)
        with self.client_factory(host, port, 10.0) as client:
            client.ehlo()
            if use_tls:
                client.starttls()
                client.ehlo()
            if username:
                client.login(username, password)
            client.send_message(message)

    def send_code(
        self, recipient: str, code: str, smtp_settings: Mapping[str, object]
    ) -> None:
        self._send(
            recipient,
            "AI 履歷分析與模擬面試系統驗證碼",
            f"您的六位數驗證碼是：{code}\n\n此驗證碼將在 10 分鐘後失效。",
            smtp_settings,
        )

    def send_test(self, recipient: str, smtp_settings: Mapping[str, object]) -> None:
        self._send(
            recipient,
            "SMTP 設定測試成功",
            "AI 履歷分析與模擬面試系統已成功使用這組 SMTP 設定寄信。",
            smtp_settings,
        )
