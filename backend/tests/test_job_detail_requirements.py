from dataclasses import replace
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.auth.service import Mailer
from app.jobs.provider import JobListing, TaiwanJobBankProvider
from app.main import create_app

DETAIL_HTML = (
    "<ul>\n"
    '  <li class="block"><a href="https://www.1111edu.com.tw/'
    'search_result_course.php?keyword=英文">英文</a> 聽｜ 中等、 說｜ 中等、 '
    '讀｜ 中等、 寫｜ 中等</li>\n'
    '  <li><a href="https://www.1111edu.com.tw/search_result_course.php?'
    'keyword=LINUX"><p>LINUX</p><span>、</span></a></li>\n'
    '  <li><a href="https://www.1111edu.com.tw/search_result_course.php?'
    'keyword=Shell+Script"><p>Shell Script</p><span>、</span></a></li>\n'
    '  <li><a href="https://www.1111edu.com.tw/search_result_course.php?'
    'keyword=Python"><p>Python</p><span>、</span></a></li>\n'
    "</ul>\n"
)


class FakeMailer(Mailer):
    def send_verification_code(self, email: str, code: str) -> None:
        del email, code


class FakeResponse:
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def read(self) -> bytes:
        return DETAIL_HTML.encode()


def test_detail_parser_keeps_language_and_computer_requirements() -> None:
    provider = TaiwanJobBankProvider(
        "1111", "https://example.test/jobs?keyword={keyword}",
        fetcher=lambda request, timeout: FakeResponse(),
    )
    listing = JobListing(
        "1111", "123", "Engineer", "Example", "Taipei", "", "", "search summary",
        "https://www.1111.com.tw/job/123/",
    )

    enriched = provider.enrich(listing)

    assert "英文 聽｜ 中等" in enriched.summary
    assert "LINUX" in enriched.summary
    assert "[電腦專長] LINUX、Shell Script、Python" in enriched.summary
    assert "[外語能力] 英文 聽｜中等、說｜中等、讀｜中等、寫｜中等" in enriched.summary


def test_selecting_1111_job_enriches_nonempty_search_summary_before_analysis() -> None:
    captured: dict[str, str] = {}

    class DetailProvider:
        source = "1111"

        def search(self, keyword: str) -> list[JobListing]:
            del keyword
            return []

        def enrich(self, listing: JobListing) -> JobListing:
            return replace(listing, summary=f"{listing.summary}\n英文 聽｜ 中等、讀｜ 中等\nLINUX")

    def analyzer(resume: str, job: str) -> dict[str, object]:
        captured["resume"] = resume
        captured["job"] = job
        return {
            "score": 70, "matched_terms": [], "missing_terms": ["linux"],
            "resume_skills": [], "required_skills": ["LINUX"], "explanation": "ok",
        }

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:", mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC), verification_code=lambda: "482913",
        smtp_ready=True, job_search_provider=DetailProvider(), job_analyzer=analyzer,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "detail@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "detail@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "detail@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        resume = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "Python", "source_type": "text"},
        ).json()
        selected = client.post("/api/v1/jobs/select", json={
            "source": "1111", "external_id": "123", "title": "Engineer", "company": "Example",
            "location": "Taipei", "experience": "", "salary": "", "summary": "search summary",
            "url": "https://www.1111.com.tw/job/123/",
        }).json()
        response = client.post("/api/v1/jobs/analyze", json={
            "selected_job_id": selected["id"], "resume_version_id": resume["id"],
        })

    assert response.status_code == 200
    assert "英文 聽｜ 中等" in captured["job"]
    assert "LINUX" in captured["job"]
