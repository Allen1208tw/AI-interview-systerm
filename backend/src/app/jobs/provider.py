import json
import re
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, replace
from html import unescape
from html.parser import HTMLParser
from typing import Protocol, cast
from urllib.parse import quote_plus, urljoin, urlparse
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
    updated_at: str = ""
    headcount: str = ""
    applicant_count: str = ""
    applicant_count_kind: str = "unavailable"

    def serialise(self) -> dict[str, str]:
        return asdict(self)


class JobSearchProvider(Protocol):
    def search(self, keyword: str) -> list[JobListing]: ...


class _ReadableResponse(Protocol):
    def read(self) -> bytes: ...


class _JobFetcher(Protocol):
    def __call__(
        self, request: Request, *, timeout: int
    ) -> AbstractContextManager[_ReadableResponse]: ...


_DEFAULT_FETCHER = cast(_JobFetcher, urlopen)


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


class _DetailTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._ignored:
            self._ignored -= 1

    def handle_data(self, data: str) -> None:
        if not self._ignored:
            value = " ".join(data.split())
            if value:
                self.parts.append(value)


class _RequirementListParser(HTMLParser):
    """Collect every 1111 course-link list item from a job detail page."""

    def __init__(self) -> None:
        super().__init__()
        self.computer_skills: list[str] = []
        self.language_requirements: list[str] = []
        self._parts: list[str] | None = None
        self._nested_li_depth = 0
        self._has_course_link = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "li":
            if self._parts is None:
                self._parts = []
                self._nested_li_depth = 0
                self._has_course_link = False
            else:
                self._nested_li_depth += 1
            return
        if self._parts is None or tag != "a":
            return
        href = dict(attrs).get("href") or ""
        parsed = urlparse(href)
        if (
            parsed.hostname == "www.1111edu.com.tw"
            and parsed.path == "/search_result_course.php"
            and "keyword=" in parsed.query
        ):
            self._has_course_link = True

    def handle_data(self, data: str) -> None:
        if self._parts is not None:
            value = " ".join(data.split())
            if value:
                self._parts.append(value)

    def handle_endtag(self, tag: str) -> None:
        if tag != "li" or self._parts is None:
            return
        if self._nested_li_depth:
            self._nested_li_depth -= 1
            return
        text = _normalise_requirement_text(" ".join(self._parts))
        if self._has_course_link and text:
            if any(marker in text for marker in ("聽｜", "說｜", "讀｜", "寫｜")):
                self.language_requirements.append(text)
            else:
                self.computer_skills.append(text)
        self._parts = None


def _normalise_requirement_text(value: str) -> str:
    return re.sub(r"\s*([、｜])\s*", r"\1", value).strip("、 ")


def _unique_in_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result


class _HeadingValueParser(HTMLParser):
    """Read public job counts rendered as an h3 label followed by a span value."""

    def __init__(self) -> None:
        super().__init__()
        self._heading_parts: list[str] | None = None
        self._pending_field: str | None = None
        self._value_parts: list[str] | None = None
        self._value_depth = 0
        self.values: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "h3":
            self._heading_parts = []
        elif tag == "span" and self._pending_field is not None and self._value_parts is None:
            self._value_parts = []
            self._value_depth = 1
        elif self._value_parts is not None:
            self._value_depth += 1

    def handle_data(self, data: str) -> None:
        if self._heading_parts is not None:
            self._heading_parts.append(data)
        if self._value_parts is not None:
            self._value_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "h3" and self._heading_parts is not None:
            heading = "".join(self._heading_parts).replace(" ", "")
            self._heading_parts = None
            self._pending_field = {
                "需求人數": "headcount",
                "應徵人數": "applicant_count",
            }.get(heading)
            return
        if self._value_parts is None:
            return
        self._value_depth -= 1
        if self._value_depth != 0:
            return
        value = _normalise_count(" ".join(self._value_parts))
        if self._pending_field is not None and value:
            self.values[self._pending_field] = value
        self._pending_field = None
        self._value_parts = None


class _CardParser(HTMLParser):
    """Parse the public job-card fields used by 1111's search page."""

    def __init__(self, base_url: str, source: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.source = source
        self.results: list[JobListing] = []
        self.depth = 0
        self.card: dict[str, str] | None = None
        self.capture: str | None = None
        self.buffer: list[str] = []
        self.card_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = set((attributes.get("class") or "").split())
        if tag == "div" and "item__job" in classes and self.card is None:
            self.card = {"external_id": attributes.get("data-eno") or ""}
            self.depth = 1
            return
        if self.card is None:
            return
        self.depth += 1
        href = attributes.get("href") or ""
        if tag == "a" and "/job/" in href:
            self.card["url"] = urljoin(self.base_url, href)
            self.card["title"] = attributes.get("title") or ""
        if tag == "a" and "company" in classes:
            self.capture = "company"
            self.buffer = []
        elif tag == "span" and "experience" in classes:
            self.capture = "experience"
            self.buffer = []
        elif tag == "span" and attributes.get("data-after"):
            self.card.setdefault("salary", attributes["data-after"] or "")
        elif tag in {"span", "div"} and ("area" in classes or "location" in classes):
            self.capture = "location"
            self.buffer = []

    def handle_data(self, data: str) -> None:
        if self.card is not None:
            self.card_text.append(data)
        if self.capture is not None:
            self.buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self.card is None:
            return
        if self.capture is not None and tag in {"a", "span", "div"}:
            value = " ".join("".join(self.buffer).split())
            if value:
                self.card[self.capture] = value
            self.capture = None
            self.buffer = []
        self.depth -= 1
        if self.depth == 0:
            url = self.card.get("url", "")
            title = self.card.get("title", "")
            if title and url:
                applicant_count = _extract_labelled_count(
                    " ".join(self.card_text), "應徵人數"
                )
                self.results.append(
                    JobListing(
                        source=self.source,
                        external_id=self.card.get("external_id") or url.rstrip("/").split("/")[-1],
                        title=title,
                        company=self.card.get("company", ""),
                        location=self.card.get("location", ""),
                        experience=self.card.get("experience", ""),
                        salary=self.card.get("salary", ""),
                        summary="",
                        url=url,
                        applicant_count=applicant_count,
                        applicant_count_kind=(
                            "search_range" if applicant_count else "unavailable"
                        ),
                    )
                )
            self.card = None
            self.card_text = []


def _parse_card_results(html: str, base_url: str, source: str) -> list[JobListing]:
    cards = re.findall(
        r'<div class="item__job\b.*?(?=<div class="item__job\b|$)', html, re.S
    )
    results: list[JobListing] = []
    for card in cards:
        job = re.search(r'data-eno="([^"]+)"', card)
        title = re.search(r'href="(/job/[^"?]+)"[^>]*title="([^"]+)"', card)
        if not title:
            continue
        company = re.search(r'class="company organ"[^>]*>(.*?)</a>', card, re.S)
        experience = re.search(r'data-before="([^"]+)"[^>]*class="experience', card)
        location = re.search(r'class="other".*?data-after="([^"]+)"', card, re.S)
        salary = re.search(r'((?:月薪|年薪|時薪|薪資|面議)[^"<]{0,60})', card)
        def clean(value: str) -> str:
            return " ".join(re.sub(r"<[^>]+>", " ", unescape(value)).split())
        url = urljoin(base_url, title.group(1))
        card_text = clean(card)
        applicant_count = _extract_labelled_count(card_text, "應徵人數")
        results.append(
            JobListing(
                source=source,
                external_id=(job.group(1) if job else url.rstrip("/").split("/")[-1]),
                title=clean(title.group(2)),
                company=clean(company.group(1)) if company else "",
                location=clean(location.group(1)) if location else "",
                experience=clean(experience.group(1)) if experience else "",
                salary=clean(salary.group(1)) if salary else "",
                summary="",
                url=url,
                headcount=_extract_labelled_count(card_text, "需求人數"),
                applicant_count=applicant_count,
                applicant_count_kind=(
                    "search_range" if applicant_count else "unavailable"
                ),
            )
        )
    return results


def _extract_count(text: str, pattern: str) -> str:
    matched = re.search(pattern, text, re.I)
    return f"{matched.group(1)} 人" if matched else ""


def _normalise_count(value: str) -> str:
    compact = " ".join(unescape(value).split())
    matched = re.search(r"(\d+(?:\s*(?:-|~|～|至)\s*\d+)?(?:\s*以上)?)\s*(?:人|名)", compact)
    return f"{matched.group(1)} 人" if matched else ""


def _extract_labelled_count(text: str, label: str) -> str:
    matched = re.search(rf"{label}\s*(?:[:：｜|])?\s*([^\s].{{0,20}})", text)
    return _normalise_count(matched.group(1)) if matched else ""


def _extract_detail_counts(html: str) -> tuple[str, str]:
    parser = _HeadingValueParser()
    parser.feed(html)
    return parser.values.get("headcount", ""), parser.values.get("applicant_count", "")


def _is_allowed_1111_job_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and parsed.hostname in {"www.1111.com.tw", "api.1111.com.tw"}
        and parsed.username is None
        and parsed.password is None
        and port in {None, 443}
        and re.fullmatch(r"/job/[A-Za-z0-9_-]+/?", parsed.path) is not None
    )


_1111_GRAPHQL_URL = "https://webapi.1111.com.tw/gqlApi/api/job"
_1111_DETAIL_QUERY = """
query q($getEmpView:ArgGetEmpViewInput) {
  getEmpView(input:$getEmpView) {
    status
    result {
      position0
      gradeCht
      experience
      matter
      additional
      workSkill
      language { k v }
      comSkills { k v }
    }
  }
}
"""


def _is_1111_challenge(html: str) -> bool:
    lowered = html.casefold()
    return "<title>loading...</title>" in lowered or "altcha" in lowered


def _graphql_label(value: object) -> str:
    text = str(value or "").strip()
    return text.split("_", 1)[-1].strip()


def _graphql_language_requirement(item: object) -> str:
    if not isinstance(item, dict):
        return ""
    language = _graphql_label(item.get("k"))
    levels = [_graphql_label(value) for value in str(item.get("v") or "").split(",")]
    levels = [value for value in levels if value]
    if not language:
        return ""
    labels = ("聽", "說", "讀", "寫")
    details = "、".join(
        f"{label}｜{level}" for label, level in zip(labels, levels, strict=False)
    )
    return f"{language} {details}".strip()


def _textual_language_requirements(text: str) -> list[str]:
    language_marker = re.compile(
        r"英文|英語|日文|日語|韓文|韓語|English|Japanese|Korean|"
        r"TOEIC|TOEFL|IELTS|JLPT",
        re.I,
    )
    requirement_marker = re.compile(
        r"能力|程度|精通|流利|中等|高等|初等|讀寫|聽說|須|需|要求|佳|"
        r"N[1-5]|Fluent|Advanced|Intermediate|Basic",
        re.I,
    )
    candidates = re.split(r"[\n。；;]+", unescape(text))
    return _unique_in_order(
        [
            " ".join(candidate.split()).strip("，,、 ")
            for candidate in candidates
            if language_marker.search(candidate) and requirement_marker.search(candidate)
        ]
    )


class TaiwanJobBankProvider:
    max_pages = 50
    request_timeout_seconds = 10

    def __init__(
        self,
        source: str,
        search_url: str,
        fetcher: _JobFetcher = _DEFAULT_FETCHER,
    ) -> None:
        self.source = source
        self.search_url = search_url
        self.fetcher = fetcher
        self.last_status = "ok"

    def search(self, keyword: str) -> list[JobListing]:
        def fetch_page(page: int) -> tuple[int, list[JobListing], bool]:
            url = self.search_url.format(keyword=quote_plus(keyword), page=page)
            request = Request(url, headers={"User-Agent": "AI-Interview/1.0"})
            with self.fetcher(request, timeout=self.request_timeout_seconds) as response:
                html = response.read().decode("utf-8", errors="ignore")
            if any(marker in html.lower() for marker in ("安全驗證失敗", "驗證碼", "captcha")):
                return page, [], True
            parsed = _parse_card_results(html, url, self.source)
            if not parsed:
                parser = _CardParser(url, self.source)
                parser.feed(html)
                parsed = parser.results
            if not parsed:
                fallback = _LinkParser(url, self.source)
                fallback.feed(html)
                parsed = fallback.results
            return page, parsed, False

        all_results: list[JobListing] = []
        seen: set[str] = set()
        blocked_pages = 0
        # Fetch pages in small batches so the full 50-page search stays usable.
        with ThreadPoolExecutor(max_workers=5) as executor:
            pages = executor.map(fetch_page, range(1, self.max_pages + 1))
            for _, parsed, blocked in pages:
                blocked_pages += int(blocked)
                for item in parsed:
                    if item.external_id not in seen:
                        all_results.append(item)
                        seen.add(item.external_id)
        self.last_status = (
            "blocked" if blocked_pages == self.max_pages
            else "partially_blocked" if blocked_pages
            else "ok"
        )
        return all_results

    def _enrich_from_graphql(self, listing: JobListing) -> JobListing:
        payload = json.dumps(
            {
                "query": _1111_DETAIL_QUERY,
                "variables": {"getEmpView": {"eNo": int(listing.external_id)}},
            }
        ).encode()
        request = Request(
            _1111_GRAPHQL_URL,
            data=payload,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Origin": "https://www.1111.com.tw",
                "Referer": listing.url,
            },
            method="POST",
        )
        with self.fetcher(request, timeout=self.request_timeout_seconds) as response:
            body = json.loads(response.read().decode("utf-8", errors="strict"))
        view = body.get("data", {}).get("getEmpView", {})
        result = view.get("result") if view.get("status") == 1 else None
        if not isinstance(result, dict):
            raise ValueError("1111 detail API returned no job")

        languages = _unique_in_order(
            requirement
            for item in result.get("language") or []
            if (requirement := _graphql_language_requirement(item))
        )
        if not languages:
            languages = _textual_language_requirements(
                "\n".join(
                    [
                        str(result.get("matter") or ""),
                        str(result.get("additional") or ""),
                        str(result.get("workSkill") or ""),
                    ]
                )
            )
        computer_skills = _unique_in_order(
            skill
            for item in result.get("comSkills") or []
            if isinstance(item, dict) and (skill := str(item.get("v") or "").strip())
        )
        sections = [
            str(result.get("matter") or "").strip(),
            str(result.get("additional") or "").strip(),
        ]
        education = str(result.get("gradeCht") or "").strip()
        if education:
            sections.append(f"[學歷要求] {education}")
        if computer_skills:
            sections.append(f"[電腦專長] {'、'.join(computer_skills)}")
        if languages:
            sections.append(f"[外語能力] {'；'.join(languages)}")
        sections = [section for section in sections if section]
        return replace(
            listing,
            title=str(result.get("position0") or listing.title).strip(),
            experience=str(result.get("experience") or listing.experience).strip(),
            summary="\n".join(sections)[:16000] or listing.summary,
        )

    def enrich(self, listing: JobListing) -> JobListing:
        if self.source == "1111" and not _is_allowed_1111_job_url(listing.url):
            return replace(
                listing, applicant_count="", applicant_count_kind="unavailable"
            )
        request = Request(listing.url, headers={"User-Agent": "AI-Interview/1.0"})
        try:
            with self.fetcher(request, timeout=self.request_timeout_seconds) as response:
                html = response.read().decode("utf-8", errors="ignore")
            if self.source == "1111" and _is_1111_challenge(html):
                return self._enrich_from_graphql(listing)
            parser = _DetailTextParser()
            parser.feed(html)
            detail = " ".join(parser.parts)
            if "安全驗證失敗" in detail:
                return replace(
                    listing, applicant_count="", applicant_count_kind="unavailable"
                )
            headcount, applicant_count = _extract_detail_counts(html)
            requirements = _RequirementListParser()
            requirements.feed(html)
            sections = [detail] if detail else [listing.summary]
            computer_skills = _unique_in_order(requirements.computer_skills)
            language_requirements = _unique_in_order(requirements.language_requirements)
            if computer_skills:
                sections.append(f"[電腦專長] {'、'.join(computer_skills)}")
            if language_requirements:
                sections.append(f"[外語能力] {'；'.join(language_requirements)}")
            return replace(
                listing,
                summary="\n".join(sections)[:16000],
                headcount=headcount or listing.headcount,
                applicant_count=applicant_count,
                applicant_count_kind=(
                    "detail_exact" if applicant_count else "unavailable"
                ),
            )
        except Exception:
            if self.source == "1111":
                try:
                    return self._enrich_from_graphql(listing)
                except Exception:
                    pass
            return replace(
                listing, applicant_count="", applicant_count_kind="unavailable"
            )


class MultiSourceJobProvider:
    def __init__(self, providers: list[JobSearchProvider]) -> None:
        self.providers = providers
        self.last_status: dict[str, str] = {}

    def search(self, keyword: str) -> list[JobListing]:
        results: list[JobListing] = []
        for provider in self.providers:
            source = getattr(provider, "source", provider.__class__.__name__)
            try:
                results.extend(provider.search(keyword))
                self.last_status[source] = getattr(provider, "last_status", "ok")
            except Exception:
                # One blocked or unavailable source must not hide results from others.
                self.last_status[source] = "unavailable"
                continue
        return results

    def enrich(self, listing: JobListing) -> JobListing:
        for provider in self.providers:
            if getattr(provider, "source", None) == listing.source:
                enrich = getattr(provider, "enrich", None)
                if enrich is not None:
                    return cast(Callable[[JobListing], JobListing], enrich)(listing)
        return listing


def default_job_search_provider() -> JobSearchProvider:
    return MultiSourceJobProvider(
        [
            TaiwanJobBankProvider("1111", "https://api.1111.com.tw/search/job?ks={keyword}&page={page}"),
        ]
    )
