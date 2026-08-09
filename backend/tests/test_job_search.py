from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.auth.service import Mailer
from app.jobs.provider import (
    JobListing,
    MultiSourceJobProvider,
    TaiwanJobBankProvider,
    _CardParser,
    _extract_count,
    _extract_detail_counts,
    _is_allowed_1111_job_url,
)
from app.jobs.service import (
    _complete_assessment,
    job_information_sufficiency,
    source_health,
    source_status_issues,
)
from app.main import create_app


class FakeMailer(Mailer):
    def send_verification_code(self, email: str, code: str) -> None:
        pass


def test_source_health_explains_blocked_source_without_bypassing_it() -> None:
    health = source_health({"1111": "partially_blocked"})

    assert health == [
        {
            "source": "1111",
            "status": "partially_blocked",
            "message": "部分搜尋頁面要求驗證或暫時拒絕讀取。",
            "remedy": "請稍後重試、調整搜尋條件，或貼上職缺原文後再分析。",
        }
    ]
    assert source_status_issues({"1111": "partially_blocked"})[0]["code"] == "job_source_blocked"


def test_job_information_sufficiency_requires_content_and_requirements() -> None:
    empty = JobListing("1111", "empty", "Python Engineer", "", "", "", "", "", "https://example.test/empty")
    complete = JobListing(
        "1111", "complete", "Python Engineer", "", "", "", "",
        "Requirements: Python, FastAPI, PostgreSQL", "https://example.test/complete",
    )

    assert job_information_sufficiency(empty)["level"] == "insufficient"
    assert not job_information_sufficiency(empty)["can_analyze"]
    assert job_information_sufficiency(complete)["level"] == "sufficient"
    assert job_information_sufficiency(complete)["can_analyze"]


class FakeJobProvider:
    def search(self, keyword: str) -> list[JobListing]:
        return [
            JobListing(
                source="104",
                external_id="104-abc",
                title=f"{keyword} 工程師",
                company="示範科技",
                location="台北市",
                experience="2年以上",
                salary="月薪 50,000 起",
                summary="負責 API 與資料服務開發",
                url="https://example.com/jobs/104-abc",
            )
        ]


class FakeResponse:
    def __init__(self, html: str) -> None:
        self.html = html

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def read(self) -> bytes:
        return self.html.encode()


def test_provider_parses_job_links_without_exposing_source_html() -> None:
    provider = TaiwanJobBankProvider(
        "104",
        "https://www.104.com.tw/jobs/search/?keyword={keyword}",
        fetcher=lambda request, timeout: FakeResponse(
            '<a href="/job/abc123">Python 後端工程師</a>'
        ),
    )

    results = provider.search("Python 後端")

    assert results[0].source == "104"
    assert results[0].title == "Python 後端工程師"
    assert results[0].url == "https://www.104.com.tw/job/abc123"


def test_provider_collects_multiple_search_pages() -> None:
    requests: list[str] = []

    def fetcher(request, timeout):
        requests.append(request.full_url)
        page = int(request.full_url.rsplit("=", 1)[1])
        return FakeResponse(
            f'<a href="/job/{page}">Python 職缺 {page}</a>' if page <= 2 else ""
        )

    provider = TaiwanJobBankProvider(
        "104",
        "https://example.com/jobs?keyword={keyword}&page={page}",
        fetcher=fetcher,
    )

    results = provider.search("Python")

    assert [item.external_id for item in results] == ["1", "2"]
    assert {
        "https://example.com/jobs?keyword=Python&page=1",
        "https://example.com/jobs?keyword=Python&page=2",
    }.issubset(set(requests))


def test_provider_collects_every_available_public_result_page() -> None:
    requests: list[str] = []

    def fetcher(request, timeout):
        requests.append(request.full_url)
        page = int(request.full_url.rsplit("=", 1)[1])
        return FakeResponse(
            f'<a href="/job/{page}">Python job {page}</a>' if page <= 53 else ""
        )

    provider = TaiwanJobBankProvider(
        "1111",
        "https://example.com/jobs?keyword={keyword}&page={page}",
        fetcher=fetcher,
    )

    assert len(provider.search("Python")) == 53
    assert any("page=54" in request for request in requests)


def test_select_enriches_listing_with_job_detail_before_analysis() -> None:
    def fetcher(request, timeout):
        return FakeResponse(
            "<html><script>ignore()</script><main>職缺描述 Python FastAPI；要求 "
            "Kubernetes 三年以上經驗</main><section><h3>需求人數</h3><span>2 人</span>"
            "</section><section><h3>應徵人數</h3><span>0-10 人</span></section></html>"
        )

    provider = TaiwanJobBankProvider(
        "104", "https://example.com/jobs?keyword={keyword}", fetcher=fetcher
    )
    listing = JobListing(
        "104", "detail-1", "Python 工程師", "測試公司", "台北市", "", "", "",
        "https://example.com/job/detail-1",
    )
    enriched = provider.enrich(listing)

    assert "FastAPI" in enriched.summary
    assert "Kubernetes" in enriched.summary
    assert "ignore" not in enriched.summary
    assert enriched.headcount == "2 人"
    assert enriched.applicant_count == "0-10 人"


def test_provider_extracts_public_headcount_and_applicant_count() -> None:
    text = "徵求 3 人，應徵 12 人"

    assert _extract_count(text, r"(?:需求|招募|徵求|錄取)\s*(\d+)\s*(?:人|名)") == "3 人"
    assert _extract_count(text, r"(?:應徵|已應徵)\s*(\d+)\s*(?:人|名)") == "12 人"


def test_fallback_card_parser_keeps_applicant_count() -> None:
    parser = _CardParser("https://example.com", "1111")
    parser.feed(
        '<div class="item__job job-item" data-eno="x">'
        '<a href="/job/x" title="Python">Python</a>'
        "<p>應徵人數｜0-10 人</p></div>"
    )

    assert parser.results[0].applicant_count == "0-10 人"


def test_provider_extracts_counts_from_detail_heading_and_span() -> None:
    html = """
    <section><h3>需求人數</h3><span>2 人</span></section>
    <section><h3>應徵人數</h3><span>0-10 人</span></section>
    """

    assert _extract_detail_counts(html) == ("2 人", "0-10 人")


def test_provider_does_not_treat_security_verification_as_job_detail() -> None:
    provider = TaiwanJobBankProvider(
        "1111",
        "https://example.com/jobs?keyword={keyword}",
        fetcher=lambda request, timeout: FakeResponse(
            "<html><body>Loading... 安全驗證失敗，請重整頁面重試。</body></html>"
        ),
    )
    listing = JobListing(
        "1111",
        "132778552",
        "Test job",
        "Test company",
        "Taipei",
        "",
        "",
        "",
        "https://www.1111.com.tw/job/132778552/",
        applicant_count="0-10 人",
    )

    enriched = provider.enrich(listing)

    assert enriched.applicant_count == ""
    assert enriched.applicant_count_kind == "unavailable"
    assert enriched.summary == ""


def test_provider_rejects_non_1111_detail_url_without_fetching() -> None:
    fetched = False

    def fetcher(request: object, timeout: int) -> FakeResponse:
        nonlocal fetched
        fetched = True
        return FakeResponse("")

    provider = TaiwanJobBankProvider(
        "1111",
        "https://api.1111.com.tw/search/job?ks={keyword}&page={page}",
        fetcher=fetcher,
    )
    listing = JobListing(
        "1111", "unsafe", "Unsafe", "", "", "", "", "", "http://127.0.0.1/"
    )

    enriched = provider.enrich(listing)

    assert not fetched
    assert enriched.applicant_count_kind == "unavailable"
    assert not _is_allowed_1111_job_url(listing.url)


def test_provider_marks_missing_detail_count_as_unavailable() -> None:
    provider = TaiwanJobBankProvider(
        "1111",
        "https://api.1111.com.tw/search/job?ks={keyword}&page={page}",
        fetcher=lambda request, timeout: FakeResponse(
            "<html><body><h1>Test job</h1><p>Job description</p></body></html>"
        ),
    )
    listing = JobListing(
        "1111",
        "132778552",
        "Test job",
        "Test company",
        "Taipei",
        "",
        "",
        "",
        "https://www.1111.com.tw/job/132778552/",
        applicant_count="0-10 人",
        applicant_count_kind="search_range",
    )

    enriched = provider.enrich(listing)

    assert enriched.applicant_count == ""
    assert enriched.applicant_count_kind == "unavailable"


def test_provider_marks_fetch_failure_as_unavailable() -> None:
    def broken_fetcher(request: object, timeout: int) -> FakeResponse:
        raise TimeoutError

    provider = TaiwanJobBankProvider(
        "1111",
        "https://api.1111.com.tw/search/job?ks={keyword}&page={page}",
        fetcher=broken_fetcher,
    )
    listing = JobListing(
        "1111",
        "132778552",
        "Test job",
        "Test company",
        "Taipei",
        "",
        "",
        "",
        "https://www.1111.com.tw/job/132778552/",
        applicant_count="0-10 人",
        applicant_count_kind="search_range",
    )

    enriched = provider.enrich(listing)

    assert enriched.applicant_count == ""
    assert enriched.applicant_count_kind == "unavailable"


def test_one_unavailable_source_does_not_hide_other_results() -> None:
    class BrokenProvider:
        def search(self, keyword: str) -> list[JobListing]:
            raise RuntimeError("blocked")

    results = MultiSourceJobProvider([BrokenProvider(), FakeJobProvider()]).search("Python")

    assert len(results) == 1
    assert results[0].source == "104"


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
        "locations": [],
        "source_status": {},
        "source_health": [],
        "information_issues": [],
        "results": [
            {
                "source": "104",
                "external_id": "104-abc",
                "title": "Python 工程師",
                "company": "示範科技",
                "location": "台北市",
                "experience": "2年以上",
                "salary": "月薪 50,000 起",
                "summary": "負責 API 與資料服務開發",
                "url": "https://example.com/jobs/104-abc",
                "updated_at": "",
                "headcount": "",
                "applicant_count": "",
                "applicant_count_kind": "unavailable",
            }
        ],
    }


def test_search_returns_actionable_information_issue_when_1111_is_blocked() -> None:
    class BlockedProvider(FakeJobProvider):
        last_status = {"1111": "blocked"}

        def search(self, keyword: str) -> list[JobListing]:
            return []

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=BlockedProvider(),
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "blocked@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "blocked@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "blocked@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))

        response = client.post("/api/v1/jobs/search", json={"keyword": "Python"})

    assert response.status_code == 200
    assert response.json()["results"] == []
    issue = response.json()["information_issues"][0]
    assert issue["code"] == "job_source_blocked"
    assert issue["source"] == "1111"
    assert "調整關鍵字或工作地點" in issue["remedy"]
    assert "貼上標題、原始連結與完整內容" in issue["remedy"]


def test_source_status_issues_ignore_sources_outside_ticket_scope() -> None:
    assert source_status_issues({"104": "blocked"}) == []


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


def test_search_filters_results_by_selected_city() -> None:
    class CityProvider:
        def search(self, keyword: str) -> list[JobListing]:
            return [
                JobListing(
                    "104", "taipei", "Python 工程師", "甲公司", "台北市", "", "", "Python API", ""
                ),
                JobListing(
                    "104", "tainan", "AI 工程師", "乙公司", "台南市", "", "", "機器學習", ""
                ),
            ]

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=CityProvider(),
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
        response = client.post(
            "/api/v1/jobs/search",
            json={"keyword": "工程師", "locations": ["台北市", "台南市"]},
        )
    assert response.status_code == 200
    assert {item["location"] for item in response.json()["results"]} == {"台北市", "台南市"}


def test_search_preserves_every_listing_returned_by_the_python_job_crawler() -> None:
    class MixedProvider:
        def search(self, keyword: str) -> list[JobListing]:
            return [
                JobListing(
                    "1111", "python", "Python 後端工程師", "甲公司", "台北市", "2 年", "",
                    "FastAPI", "https://example.test/python"
                ),
                JobListing(
                    "1111", "senior", "Python 後端工程師", "乙公司", "台北市", "5 年以上", "",
                    "FastAPI", "https://example.test/senior"
                ),
                JobListing(
                    "1111", "marketing", "AI 行銷專員", "丙公司", "台北市", "不拘", "",
                    "行銷", "https://example.test/marketing"
                ),
            ]

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=MixedProvider(),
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
        response = client.post("/api/v1/jobs/search", json={"keyword": "工程師"})

    assert response.status_code == 200
    assert [item["external_id"] for item in response.json()["results"]] == [
        "python", "senior", "marketing"
    ]


def test_member_can_import_pasted_job_content() -> None:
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
        response = client.post(
            "/api/v1/jobs/import",
            json={
                "title": "Python 後端工程師",
                "url": "https://www.104.com.tw/job/example",
                "content": "熟悉 Python、FastAPI 與 Docker，負責後端 API 開發。",
            },
        )

    assert response.status_code == 200
    assert response.json()["source"] == "pasted"
    assert response.json()["title"] == "Python 後端工程師"


def test_member_can_select_job_for_later_analysis() -> None:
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
        response = client.post(
            "/api/v1/jobs/select",
            json={
                "source": "104",
                "external_id": "104-abc",
                "title": "Python 工程師",
                "company": "示範科技",
                "location": "台北市",
                "experience": "",
                "salary": "",
                "summary": "負責 API 開發",
                "url": "https://example.com/jobs/104-abc",
            },
        )

    assert response.status_code == 200
    assert response.json()["id"] == 1
    assert response.json()["headcount"] == ""
    assert response.json()["applicant_count"] == ""
    assert response.json()["applicant_count_kind"] == "unavailable"
    assert response.json()["title"] == "Python 工程師"


def test_member_can_analyse_selected_job_against_resume() -> None:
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
        resume = client.post(
            "/api/v1/documents/versions",
            json={
                "kind": "resume",
                "raw_text": "Python FastAPI Docker developer",
                "source_type": "text",
            },
        ).json()
        selected = client.post(
            "/api/v1/jobs/select",
            json={
                "source": "104",
                "external_id": "104-abc",
                "title": "Python 工程師",
                "company": "示範科技",
                "location": "台北市",
                "experience": "",
                "salary": "",
                "summary": "Python FastAPI Kubernetes",
                "url": "https://example.com/jobs/104-abc",
            },
        ).json()
        response = client.post(
            "/api/v1/jobs/analyze",
            json={"selected_job_id": selected["id"], "resume_version_id": resume["id"]},
        )

    assert response.status_code == 200
    assert response.json()["score"] == 67
    assert response.json()["matched_terms"] == ["fastapi", "python"]
    assert response.json()["missing_terms"] == ["kubernetes"]
    assert response.json()["resume_skills"] == ["docker", "fastapi", "python"]
    assert response.json()["required_skills"] == ["fastapi", "kubernetes", "python"]
    assert "2 / 3" in response.json()["explanation"]


def test_analysis_boundary_receives_complete_resume_and_job() -> None:
    captured: dict[str, str] = {}

    def analyzer(resume: str, job: str) -> dict[str, object]:
        captured["resume"] = resume
        captured["job"] = job
        return {
            "score": 88,
            "matched_terms": ["Python"],
            "missing_terms": ["Kubernetes"],
            "resume_skills": ["Python"],
            "required_skills": ["Python", "Kubernetes"],
            "explanation": "履歷具備 Python，缺少 Kubernetes。",
        }

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=FakeJobProvider(),
        job_analyzer=analyzer,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "boundary@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "boundary@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "boundary@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        resume = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "履歷 Python FastAPI", "source_type": "text"},
        ).json()
        selected = client.post(
            "/api/v1/jobs/select",
            json={
                "source": "pasted", "external_id": "boundary-job", "title": "Python 工程師",
                "company": "測試公司", "location": "台北市", "experience": "3 年",
                "salary": "60000", "summary": "Python Kubernetes", "url": "https://example.com/job",
            },
        ).json()
        response = client.post(
            "/api/v1/jobs/analyze",
            json={"selected_job_id": selected["id"], "resume_version_id": resume["id"]},
        )

    assert response.status_code == 200
    assert captured["resume"] == "履歷 Python FastAPI"
    assert "Python 工程師" in captured["job"]
    assert "3 年" in captured["job"]
    assert response.json()["score"] == 88
    assert response.json()["explanation"] == "履歷具備 Python，缺少 Kubernetes。"


def test_analysis_returns_all_blocking_information_issues_without_calling_analyzer() -> None:
    analyzer_calls = 0

    def analyzer(resume: str, job: str) -> dict[str, object]:
        nonlocal analyzer_calls
        analyzer_calls += 1
        return {}

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=FakeJobProvider(),
        job_analyzer=analyzer,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "missing@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "missing@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "missing@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))

        response = client.post("/api/v1/jobs/analyze", json={})

    assert response.status_code == 422
    issues = response.json()["detail"]["information_issues"]
    assert {issue["code"] for issue in issues} == {
        "resume_version_missing",
        "selected_job_missing",
    }
    assert all(issue["severity"] == "blocking" for issue in issues)
    assert all(
        set(issue) >= {"code", "severity", "message", "impact", "source", "remedy"}
        for issue in issues
    )
    assert analyzer_calls == 0


def test_analysis_reports_unknown_evidence_and_skill_to_strengthen() -> None:
    def analyzer(resume: str, job: str) -> dict[str, object]:
        return {
            "score": 35,
            "matched_terms": [],
            "missing_terms": ["Python"],
            "resume_skills": [],
            "required_skills": ["Python"],
            "explanation": "履歷未出現職缺要求的 Python 證據。",
            "improvement_suggestions": ["補充 Python 專案成果。"],
            "education_assessment": "",
            "language_assessment": "",
            "education_evidence": [],
            "language_evidence": [],
            "job_requirement_evidence": ["Python"],
        }

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=FakeJobProvider(),
        job_analyzer=analyzer,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "unknown@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "unknown@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "unknown@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        resume = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "資料工程工作經驗", "source_type": "text"},
        ).json()
        selected = client.post(
            "/api/v1/jobs/select",
            json={
                "source": "pasted",
                "external_id": "evidence-job",
                "title": "資料工程師",
                "company": "示範公司",
                "location": "台北市",
                "experience": "",
                "salary": "",
                "summary": "學歷要求：碩士以上\n[外語能力] 英文\n[電腦專長] Python",
                "url": "https://example.com/evidence-job",
            },
        ).json()

        response = client.post(
            "/api/v1/jobs/analyze",
            json={"selected_job_id": selected["id"], "resume_version_id": resume["id"]},
        )

    assert response.status_code == 200
    issues = {issue["code"]: issue for issue in response.json()["information_issues"]}
    assert issues["education_evidence_unknown"]["severity"] == "unknown"
    assert issues["education_evidence_unknown"]["evidence"] == [
        "職缺原文：學歷要求：碩士以上"
    ]
    assert issues["language_evidence_unknown"]["severity"] == "unknown"
    assert issues["language_evidence_unknown"]["evidence"] == [
        "職缺原文：[外語能力] 英文"
    ]
    assert issues["skill_evidence_missing"]["status"] == "needs_strengthening"
    assert issues["skill_evidence_missing"]["evidence"] == [
        "職缺原文：[電腦專長] Python"
    ]
    assert "不具備" not in issues["skill_evidence_missing"]["message"]


def test_analysis_blocks_empty_or_unrecognizable_job_content_before_analyzer() -> None:
    analyzer_calls = 0

    def analyzer(resume: str, job: str) -> dict[str, object]:
        nonlocal analyzer_calls
        analyzer_calls += 1
        return {}

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=FakeJobProvider(),
        job_analyzer=analyzer,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "content@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify",
            json={"email": "content@example.com", "code": "482913"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "content@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        resume = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "Python 工程師", "source_type": "text"},
        ).json()
        responses = []
        for suffix, content in (("empty", ""), ("unclear", "公司文化與福利介紹")):
            selected = client.post(
                "/api/v1/jobs/select",
                json={
                    "source": "pasted",
                    "external_id": f"content-{suffix}",
                    "title": "工程師",
                    "company": "示範公司",
                    "location": "台北市",
                    "experience": "",
                    "salary": "",
                    "summary": content,
                    "url": f"https://example.com/content-{suffix}",
                },
            ).json()
            responses.append(
                client.post(
                    "/api/v1/jobs/analyze",
                    json={
                        "selected_job_id": selected["id"],
                        "resume_version_id": resume["id"],
                    },
                )
            )

    assert [response.status_code for response in responses] == [422, 422]
    assert {issue["code"] for issue in responses[0].json()["detail"]["information_issues"]} == {
        "job_content_missing",
        "job_requirements_unrecognizable",
    }
    assert [
        issue["code"] for issue in responses[1].json()["detail"]["information_issues"]
    ] == ["job_requirements_unrecognizable"]
    assert analyzer_calls == 0


def test_empty_ai_assessment_fields_are_completed_with_actionable_guidance() -> None:
    result = _complete_assessment(
        {"missing_terms": ["Kubernetes"]},
        "Python 開發者，學士，英文 TOEIC 800",
        "Python 工程師 Kubernetes",
    )

    assert result["improvement_suggestions"]
    assert "學士" in str(result["education_assessment"])
    assert "TOEIC" in str(result["language_assessment"])


def test_member_can_replace_search_range_with_precise_detail_applicant_count() -> None:
    class PreciseDetailProvider:
        def search(self, keyword: str) -> list[JobListing]:
            return []

        def enrich(self, listing: JobListing) -> JobListing:
            return JobListing(
                **{
                    **listing.serialise(),
                    "applicant_count": "1 ~ 5 人",
                    "applicant_count_kind": "detail_exact",
                }
            )

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=FakeMailer(),
        now=lambda: datetime(2026, 8, 1, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        job_search_provider=PreciseDetailProvider(),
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
        response = client.post(
            "/api/v1/jobs/details",
            json={
                "jobs": [
                    {
                        "source": "1111",
                        "external_id": "132778552",
                        "title": "Test job",
                        "company": "Test company",
                        "location": "Taipei",
                        "experience": "",
                        "salary": "",
                        "summary": "",
                        "url": "https://www.1111.com.tw/job/132778552/",
                        "applicant_count": "0-10 人",
                        "applicant_count_kind": "search_range",
                    }
                ]
            },
        )

    assert response.status_code == 200
    assert response.json()["results"][0]["applicant_count"] == "1 ~ 5 人"
    assert response.json()["results"][0]["applicant_count_kind"] == "detail_exact"
