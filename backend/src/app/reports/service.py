from __future__ import annotations

import builtins
from collections.abc import Callable, Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.service import AuthError, AuthService
from app.documents.models import DocumentVersion
from app.interviews.models import InterviewEvidenceCard, InterviewSession
from app.matches.models import (
    AnalysisJob,
    CapabilityEvidence,
    CriticalRequirement,
    JobPreflightSnapshot,
    MatchResult,
    MatchScope,
    RepositorySnapshot,
)

from .models import UserReport
from .pdf import render_comparison_pdf, render_report_pdf


class ReportError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class ReportService:
    """Build report data from persisted facts only; it never invokes an AI provider."""

    def __init__(self, auth: AuthService, now: Callable[[], datetime]) -> None:
        self.auth = auth
        self.now = now

    def create(
        self, token: str | None, match_result_id: int, interview_session_id: int | None
    ) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            result = self._owned_result(db, user.id, match_result_id)
            scope = db.get(MatchScope, result.scope_id)
            if scope is None:
                raise ReportError(409, "分析來源不完整，無法建立報告。")
            completed = db.scalar(
                select(AnalysisJob.id).where(
                    AnalysisJob.scope_id == scope.id, AnalysisJob.status == "completed"
                )
            )
            if completed is None:
                raise ReportError(409, "只有已完成的職缺分析可以建立報告。")
            interview = self._completed_interview(db, user.id, interview_session_id)
            snapshot = self._snapshot(db, result, scope, interview)
            report = UserReport(
                user_id=user.id,
                match_result_id=result.id,
                interview_session_id=interview.id if interview is not None else None,
                snapshot=snapshot,
                created_at=self.now(),
            )
            db.add(report)
            db.flush()
            return self._serialise(report, include_snapshot=True)

    def list(self, token: str | None) -> list[dict[str, object]]:
        user = self._user(token)
        with self.auth.sessions() as db:
            reports = db.scalars(
                select(UserReport)
                .where(UserReport.user_id == user.id)
                .order_by(UserReport.created_at.desc(), UserReport.id.desc())
            ).all()
            return [self._serialise(report, include_snapshot=False) for report in reports]

    def get(self, token: str | None, report_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions() as db:
            report = db.scalar(
                select(UserReport).where(UserReport.id == report_id, UserReport.user_id == user.id)
            )
            if report is None:
                raise ReportError(404, "找不到報告。")
            return self._serialise(report, include_snapshot=True)

    def compare_latest(self, token: str | None, report_id: int) -> dict[str, object]:
        """Compare the latest report for one exact resume/job version pair with its predecessor.

        Reports themselves remain immutable.  The comparison is a projection of two saved
        snapshots and deliberately never reads live analysis data or invokes an AI provider.
        """
        user = self._user(token)
        with self.auth.sessions() as db:
            current = db.scalar(
                select(UserReport).where(UserReport.id == report_id, UserReport.user_id == user.id)
            )
            if current is None:
                raise ReportError(404, "找不到報告。")
            reports = db.scalars(
                select(UserReport)
                .where(UserReport.user_id == user.id)
                .order_by(UserReport.created_at.desc(), UserReport.id.desc())
            ).all()
            pair = [report for report in reports if self._same_source_pair(current, report)]
            if not pair or pair[0].id != current.id:
                raise ReportError(409, "只能比較此履歷與職缺組合的最新報告。")
            previous = pair[1] if len(pair) > 1 else None
            return self._comparison(current, previous)

    def pdf(self, token: str | None, report_id: int) -> bytes:
        """Return a PDF from the immutable snapshot; no live source is consulted."""
        user = self._user(token)
        with self.auth.sessions() as db:
            report = db.scalar(
                select(UserReport).where(UserReport.id == report_id, UserReport.user_id == user.id)
            )
            if report is None:
                raise ReportError(404, "找不到此報告")
            return render_report_pdf(self._serialise(report, include_snapshot=True))

    def comparison_pdf(self, token: str | None, report_id: int) -> bytes:
        return render_comparison_pdf(self.compare_latest(token, report_id))

    def _user(self, token: str | None) -> User:
        try:
            return self.auth.authenticate(token)
        except AuthError as error:
            raise ReportError(error.status_code, error.detail) from error

    @staticmethod
    def _owned_result(db: Session, user_id: int, result_id: int) -> MatchResult:
        result = db.scalar(
            select(MatchResult).where(MatchResult.id == result_id, MatchResult.user_id == user_id)
        )
        if result is None:
            raise ReportError(404, "找不到分析結果。")
        return result

    @staticmethod
    def _completed_interview(
        db: Session, user_id: int, interview_id: int | None
    ) -> InterviewSession | None:
        if interview_id is None:
            return None
        interview = db.scalar(
            select(InterviewSession).where(
                InterviewSession.id == interview_id, InterviewSession.user_id == user_id
            )
        )
        if interview is None:
            raise ReportError(404, "找不到模擬面試。")
        if interview.status not in {"completed", "expired"}:
            raise ReportError(409, "只有已結束的模擬面試可以納入報告。")
        return interview

    def _snapshot(
        self,
        db: Session,
        result: MatchResult,
        scope: MatchScope,
        interview: InterviewSession | None,
    ) -> dict[str, object]:
        resume = db.get(DocumentVersion, scope.resume_version_id)
        job = db.get(DocumentVersion, scope.job_version_id)
        preflight = db.scalar(
            select(JobPreflightSnapshot).where(JobPreflightSnapshot.scope_id == scope.id)
        )
        repositories = db.scalars(
            select(RepositorySnapshot).where(RepositorySnapshot.scope_id == scope.id)
        ).all()
        evidence = db.scalars(
            select(CapabilityEvidence).where(CapabilityEvidence.result_id == result.id)
        ).all()
        requirements = db.scalars(
            select(CriticalRequirement).where(CriticalRequirement.result_id == result.id)
        ).all()
        job_source = self._document_source(job)
        job_source["title"] = preflight.title if preflight is not None else "未保留職缺標題"
        suggestions = result.source_versions.get("suggestions", [])
        return {
            "rule_version": "goal-10-v1",
            "sources": {
                "resume": self._document_source(resume),
                "job": job_source,
                "github_repositories": [
                    {
                        "repository": item.repository,
                        "visibility": item.visibility,
                        "branch": item.branch,
                        "commit": item.commit_sha,
                    }
                    for item in repositories
                ],
            },
            "analysis": {
                "result_id": result.id,
                "version": result.version,
                "scores": {
                    "total": _decimal(result.total_score),
                    "python_core": _decimal(result.python_core_score),
                    "required_technology": _decimal(result.required_technology_score),
                    "practical_experience": _decimal(result.practical_experience_score),
                },
                "conclusion": result.conclusion,
                "summary": result.summary,
                "partial_analysis": result.partial_analysis,
                "excluded_repositories": list(result.excluded_repositories),
                "suggestions": list(suggestions)[:3] if isinstance(suggestions, list) else [],
                "critical_requirements": [
                    {
                        "requirement": item.requirement,
                        "status": item.status,
                        "job_excerpt": item.job_excerpt,
                    }
                    for item in requirements
                ],
                "evidence": [
                    {
                        "capability": item.capability,
                        "status": item.status,
                        "source_kind": item.source_kind,
                        "source_reference": item.source_reference,
                        "summary": item.summary,
                    }
                    for item in evidence
                ],
            },
            "interview": self._interview_snapshot(db, interview),
            "limitations": self._limitations(result, repositories, interview),
        }

    @staticmethod
    def _document_source(document: DocumentVersion | None) -> dict[str, object]:
        return {
            "version_id": document.id if document is not None else None,
            "version": document.version if document is not None else None,
            "content_hash": document.content_hash if document is not None else None,
        }

    @staticmethod
    def _interview_snapshot(
        db: Session, interview: InterviewSession | None
    ) -> dict[str, object] | None:
        if interview is None:
            return None
        cards = db.scalars(
            select(InterviewEvidenceCard)
            .where(InterviewEvidenceCard.session_id == interview.id)
            .order_by(InterviewEvidenceCard.sequence)
        ).all()
        capabilities = interview.source_snapshot.get("full_capabilities", interview.capabilities)
        all_capabilities = (
            capabilities if isinstance(capabilities, list) else interview.capabilities
        )
        evaluated = {card.capability for card in cards}
        coverage = round(len(evaluated) / len(all_capabilities) * 100) if all_capabilities else 0
        readiness = round(sum(card.score for card in cards) / len(cards)) if cards else 0
        return {
            "session_id": interview.id,
            "duration_minutes": interview.duration_minutes,
            "status": interview.status,
            "coverage": coverage,
            "coverage_target": {15: 70, 30: 80, 45: 90}.get(interview.duration_minutes),
            "answer_depth": readiness,
            "coding_result": interview.source_snapshot.get("coding_result"),
            "evidence_cards": [
                {
                    "capability": card.capability,
                    "question": card.question,
                    "answer_excerpt": card.answer_excerpt,
                    "score": card.score,
                    "rationale": card.rationale,
                }
                for card in cards
            ],
        }

    @staticmethod
    def _limitations(
        result: MatchResult,
        repositories: Sequence[RepositorySnapshot],
        interview: InterviewSession | None,
    ) -> builtins.list[str]:
        limits = ["本報告僅使用建立當下已保存的履歷、職缺與分析結果，不會重新呼叫 AI。"]
        if not repositories:
            limits.append("本次分析未納入 GitHub repository 作品證據。")
        if result.partial_analysis:
            limits.append("部分 repository 已排除，結果可能低估實務經驗。")
        if interview is None:
            limits.append("尚未納入已結束的模擬面試，未包含回答深度評估。")
        return limits

    @staticmethod
    def _serialise(report: UserReport, *, include_snapshot: bool) -> dict[str, object]:
        data: dict[str, object] = {
            "id": report.id,
            "match_result_id": report.match_result_id,
            "interview_session_id": report.interview_session_id,
            "rule_version": report.rule_version,
            "created_at": report.created_at.isoformat(),
        }
        if include_snapshot:
            data["snapshot"] = report.snapshot
        else:
            analysis = report.snapshot.get("analysis", {})
            data["summary"] = {
                "total_score": analysis.get("scores", {}).get("total")
                if isinstance(analysis, dict) and isinstance(analysis.get("scores"), dict)
                else None,
                "conclusion": analysis.get("conclusion") if isinstance(analysis, dict) else None,
            }
        return data

    @staticmethod
    def _same_source_pair(left: UserReport, right: UserReport) -> bool:
        return ReportService._source_pair(left) == ReportService._source_pair(right)

    @staticmethod
    def _source_pair(report: UserReport) -> tuple[object, object]:
        sources = report.snapshot.get("sources", {})
        if not isinstance(sources, dict):
            return (None, None)
        resume = sources.get("resume", {})
        job = sources.get("job", {})
        return (
            resume.get("version_id") if isinstance(resume, dict) else None,
            job.get("version_id") if isinstance(job, dict) else None,
        )

    @classmethod
    def _comparison(
        cls, current: UserReport, previous: UserReport | None
    ) -> dict[str, object]:
        current_snapshot = current.snapshot
        previous_snapshot = previous.snapshot if previous is not None else None
        return {
            "current": cls._serialise(current, include_snapshot=False),
            "previous": cls._serialise(previous, include_snapshot=False) if previous else None,
            "source_pair": {
                "resume_version_id": cls._source_pair(current)[0],
                "job_version_id": cls._source_pair(current)[1],
            },
            "changes": {
                "scores": cls._score_changes(current_snapshot, previous_snapshot),
                "critical_requirements": cls._requirement_changes(
                    current_snapshot, previous_snapshot
                ),
                "evidence": cls._evidence_changes(current_snapshot, previous_snapshot),
                "interview": cls._interview_changes(current_snapshot, previous_snapshot),
            },
        }

    @staticmethod
    def _analysis(snapshot: dict[str, object] | None) -> dict[str, object]:
        if snapshot is None:
            return {}
        value = snapshot.get("analysis", {})
        return value if isinstance(value, dict) else {}

    @classmethod
    def _score_changes(
        cls, current: dict[str, object], previous: dict[str, object] | None
    ) -> dict[str, dict[str, object]]:
        before_scores = cls._analysis(previous).get("scores", {})
        after_scores = cls._analysis(current).get("scores", {})
        before_scores = before_scores if isinstance(before_scores, dict) else {}
        after_scores = after_scores if isinstance(after_scores, dict) else {}
        return {
            key: cls._number_change(after_scores.get(key), before_scores.get(key))
            for key in ("total", "python_core", "required_technology", "practical_experience")
        }

    @classmethod
    def _requirement_changes(
        cls, current: dict[str, object], previous: dict[str, object] | None
    ) -> builtins.list[dict[str, object]]:
        return cls._collection_changes(
            current, previous, "critical_requirements", "requirement", "status"
        )

    @classmethod
    def _evidence_changes(
        cls, current: dict[str, object], previous: dict[str, object] | None
    ) -> builtins.list[dict[str, object]]:
        return cls._collection_changes(current, previous, "evidence", "capability", "status")

    @classmethod
    def _collection_changes(
        cls,
        current: dict[str, object],
        previous: dict[str, object] | None,
        field: str,
        name_field: str,
        value_field: str,
    ) -> builtins.list[dict[str, object]]:
        before = cls._keyed_collection(cls._analysis(previous).get(field), name_field, value_field)
        after = cls._keyed_collection(cls._analysis(current).get(field), name_field, value_field)
        return [
            {"name": name, "previous": before.get(name), "current": after.get(name)}
            for name in sorted(set(before) | set(after))
            if before.get(name) != after.get(name)
        ]

    @staticmethod
    def _keyed_collection(value: object, name_field: str, value_field: str) -> dict[str, object]:
        if not isinstance(value, list):
            return {}
        return {
            item[name_field]: item.get(value_field)
            for item in value
            if isinstance(item, dict) and isinstance(item.get(name_field), str)
        }

    @classmethod
    def _interview_changes(
        cls, current: dict[str, object], previous: dict[str, object] | None
    ) -> dict[str, dict[str, object]]:
        before = previous.get("interview") if previous is not None else None
        after = current.get("interview")
        before = before if isinstance(before, dict) else {}
        after = after if isinstance(after, dict) else {}
        return {
            key: cls._number_change(after.get(key), before.get(key))
            for key in ("coverage", "answer_depth")
        }

    @staticmethod
    def _number_change(current: object, previous: object) -> dict[str, object]:
        try:
            current_number = (
                float(current) if isinstance(current, (int, float, str, Decimal)) else None
            )
            previous_number = (
                float(previous) if isinstance(previous, (int, float, str, Decimal)) else None
            )
        except (TypeError, ValueError):
            current_number, previous_number = None, None
        delta = (
            round(current_number - previous_number, 2)
            if current_number is not None and previous_number is not None
            else None
        )
        return {"previous": previous, "current": current, "delta": delta}


def _decimal(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'))}"
