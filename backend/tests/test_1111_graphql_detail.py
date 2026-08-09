import json

from app.jobs.provider import JobListing, TaiwanJobBankProvider


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def read(self) -> bytes:
        return self.body


def test_graphql_detail_is_used_when_1111_html_is_a_challenge_page() -> None:
    requested_urls: list[str] = []

    def fetcher(request: object, timeout: int) -> FakeResponse:
        del timeout
        url = request.full_url  # type: ignore[attr-defined]
        requested_urls.append(url)
        if "webapi.1111.com.tw/gqlApi/api/job" in url:
            payload = {
                "data": {
                    "getEmpView": {
                        "status": 1,
                        "result": {
                            "position0": "Linux Engineer",
                            "gradeCht": "碩士以上",
                            "experience": "5年工作經驗以上",
                            "matter": "Maintain Linux services.",
                            "additional": "Must automate deployments.",
                            "language": [
                                {"k": "1_英文", "v": "2_中等,3_高等,2_中等,3_高等"}
                            ],
                            "comSkills": [
                                {"k": "100304", "v": "LINUX"},
                                {"k": "100305", "v": "Shell Script"},
                            ],
                            "workSkill": [],
                        },
                    }
                }
            }
            return FakeResponse(json.dumps(payload).encode())
        return FakeResponse(
            b"<html><head><title>Loading...</title>"
            b"<script src='https://cdn.jsdelivr.net/npm/altcha'></script>"
            b"</head></html>"
        )

    provider = TaiwanJobBankProvider(
        "1111",
        "https://example.test/jobs?keyword={keyword}",
        fetcher=fetcher,
    )
    listing = JobListing(
        "1111",
        "132100288",
        "Linux Engineer",
        "Example",
        "Taipei",
        "",
        "",
        "search summary",
        "https://www.1111.com.tw/job/132100288/",
    )

    enriched = provider.enrich(listing)

    assert requested_urls == [
        "https://www.1111.com.tw/job/132100288/",
        "https://webapi.1111.com.tw/gqlApi/api/job",
    ]
    assert enriched.experience == "5年工作經驗以上"
    assert "[學歷要求] 碩士以上" in enriched.summary
    assert "[外語能力] 英文 聽｜中等、說｜高等、讀｜中等、寫｜高等" in enriched.summary
    assert "[電腦專長] LINUX、Shell Script" in enriched.summary
    assert "Maintain Linux services." in enriched.summary
    assert "Must automate deployments." in enriched.summary


def test_textual_language_requirement_is_kept_when_graphql_language_list_is_empty() -> None:
    def fetcher(request: object, timeout: int) -> FakeResponse:
        del timeout
        url = request.full_url  # type: ignore[attr-defined]
        if "webapi.1111.com.tw/gqlApi/api/job" not in url:
            return FakeResponse(b"<title>Loading...</title><script src='altcha'></script>")
        payload = {
            "data": {
                "getEmpView": {
                    "status": 1,
                    "result": {
                        "position0": "Support Engineer",
                        "gradeCht": "大學以上",
                        "experience": "2年以上",
                        "matter": "Provide technical support.",
                        "additional": "需具備英文讀寫能力，日文能力須達 JLPT N2。",
                        "language": [],
                        "comSkills": [],
                        "workSkill": [],
                    },
                }
            }
        }
        return FakeResponse(json.dumps(payload, ensure_ascii=False).encode())

    provider = TaiwanJobBankProvider("1111", "", fetcher=fetcher)
    listing = JobListing(
        "1111", "789", "Support Engineer", "Example", "Taipei", "", "", "",
        "https://www.1111.com.tw/job/789/",
    )

    enriched = provider.enrich(listing)

    assert "[外語能力]" in enriched.summary
    assert "英文讀寫能力" in enriched.summary
    assert "日文能力須達 JLPT N2" in enriched.summary
