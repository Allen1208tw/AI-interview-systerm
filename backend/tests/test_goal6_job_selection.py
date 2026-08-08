from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.auth.service import Mailer
from app.jobs.provider import JobListing, MultiSourceJobProvider
from app.jobs.service import _deduplicate_listings
from app.main import create_app


class FakeMailer(Mailer):
    def send_verification_code(self, email: str, code: str) -> None:
        del email, code


class EmptyProvider:
    def search(self, keyword: str) -> list[JobListing]:
        del keyword
        return []


def test_deduplication_keeps_one_copy_per_source_and_external_id() -> None:
    first = JobListing(
        "1111", "same-id", "Python Engineer", "Example", "Taipei", "", "", "",
        "https://example.test/job/1",
    )
    duplicate = JobListing(
        "1111", "same-id", "Python Engineer", "Example", "Taipei", "", "", "",
        "https://example.test/job/1",
    )
    same_role_from_another_source = JobListing(
        "other", "other-id", "Python-Engineer", " Example ", "Taipei", "", "", "",
        "https://example.test/job/2",
    )
    another_role = JobListing(
        "other", "same-id", "ML Engineer", "Example", "Taipei", "", "", "",
        "https://example.test/job/3",
    )

    assert _deduplicate_listings(
        [first, duplicate, same_role_from_another_source, another_role]
    ) == [first, another_role]


def test_a_blocked_source_reports_its_status_without_hiding_other_sources() -> None:
    class BlockedProvider:
        source = "blocked-source"
        last_status = "blocked"

        def search(self, keyword: str) -> list[JobListing]:
            del keyword
            return []

    class AvailableProvider:
        source = "available-source"

        def search(self, keyword: str) -> list[JobListing]:
            del keyword
            return [JobListing("available-source", "one", "Python", "Example", "", "", "", "", "https://example.test/job/one")]

    provider = MultiSourceJobProvider([BlockedProvider(), AvailableProvider()])

    assert len(provider.search("Python")) == 1
    assert provider.last_status == {"blocked-source": "blocked", "available-source": "ok"}


def test_selecting_the_same_job_reuses_one_selected_job_record() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=EmptyProvider(),
    )
    payload = {
        "source": "1111", "external_id": "unique-123", "title": "Python Engineer",
        "company": "Example", "location": "Taipei", "experience": "", "salary": "",
        "summary": "Python FastAPI", "url": "https://example.test/job/unique-123",
    }
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "dedupe@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "dedupe@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "dedupe@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        first = client.post("/api/v1/jobs/select", json=payload)
        second = client.post("/api/v1/jobs/select", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
