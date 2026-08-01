from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.auth.service import Mailer
from app.jobs.provider import JobListing
from app.main import create_app


class FakeMailer(Mailer):
    def send_verification_code(self, email: str, code: str) -> None:
        pass


class FakeJobProvider:
    def search(self, keyword: str) -> list[JobListing]:
        return [
            JobListing(
                source="104",
                external_id="104-abc",
                title=f"{keyword} 工程師",
                company="示範科技",
                location="台北市",
                summary="負責 API 與資料服務開發",
                url="https://example.com/jobs/104-abc",
            )
        ]


def test_member_can_search_jobs_by_keyword() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
        smtp_ready=True,
        verification_code=lambda: "482913",
        job_search_provider=FakeJobProvider(),
    )

    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "member@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))

        response = client.post("/api/v1/jobs/search", json={"keyword": "Python"})

    assert response.status_code == 200
    assert response.json() == {
        "keyword": "Python",
        "results": [
            {
                "source": "104",
                "external_id": "104-abc",
                "title": "Python 工程師",
                "company": "示範科技",
                "location": "台北市",
                "summary": "負責 API 與資料服務開發",
                "url": "https://example.com/jobs/104-abc",
            }
        ],
    }


def test_empty_keyword_is_rejected() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=FakeJobProvider(),
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "member@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        response = client.post("/api/v1/jobs/search", json={"keyword": " "})
    assert response.status_code == 422
