import json
import re
from collections.abc import Callable

from sqlalchemy import select

from app.auth.service import AuthError, AuthService
from app.documents.models import DocumentVersion

from .models import JobAnalysis, SelectedJob
from .openai import OpenAIAnalysisError
from .provider import JobListing, JobSearchProvider


class JobSearchError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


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
            results = self.provider.search(cleaned)
            selected_locations = [item.strip() for item in (locations or []) if item.strip()]
            if selected_locations:
                return [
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
        enrich = getattr(self.provider, "enrich", None)
        if enrich is not None and not listing.summary.strip():
            listing = enrich(listing)
        with self.auth.sessions.begin() as db:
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
            return {"id": selected.id, **listing.serialise()}

    def analyse(
        self, token: str | None, selected_job_id: int, resume_version_id: int
    ) -> dict[str, object]:
        try:
            user = self.auth.authenticate(token)
        except AuthError as error:
            raise JobSearchError(error.status_code, error.detail) from error
        with self.auth.sessions.begin() as db:
            job = db.scalar(
                select(SelectedJob).where(
                    SelectedJob.id == selected_job_id, SelectedJob.user_id == user.id
                )
            )
            resume = db.scalar(
                select(DocumentVersion).where(
                    DocumentVersion.id == resume_version_id,
                    DocumentVersion.user_id == user.id,
                    DocumentVersion.kind == "resume",
                )
            )
            if job is None or resume is None:
                raise JobSearchError(404, "找不到選定職缺或履歷版本")
            if self.analyzer is not None:
                try:
                    result = self.analyzer(
                        resume.parsed_text,
                        "\n".join(
                            [
                                job.title, job.company, job.location,
                                job.experience, job.salary, job.summary,
                            ]
                        ),
                    )
                except OpenAIAnalysisError as error:
                    raise JobSearchError(503, str(error)) from error
                analysis = JobAnalysis(
                    user_id=user.id, selected_job_id=job.id, resume_version_id=resume.id,
                    score=int(str(result["score"])),
                    matched_terms=json.dumps(result["matched_terms"], ensure_ascii=False),
                    missing_terms=json.dumps(result["missing_terms"], ensure_ascii=False),
                    analyzed_at=self.auth.now(),
                )
                db.add(analysis)
                db.flush()
                return {
                    "id": analysis.id,
                    "selected_job_id": job.id,
                    "resume_version_id": resume.id,
                    **result,
                }
            required = _skill_terms(job.summary)
            if not required:
                required = _skill_terms(
                    " ".join([job.title, job.company, job.location, job.experience, job.salary])
                )
            if not required:
                required = _terms(job.summary or job.title)
            available = _skill_terms(resume.parsed_text) or _terms(resume.parsed_text)
            matched = sorted(required & available)
            missing = sorted(required - available)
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
            return {
                "id": analysis.id,
                "selected_job_id": job.id,
                "resume_version_id": resume.id,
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
            }


def _terms(text: str) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[A-Za-z0-9+#.-]{2,}|[\u4e00-\u9fff]{2,}", text)
    }


def _skill_terms(text: str) -> set[str]:
    catalog = (
        "python", "java", "javascript", "typescript", "react", "vue", "angular", "fastapi",
        "django", "flask", "node.js", "docker", "kubernetes", "sql", "mysql", "postgresql",
        "redis", "git", "aws", "azure", "gcp", "linux", "excel", "power bi", "tensorflow",
        "pytorch", "機器學習", "資料分析",
    )
    lowered = text.lower()
    return {skill for skill in catalog if skill in lowered}
