import base64
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.documents.parser import parse_content
from app.documents.service import DocumentError
from app.main import create_app


def test_local_parser_handles_text_docx_and_rejects_unreadable_pdf() -> None:
    assert parse_content("text", "hello", None) == ("hello", 100)
    import io
    import zipfile

    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", "<w:t>Python</w:t><w:t> FastAPI</w:t>")
    text, confidence = parse_content("docx", None, base64.b64encode(stream.getvalue()).decode())
    assert text == "Python  FastAPI"
    assert confidence == 90
    with pytest.raises(DocumentError, match="PDF 未找到可讀文字"):
        parse_content("pdf", None, base64.b64encode(b"not-a-pdf").decode())


def test_parser_rejects_oversized_uploads_and_docx_expansion() -> None:
    with pytest.raises(DocumentError, match="8 MB"):
        parse_content("pdf", None, base64.b64encode(b"x" * (8 * 1024 * 1024 + 1)).decode())

    import io
    import zipfile

    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"x" * (4 * 1024 * 1024 + 1))
    with pytest.raises(DocumentError, match="DOCX 解壓內容過大"):
        parse_content("docx", None, base64.b64encode(stream.getvalue()).decode())


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


def test_member_versions_are_isolated_and_immutable() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=Mailer(),
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        verification_code=lambda: "000000",
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
    )
    with TestClient(app) as client:
        for email in ("one@example.com", "two@example.com"):
            client.post(
                "/api/v1/auth/register/request",
                json={"email": email, "password": "12345678"},
            )
            client.post(
                "/api/v1/auth/register/verify",
                json={"email": email, "code": "000000"},
            )

        first = client.post(
            "/api/v1/auth/login",
            json={"email": "one@example.com", "password": "12345678"},
        )
        second = client.post(
            "/api/v1/auth/login",
            json={"email": "two@example.com", "password": "12345678"},
        )
        client.cookies.set("session", first.cookies.get("session"))
        created = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "Python developer", "source_type": "text"},
        )
        assert created.status_code == 200
        assert created.json()["version"] == 1
        assert created.json()["needs_review"] is False
        assert created.json()["confirmed"] is False
        assert "Python" in created.json()["parsed_structure"]["skills"]

        second_version = client.post(
            "/api/v1/documents/versions",
            json={
                "kind": "resume",
                "raw_text": "Python developer with FastAPI",
                "source_type": "text",
            },
        )
        assert second_version.json()["version"] == 2
        assert second_version.json()["content_hash"] != created.json()["content_hash"]

        reparsed = client.post(
            f"/api/v1/documents/versions/{created.json()['id']}/reparse"
        )
        assert reparsed.status_code == 200
        assert reparsed.json()["version"] == 1
        assert reparsed.json()["id"] == created.json()["id"]
        assert reparsed.json()["content_hash"] == created.json()["content_hash"]

        listed = client.get("/api/v1/documents/resume/versions")
        assert [item["version"] for item in listed.json()] == [2, 1]

        client.cookies.set("session", second.cookies.get("session"))
        assert client.get("/api/v1/documents/resume/versions").json() == []
        assert client.post(
            f"/api/v1/documents/versions/{created.json()['id']}/confirm"
        ).status_code == 404
        assert client.post(
            f"/api/v1/documents/versions/{created.json()['id']}/reparse"
        ).status_code == 404
        assert (
            client.delete(f"/api/v1/documents/versions/{created.json()['id']}").status_code
            == 404
        )

        client.cookies.set("session", first.cookies.get("session"))
        version_id = second_version.json()["id"]
        assert client.delete(f"/api/v1/documents/versions/{version_id}").status_code == 204
        assert len(client.get("/api/v1/documents/resume/versions").json()) == 1
