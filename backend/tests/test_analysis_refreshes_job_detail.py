from dataclasses import replace
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.auth.service import Mailer
from app.jobs.provider import JobListing
from app.main import create_app


class FakeMailer(Mailer):
    def send_verification_code(self, email: str, code: str) -> None:
        del email, code


class ChangingDetailProvider:
    source = "1111"

    def __init__(self) -> None:
        self.enrich_calls = 0

    def search(self, keyword: str) -> list[JobListing]:
        del keyword
        return []

    def enrich(self, listing: JobListing) -> JobListing:
        self.enrich_calls += 1
        if self.enrich_calls == 1:
            return replace(listing, summary="old selected summary")
        return replace(
            listing,
            summary=(
                "[學歷要求] 碩士\n"
                "[外語能力] 英文 聽｜中等、說｜中等、讀｜中等、寫｜中等\n"
                "[電腦專長] LINUX、Shell Script、Python"
            ),
        )


def test_analysis_refreshes_detail_for_an_already_selected_1111_job() -> None:
    captured: dict[str, str] = {}
    provider = ChangingDetailProvider()

    def analyzer(resume: str, job: str) -> dict[str, object]:
        del resume
        captured["job"] = job
        return {
            "score": 40,
            "matched_terms": [],
            "missing_terms": [],
            "resume_skills": [],
            "required_skills": [],
            "explanation": "ok",
        }

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=provider,
        job_analyzer=analyzer,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "refresh@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "refresh@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "refresh@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        resume = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "大學學士", "source_type": "text"},
        ).json()
        selected = client.post(
            "/api/v1/jobs/select",
            json={
                "source": "1111",
                "external_id": "456",
                "title": "Engineer",
                "company": "Example",
                "location": "Taipei",
                "experience": "",
                "salary": "",
                "summary": "search card",
                "url": "https://www.1111.com.tw/job/456/",
            },
        ).json()
        response = client.post(
            "/api/v1/jobs/analyze",
            json={
                "selected_job_id": selected["id"],
                "resume_version_id": resume["id"],
            },
        )

    assert response.status_code == 200
    assert provider.enrich_calls == 2
    assert "[學歷要求] 碩士" in captured["job"]
    assert "[外語能力] 英文" in captured["job"]
    assert "Shell Script" in captured["job"]
