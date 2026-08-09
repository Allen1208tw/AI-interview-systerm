import json
import re
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Literal, TypedDict, cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import AuthError, AuthService
from app.documents.models import DocumentVersion

from .models import (
    JobAnalysis,
    JobAnalysisRepositoryEvidence,
    JobSourceSnapshot,
    SelectedJob,
)
from .openai import OpenAIAnalysisError
from .provider import JobListing, JobSearchProvider


def _save_repository_evidence(
    db: Session, analysis_id: int, trace: list[dict[str, object]]
) -> None:
    for item in trace:
        db.add(
            JobAnalysisRepositoryEvidence(
                analysis_id=analysis_id,
                repository=str(item["repository"]),
                visibility=str(item["visibility"]),
                branch=str(item["branch"]),
                commit_sha=str(item["commit"]),
                paths=json.dumps(item["paths"], ensure_ascii=False),
            )
        )


class JobSearchError(Exception):
    def __init__(self, status_code: int, detail: object) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(str(detail))


IssueSeverity = Literal["blocking", "unknown"]
IssueStatus = Literal["blocking", "unknown", "needs_strengthening"]


class InformationIssue(TypedDict):
    code: str
    severity: IssueSeverity
    status: IssueStatus
    message: str
    impact: str
    source: str
    remedy: str
    evidence: list[str]


class SourceHealth(TypedDict):
    source: str
    status: str
    message: str
    remedy: str


class JobInformationSufficiency(TypedDict):
    level: Literal["sufficient", "partial", "insufficient"]
    can_analyze: bool
    message: str
    issues: list[InformationIssue]


class JobSearchService:
    def __init__(
        self,
        auth: AuthService,
        provider: JobSearchProvider,
        analyzer: Callable[[str, str], dict[str, object]] | None = None,
    ) -> None:
        self.auth = auth
        self.provider = provider
        self.analyzer = analyzer

    def search(
        self, token: str | None, keyword: str, locations: list[str] | None = None
    ) -> list[JobListing]:
        try:
            self.auth.authenticate(token)
        except AuthError as error:
            raise JobSearchError(error.status_code, error.detail) from error
        cleaned = keyword.strip()
        if not cleaned:
            raise JobSearchError(422, "請輸入職缺關鍵字")
        try:
            results = _deduplicate_listings(self.provider.search(cleaned))
            selected_locations = [item.strip() for item in (locations or []) if item.strip()]
            if selected_locations:
                results = [
                    item
                    for item in results
                    if any(
                        location in f"{item.location} {item.company} {item.summary}"
                        for location in selected_locations
                    )
                ]
            return results
        except Exception as error:
            raise JobSearchError(503, "職缺來源暫時無法使用") from error

    def select(self, token: str | None, listing: JobListing) -> dict[str, object]:
        try:
            user = self.auth.authenticate(token)
        except AuthError as error:
            raise JobSearchError(error.status_code, error.detail) from error
        now = self.auth.now()
        enrich = _job_enricher(self.provider)
        # 1111 search cards only provide a short summary.  A member's explicit
        # selection is the point at which fetching the full public detail is
        # justified, even when the card already contains text.
        if enrich is not None and (listing.source == "1111" or not listing.summary.strip()):
            listing = enrich(listing)
        with self.auth.sessions.begin() as db:
            selected = db.scalar(
                select(SelectedJob).where(
                    SelectedJob.user_id == user.id,
                    SelectedJob.source == listing.source,
                    SelectedJob.external_id == listing.external_id,
                )
            )
            if selected is None:
                selected = SelectedJob(
                    user_id=user.id,
                    source=listing.source,
                    external_id=listing.external_id,
                    title=listing.title,
                    company=listing.company,
                    location=listing.location,
                    experience=listing.experience,
                    salary=listing.salary,
                    summary=listing.summary,
                    url=listing.url,
                    selected_at=now,
                )
                db.add(selected)
                db.flush()
            else:
                selected.title = listing.title
                selected.company = listing.company
                selected.location = listing.location
                selected.experience = listing.experience
                selected.salary = listing.salary
                selected.summary = listing.summary
                selected.url = listing.url
                selected.selected_at = now
            snapshot = JobSourceSnapshot(
                selected_job_id=selected.id,
                source=listing.source,
                source_url=listing.url,
                content=listing.summary,
                captured_at=now,
            )
            db.add(snapshot)
            db.flush()
            return {
                "id": selected.id,
                **listing.serialise(),
                "information_sufficiency": job_information_sufficiency(listing),
            }

    def details(
        self, token: str | None, listings: list[JobListing]
    ) -> list[JobListing]:
        try:
            self.auth.authenticate(token)
        except AuthError as error:
            raise JobSearchError(error.status_code, error.detail) from error
        enrich = _job_enricher(self.provider)
        if enrich is None or not listings:
            return listings

        def load_detail(listing: JobListing) -> JobListing:
            try:
                return enrich(listing)
            except Exception:
                return replace(
                    listing,
                    applicant_count="",
                    applicant_count_kind="unavailable",
                )

        with ThreadPoolExecutor(max_workers=min(5, len(listings))) as executor:
            return list(executor.map(load_detail, listings))

    def analyse(
        self,
        token: str | None,
        selected_job_id: int | None,
        resume_version_id: int | None,
        repository_evidence: str = "",
        repository_trace: list[dict[str, object]] | None = None,
    ) -> dict[str, object]:
        try:
            user = self.auth.authenticate(token)
        except AuthError as error:
            raise JobSearchError(error.status_code, error.detail) from error
        with self.auth.sessions.begin() as db:
            job = (
                db.scalar(
                    select(SelectedJob).where(
                        SelectedJob.id == selected_job_id,
                        SelectedJob.user_id == user.id,
                    )
                )
                if selected_job_id is not None
                else None
            )
            resume = (
                db.scalar(
                    select(DocumentVersion).where(
                        DocumentVersion.id == resume_version_id,
                        DocumentVersion.user_id == user.id,
                        DocumentVersion.kind == "resume",
                    )
                )
                if resume_version_id is not None
                else None
            )
            missing_context = _missing_analysis_context(job is not None, resume is not None)
            if missing_context:
                raise JobSearchError(422, {"information_issues": missing_context})
            assert job is not None and resume is not None
            enrich = _job_enricher(self.provider)
            if enrich is not None and job.source == "1111":
                # Previously selected jobs may only contain the old search-card
                # summary. Refresh public detail at analysis time so the
                # assessment sees current degree, language and skill requirements.
                listing = JobListing(
                    source=job.source,
                    external_id=job.external_id,
                    title=job.title,
                    company=job.company,
                    location=job.location,
                    experience=job.experience,
                    salary=job.salary,
                    summary=job.summary,
                    url=job.url,
                )
                try:
                    refreshed = enrich(listing)
                except Exception:
                    refreshed = listing
                job.title = refreshed.title
                job.company = refreshed.company
                job.location = refreshed.location
                job.experience = refreshed.experience
                job.salary = refreshed.salary
                job.summary = refreshed.summary
                job.url = refreshed.url
            blocking_issues = _job_content_issues(job.summary)
            if blocking_issues:
                raise JobSearchError(422, {"information_issues": blocking_issues})
            job_text = _job_text(job)
            analysis_resume = resume.parsed_text + (
                "\n\n" + repository_evidence if repository_evidence else ""
            )
            if self.analyzer is not None:
                try:
                    result = self.analyzer(analysis_resume, job_text)
                except OpenAIAnalysisError as error:
                    raise JobSearchError(503, str(error)) from error
                result = _complete_assessment(
                    result,
                    analysis_resume,
                    job_text,
                )
                result["information_issues"] = _evidence_issues(analysis_resume, job_text)
                analysis = JobAnalysis(
                    user_id=user.id, selected_job_id=job.id, resume_version_id=resume.id,
                    score=int(str(result["score"])),
                    matched_terms=json.dumps(result["matched_terms"], ensure_ascii=False),
                    missing_terms=json.dumps(result["missing_terms"], ensure_ascii=False),
                    analyzed_at=self.auth.now(),
                )
                db.add(analysis)
                db.flush()
                _save_repository_evidence(db, analysis.id, repository_trace or [])
                return {
                    "id": analysis.id,
                    "selected_job_id": job.id,
                    "resume_version_id": resume.id,
                    "job_title": job.title,
                    "job_language_requirement": _structured_section(
                        job_text, "外語能力"
                    ),
                    "repository_evidence": repository_trace or [],
                    **result,
                }
            required = _skill_terms(job.summary)
            available = _skill_terms(resume.parsed_text) or _terms(resume.parsed_text)
            matched = sorted(required & available)
            missing = sorted(required - available)
            education_terms = re.findall(
                r"(?:博士|碩士|學士|大學|學院|科系|畢業)", resume.parsed_text
            )
            language_terms = _language_terms(resume.parsed_text)
            score = round(len(matched) * 100 / len(required)) if required else 0
            analysis = JobAnalysis(
                user_id=user.id,
                selected_job_id=job.id,
                resume_version_id=resume.id,
                score=score,
                matched_terms=json.dumps(matched, ensure_ascii=False),
                missing_terms=json.dumps(missing, ensure_ascii=False),
                analyzed_at=self.auth.now(),
            )
            db.add(analysis)
            db.flush()
            _save_repository_evidence(db, analysis.id, repository_trace or [])
            result = {
                "id": analysis.id,
                "selected_job_id": job.id,
                "resume_version_id": resume.id,
                "job_title": job.title,
                "job_language_requirement": _structured_section(
                    job.summary, "外語能力"
                ),
                "score": score,
                "matched_terms": matched,
                "missing_terms": missing,
                "resume_skills": sorted(available),
                "required_skills": sorted(required),
                "explanation": (
                    f"履歷符合 {len(matched)} / {len(required)} 項可辨識技能。"
                    if required
                    else "職缺資料沒有可辨識的技能要求，請補充職缺內容後再分析。"
                ),
                "improvement_suggestions": [
                    f"補充與職缺相關的專案成果：{term}" for term in missing[:3]
                ],
                "education_assessment": "請在履歷中清楚標示學位、科系與畢業年份。",
                "language_assessment": "請在履歷中標示外語能力、檢定成績或實際使用情境。",
                "education_evidence": education_terms,
                "language_evidence": language_terms,
                "job_requirement_evidence": sorted(required),
                "repository_evidence": repository_trace or [],
            }
            result["information_issues"] = _evidence_issues(
                resume.parsed_text, job_text
            )
            return result


def _terms(text: str) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[A-Za-z0-9+#.-]{2,}|[\u4e00-\u9fff]{2,}", text)
    }


def _deduplicate_listings(listings: list[JobListing]) -> list[JobListing]:
    seen: set[tuple[str, ...]] = set()
    results: list[JobListing] = []
    for listing in listings:
        company = _normalise_dedupe_text(listing.company)
        title = _normalise_dedupe_text(listing.title)
        # The product definition of a duplicate is one company recruiting one role,
        # including when separate public sources return the same vacancy.
        if company and title:
            key = ("company-role", company, title)
        else:
            identifier = listing.external_id.strip().lower() or listing.url.rstrip("/").lower()
            key = ("source-listing", listing.source.strip().lower(), identifier)
        if key in seen:
            continue
        seen.add(key)
        results.append(listing)
    return results


def _normalise_dedupe_text(value: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", value.casefold())


def _is_supported_python_ai_listing(listing: JobListing) -> bool:
    """Keep the MVP search focused on Python/AI engineering roles."""
    text = " ".join([listing.title, listing.summary]).casefold()
    role_markers = (
        "工程師",
        "engineer",
        "developer",
        "開發",
        "資料工程",
        "data engineer",
        "資料科學",
        "data scientist",
        "機器學習",
    )
    specialty_markers = (
        "python",
        "人工智慧",
        "machine learning",
        "深度學習",
        "資料分析",
        "data analysis",
        "data science",
    )
    has_ai_marker = re.search(r"\bai\b", text) is not None
    return any(marker in text for marker in role_markers) and (
        any(marker in text for marker in specialty_markers) or has_ai_marker
    )


def _job_text(job: SelectedJob) -> str:
    sections = [
        "[職缺基本資料]",
        "\n".join([job.title, job.company, job.location, job.experience, job.salary]),
        "[職缺來源快照]",
        job.summary,
    ]
    return "\n".join(part for part in sections if part)


def _job_enricher(
    provider: JobSearchProvider,
) -> Callable[[JobListing], JobListing] | None:
    enrich: object = getattr(provider, "enrich", None)
    return cast(Callable[[JobListing], JobListing], enrich) if callable(enrich) else None


def _issue(
    code: str,
    severity: IssueSeverity,
    message: str,
    impact: str,
    source: str,
    remedy: str,
    *,
    status: IssueStatus,
    evidence: list[str],
) -> InformationIssue:
    return {
        "code": code,
        "severity": severity,
        "status": status,
        "message": message,
        "impact": impact,
        "source": source,
        "remedy": remedy,
        "evidence": evidence,
    }


def source_health(statuses: dict[str, str]) -> list[SourceHealth]:
    health: list[SourceHealth] = []
    for source, status in statuses.items():
        if status == "ok":
            health.append(
                SourceHealth(
                    source=source,
                    status=status,
                    message="來源可正常讀取。",
                    remedy="",
                )
            )
            continue
        if status == "blocked":
            message = "來源要求驗證或暫時拒絕讀取。"
        elif status == "partially_blocked":
            message = "部分搜尋頁面要求驗證或暫時拒絕讀取。"
        else:
            message = "來源暫時無法讀取。"
        health.append(
            SourceHealth(
                source=source,
                status=status,
                message=message,
                remedy="請稍後重試、調整搜尋條件，或貼上職缺原文後再分析。",
            )
        )
    return health


def source_status_issues(statuses: dict[str, str]) -> list[InformationIssue]:
    issues: list[InformationIssue] = []
    for source, status in statuses.items():
        if source != "1111" or status == "ok":
            continue
        reason = (
            "來源被驗證機制阻擋。"
            if status == "blocked"
            else "部分頁面被驗證機制阻擋，結果可能不完整。"
            if status == "partially_blocked"
            else "來源暫時無法使用。"
        )
        issues.append(
            _issue(
                "job_source_blocked",
                "unknown",
                f"{source}：{reason}",
                "目前無法確認搜尋結果是否完整。",
                source,
                (
                    "請調整關鍵字或工作地點後重試；也可使用手動匯入，"
                    "貼上標題、原始連結與完整內容。"
                ),
                status="unknown",
                evidence=[],
            )
        )
    return issues


def job_information_sufficiency(job: JobListing) -> JobInformationSufficiency:
    issues = _job_content_issues(job.summary)
    if not issues:
        return JobInformationSufficiency(
            level="sufficient",
            can_analyze=True,
            message="職缺內容包含可辨識的需求，可進行精準分析。",
            issues=[],
        )
    if not job.summary.strip():
        level: Literal["partial", "insufficient"] = "insufficient"
        message = "職缺缺少工作內容，無法進行精準分析。"
    else:
        level = "partial"
        message = "職缺內容不足以辨識技術或資格門檻。"
    return JobInformationSufficiency(
        level=level,
        can_analyze=False,
        message=message,
        issues=issues,
    )


def _missing_analysis_context(
    has_job: bool, has_resume: bool
) -> list[InformationIssue]:
    issues: list[InformationIssue] = []
    if not has_resume:
        issues.append(
            _issue(
                "resume_version_missing",
                "blocking",
                "尚未選擇可分析的履歷版本。",
                "缺少履歷內容，無法進行職缺匹配分析。",
                "resume",
                "請先上傳或選擇一份履歷版本。",
                status="blocking",
                evidence=[],
            )
        )
    if not has_job:
        issues.append(
            _issue(
                "selected_job_missing",
                "blocking",
                "尚未選定職缺。",
                "缺少職缺內容，無法判斷匹配情況。",
                "job",
                "請從搜尋結果選定職缺，或使用手動匯入入口。",
                status="blocking",
                evidence=[],
            )
        )
    return issues


def _job_content_issues(job_content: str) -> list[InformationIssue]:
    issues: list[InformationIssue] = []
    if not job_content.strip():
        issues.append(
            _issue(
                "job_content_missing",
                "blocking",
                "選定職缺沒有正文內容。",
                "無法從職缺原文辨識學歷、外語或技能要求。",
                "job",
                "請重新取得職缺詳情，或貼上標題、原始連結與完整內容。",
                status="blocking",
                evidence=[],
            )
        )
    if not _has_recognisable_requirement(job_content):
        issues.append(
            _issue(
                "job_requirements_unrecognizable",
                "blocking",
                "職缺正文沒有可辨識的學歷、外語或技能要求。",
                "無法建立有依據的初步匹配分析。",
                "job",
                "請貼上包含任職要求的完整職缺內容。",
                status="blocking",
                evidence=[],
            )
        )
    return issues


def _has_recognisable_requirement(job_text: str) -> bool:
    return bool(
        _skill_terms(job_text)
        or _job_degree_requirement(job_text)
        or _job_language_requirement(job_text)
    )


def _evidence_issues(resume_text: str, job_text: str) -> list[InformationIssue]:
    issues: list[InformationIssue] = []
    required_degree = _job_degree_requirement(job_text)
    if required_degree is not None and _highest_degree(resume_text) is None:
        issues.append(
            _issue(
                "education_evidence_unknown",
                "unknown",
                "職缺明示學歷門檻，但履歷沒有可辨識的最高學位，無法確認是否符合。",
                "學歷條件不納入確定的符合或不符合結論。",
                "resume",
                "請在履歷補上最高學位、學校、科系與畢業年份。",
                status="unknown",
                evidence=[
                    "職缺原文："
                    + _first_matching_line(job_text, (r"學歷要求", r"教育程度"))
                ],
            )
        )
    language_requirement = _job_language_requirement(job_text)
    if language_requirement and not _language_terms(resume_text):
        issues.append(
            _issue(
                "language_evidence_unknown",
                "unknown",
                "職缺明示外語要求，但履歷沒有可辨識的語言、檢定或使用經驗。",
                "外語條件目前無法確認。",
                "resume",
                "請補上語言能力、檢定成績或實際使用經驗。",
                status="unknown",
                evidence=[
                    "職缺原文："
                    + _first_matching_line(
                        job_text,
                        (r"外語能力", r"外語要求", r"語言能力", r"語言要求"),
                    )
                ],
            )
        )
    missing_skills = sorted(_skill_terms(job_text) - _skill_terms(resume_text))
    if missing_skills:
        labels = "、".join(missing_skills)
        issues.append(
            _issue(
                "skill_evidence_missing",
                "unknown",
                f"履歷未出現 {labels} 的可辨識證據，目前列為待補強。",
                "這些技能不列入已確認的符合項目，但不會阻止初步分析。",
                "resume",
                "請補上相關專案、工作成果、課程或作品連結。",
                status="needs_strengthening",
                evidence=[
                    f"職缺原文：{line}"
                    for line in _matching_lines_for_terms(job_text, missing_skills)
                ],
            )
        )
    return issues


def _first_matching_line(text: str, patterns: tuple[str, ...]) -> str:
    for line in text.splitlines():
        cleaned = line.strip()
        if cleaned and any(re.search(pattern, cleaned, re.I) for pattern in patterns):
            return cleaned[:240]
    return ""


def _matching_lines_for_terms(text: str, terms: list[str]) -> list[str]:
    return _unique_strings(
        line.strip()[:240]
        for line in text.splitlines()
        if line.strip()
        and any(re.search(re.escape(term), line, re.I) for term in terms)
    )




def _skill_terms(text: str) -> set[str]:
    catalog = (
        "python", "java", "javascript", "typescript", "react", "vue", "angular", "fastapi",
        "django", "flask", "node.js", "docker", "kubernetes", "sql", "mysql", "postgresql",
        "redis", "git", "aws", "azure", "gcp", "linux", "shell script", "bash", "powershell",
        "excel", "power bi", "tensorflow",
        "pytorch", "機器學習", "資料分析",
    )
    lowered = text.lower()
    return {skill for skill in catalog if skill in lowered}


def _language_terms(text: str) -> list[str]:
    patterns = (
        r"(?:TOEIC|IELTS|TOEFL|多益|雅思|托福)\s*[:：-]?\s*\d{0,4}",
        r"(?:英文|英語|日文|日語|韓文|韓語|外語)"
        r"[^\s，。；;]{0,20}",
        r"(?:English|Japanese|Korean|Chinese|Mandarin)"
        r"(?:\s*[:：-]?\s*(?:Native|Fluent|Advanced|Intermediate|Basic))?",
    )
    return _unique_strings(
        match.group(0).strip()
        for pattern in patterns
        for match in re.finditer(pattern, text, re.I)
        if match.group(0).strip()
    )


def _unique_strings(values: Iterable[object]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value).strip()
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _complete_assessment(
    result: dict[str, object], resume_text: str, job_text: str
) -> dict[str, object]:
    missing = _string_list(result.get("missing_terms", []))
    suggestions = _string_list(result.get("improvement_suggestions", []))
    if not suggestions:
        suggestions = [
            "在履歷新增與職缺相關的專案成果，具體寫出使用工具、負責範圍與量化結果。"
        ]
        suggestions.extend(
            f"補強技能：{term}，並在履歷加入實作經驗或作品連結。"
            for term in missing[:2]
        )
    education_terms = re.findall(
        r"(?:博士|碩士|學士|大學|學院|科系|畢業)[^\s，。；;]{0,20}", resume_text
    )
    language_terms = _language_terms(resume_text)
    education = str(result.get("education_assessment", "")).strip()
    language = str(result.get("language_assessment", "")).strip()
    required_degree = _job_degree_requirement(job_text)
    resume_degree = _highest_degree(resume_text)
    if required_degree is not None:
        required_name, required_rank = required_degree
        job_degree_line = _first_matching_line(
            job_text, (r"學歷要求", r"教育程度")
        )
        if resume_degree is None:
            education = (
                f"職缺最低學歷要求：{required_name}。履歷未提供可辨識的最高學位，"
                "因此無法確認是否符合。"
            )
            result["education_evidence"] = [f"職缺原文：{job_degree_line}"]
        else:
            resume_name, resume_rank = resume_degree
            resume_degree_line = _first_matching_line(
                resume_text, (re.escape(resume_name),)
            )
            verdict = (
                "未達職缺最低學歷要求"
                if resume_rank < required_rank
                else "符合職缺最低學歷要求"
            )
            education = (
                f"職缺最低學歷要求：{required_name}；履歷可辨識最高學位：{resume_name}。"
                f"結論：{verdict}。"
            )
            result["education_evidence"] = [
                f"職缺原文：{job_degree_line}",
                f"履歷原文：{resume_degree_line}",
            ]
    elif not education or education in {"未提供足夠學歷資訊", "未提供"}:
        education = (
            f"履歷已提供：{'、'.join(education_terms)}。請確認學歷與職缺要求的關聯。"
            if education_terms
            else "履歷未提供可辨識的學歷背景；請補上最高學歷、科系、畢業年份及相關課程。"
        )
    job_language = _job_language_requirement(job_text)
    if job_language:
        job_language_line = _first_matching_line(
            job_text,
            (r"外語能力", r"外語要求", r"語言能力", r"語言要求"),
        )
        if language_terms:
            language = (
                f"職缺外語要求：{job_language}。履歷可辨識外語證據：{'、'.join(language_terms)}。"
                "請依各項聽、說、讀、寫要求確認是否足夠。"
            )
            result["language_evidence"] = [
                f"職缺原文：{job_language_line}",
                *[f"履歷原文：{term}" for term in language_terms],
            ]
        else:
            language = (
                f"職缺外語要求：{job_language}。履歷未提供可辨識的外語能力，"
                "無法確認是否符合。"
            )
            result["language_evidence"] = [f"職缺原文：{job_language_line}"]
    elif language_terms:
        language = (
            f"職缺未列明外語能力要求。履歷可辨識外語證據：{'、'.join(language_terms)}。"
            "本次僅能確認履歷已有外語資訊，無法判定是否符合未明示的職缺門檻。"
        )
        result["language_evidence"] = [
            *[f"履歷原文：{term}" for term in language_terms],
        ]
    else:
        language = (
            "職缺未列明外語能力要求；履歷也未提供可辨識的外語能力，"
            "因此本次無法進行外語程度比對。"
        )
        result["language_evidence"] = []
    result["improvement_suggestions"] = suggestions
    result["education_assessment"] = education
    result["language_assessment"] = language
    if not _string_list(result.get("education_evidence")):
        result["education_evidence"] = education_terms
    if not _string_list(result.get("language_evidence")):
        result["language_evidence"] = language_terms
    if not _string_list(result.get("job_requirement_evidence")):
        result["job_requirement_evidence"] = _matching_lines_for_terms(
            job_text, sorted(_skill_terms(job_text))
        )
    return result


_DEGREE_RANK = {"學士": 1, "大學": 1, "碩士": 2, "博士": 3}


def _highest_degree(text: str) -> tuple[str, int] | None:
    matches = [(name, rank) for name, rank in _DEGREE_RANK.items() if name in text]
    return max(matches, key=lambda item: item[1]) if matches else None


def _job_degree_requirement(text: str) -> tuple[str, int] | None:
    match = re.search(r"(?:\[?(?:學歷要求|教育程度)\]?\s*[:：]?\s*)([^\n]{0,120})", text)
    return _highest_degree(match.group(1)) if match else None


def _job_language_requirement(text: str) -> str:
    structured = _structured_section(text, "外語能力")
    if structured:
        return structured
    match = re.search(
        r"(?:外語能力|外語要求|語言能力|語言要求)\s*[:：]?\s*([^\n]{1,120})",
        text,
        re.I,
    )
    return " ".join(match.group(1).split()) if match else ""


def _structured_section(text: str, label: str) -> str:
    match = re.search(rf"\[{re.escape(label)}\]\s*(.*?)(?=\n\[|\Z)", text, re.S)
    return " ".join(match.group(1).split()) if match else ""


def _string_list(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []
