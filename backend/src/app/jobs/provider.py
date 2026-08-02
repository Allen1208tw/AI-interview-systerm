import re
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import quote_plus, urljoin
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class JobListing:
    source: str
    external_id: str
    title: str
    company: str
    location: str
    experience: str
    salary: str
    summary: str
    url: str

    def serialise(self) -> dict[str, str]:
        return asdict(self)


class JobSearchProvider(Protocol):
    def search(self, keyword: str) -> list[JobListing]: ...


class EmptyJobSearchProvider:
    def search(self, keyword: str) -> list[JobListing]:
        return []


class _LinkParser(HTMLParser):
    def __init__(self, base_url: str, source: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.source = source
        self.results: list[JobListing] = []
        self._href: str | None = None
        self._title: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        attributes = dict(attrs)
        href = attributes.get("href")
        if href and re.search(r"/job/[A-Za-z0-9_-]+/?(?:$|[?#])", href):
            self._href = href
            self._title = attributes.get("title")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or self._href is None:
            return
        title = " ".join((self._title or "".join(self._text)).split())
        url = urljoin(self.base_url, self._href)
        if title and not any(item.url == url for item in self.results):
            self.results.append(
                JobListing(
                    source=self.source,
                    external_id=url.rstrip("/").split("/")[-1],
                    title=title,
                    company="",
                    location="",
                    experience="",
                    salary="",
                    summary="",
                    url=url,
                )
            )
        self._href = None
        self._title = None
        self._text = []


class TaiwanJobBankProvider:
    def __init__(self, source: str, search_url: str, fetcher=urlopen) -> None:
        self.source = source
        self.search_url = search_url
        self.fetcher = fetcher

    def search(self, keyword: str) -> list[JobListing]:
        url = self.search_url.format(keyword=quote_plus(keyword))
        request = Request(url, headers={"User-Agent": "AI-Interview/1.0"})
        with self.fetcher(request, timeout=10) as response:
            html = response.read().decode("utf-8", errors="ignore")
        parser = _LinkParser(url, self.source)
        parser.feed(html)
        return parser.results[:20]


class MultiSourceJobProvider:
    def __init__(self, providers: list[JobSearchProvider]) -> None:
        self.providers = providers

    def search(self, keyword: str) -> list[JobListing]:
        results: list[JobListing] = []
        for provider in self.providers:
            try:
                results.extend(provider.search(keyword))
            except Exception:
                # One blocked or unavailable source must not hide results from others.
                continue
        return results


def default_job_search_provider() -> JobSearchProvider:
    return MultiSourceJobProvider(
        [
            TaiwanJobBankProvider("104", "https://www.104.com.tw/jobs/search/?keyword={keyword}"),
            TaiwanJobBankProvider("1111", "https://api.1111.com.tw/search/job?ks={keyword}&page=1"),
        ]
    )
