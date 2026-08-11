from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.service import AuthError, AuthService
from app.documents.models import DocumentVersion
from app.jobs.models import JobAnalysis, JobAnalysisRepositoryEvidence, SelectedJob
from app.matches.service import MatchError

from .models import InterviewEvidenceCard, InterviewSession

_TARGETS = {15: 70, 30: 80, 45: 90}
_MINIMUM_QUESTION_COUNTS = {15: 3, 30: 7, 45: 10}
_MAX_QUESTIONS_PER_CAPABILITY = 2


@dataclass(frozen=True)
class InterviewStart:
    selected_job_id: int
    resume_version_id: int
    duration_minutes: int
    repositories: list[str]


class InterviewProcessor(Protocol):
    def score(self, capability: str, answer: str) -> int: ...


type QuestionGenerator = Callable[[dict[str, object]], str]


class RuleBasedInterviewProcessor:
    """Replaceable structured-assessment seam for the model-backed processor."""

    def score(self, capability: str, answer: str) -> int:
        return _score(capability, answer)


class InterviewService:
    def __init__(
        self,
        auth: AuthService,
        now: Callable[[], datetime],
        processor: InterviewProcessor | None = None,
        question_generator: QuestionGenerator | None = None,
    ) -> None:
        self.auth = auth
        self.now = now
        self.processor = processor or RuleBasedInterviewProcessor()
        self.question_generator = question_generator

    def start(self, token: str | None, draft: InterviewStart) -> dict[str, object]:
        if draft.duration_minutes not in _TARGETS:
            raise MatchError(422, "面試時長僅可選擇 15、30 或 45 分鐘。")
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            job = db.scalar(
                select(SelectedJob).where(
                    SelectedJob.id == draft.selected_job_id, SelectedJob.user_id == user.id
                )
            )
            resume = db.scalar(
                select(DocumentVersion).where(
                    DocumentVersion.id == draft.resume_version_id,
                    DocumentVersion.user_id == user.id,
                    DocumentVersion.kind == "resume",
                )
            )
            if job is None or resume is None:
                raise MatchError(404, "找不到選定職缺或履歷版本。")
            if "python" not in f"{job.title} {job.summary}".lower():
                raise MatchError(409, "只有 Python 正式職類套件可開始完整模擬面試。")
            analysis = db.scalar(
                select(JobAnalysis)
                .where(
                    JobAnalysis.user_id == user.id,
                    JobAnalysis.selected_job_id == job.id,
                    JobAnalysis.resume_version_id == resume.id,
                )
                .order_by(JobAnalysis.analyzed_at.desc())
            )
            if analysis is None:
                raise MatchError(409, "請先完成目前職缺與履歷的分析，再開始模擬面試。")
            repositories = self._analysis_repositories(db, analysis.id)
            if draft.repositories and set(draft.repositories) != {
                str(item["repository"]) for item in repositories
            }:
                raise MatchError(422, "面試 GitHub 來源必須與已完成分析的來源一致。")
            blueprint = _capabilities(f"{job.title} {job.summary}")
            capabilities = _planned_capabilities(blueprint, draft.duration_minutes)
            historical_questions = self._historical_questions(db, user.id, job.id, resume.id)
            practice_round = len(
                db.scalars(
                    select(InterviewSession.id).where(
                        InterviewSession.user_id == user.id,
                        InterviewSession.selected_job_id == job.id,
                        InterviewSession.resume_version_id == resume.id,
                    )
                ).all()
            )
            initial_question = self._next_question(
                historical_questions,
                capabilities[0],
                False,
                job.title,
                job.summary,
                blueprint,
                repositories,
                practice_round,
                0,
            )
            now = self.now()
            interview = InterviewSession(
                user_id=user.id,
                selected_job_id=job.id,
                resume_version_id=resume.id,
                status="active",
                duration_minutes=draft.duration_minutes,
                remaining_seconds=draft.duration_minutes * 60,
                source_snapshot={
                    "job_title": job.title,
                    "job_summary": job.summary,
                    "resume_version_id": resume.id,
                    "repositories": repositories,
                    "full_capabilities": blueprint,
                    "coding_task": _coding_task(job.title, blueprint),
                    "critical_thresholds": [
                        {"capability": capability, "minimum_score": 2} for capability in blueprint
                    ],
                    "active_since": now.isoformat(),
                    "resume_match_score": analysis.score,
                    "role_package_version": "python-software-engineer-core-v1",
                    "rule_version": "goal-7-v1",
                    "practice_round": practice_round,
                },
                capabilities=capabilities,
                current_question=initial_question,
                created_at=now,
                expires_at=now + timedelta(hours=24),
                updated_at=now,
            )
            db.add(interview)
            db.flush()
            return self._serialise(interview, [])

    def get(self, token: str | None, interview_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            interview = self._owned(db, user.id, interview_id)
            self._consume_remaining_time(interview)
            return self._serialise(interview, self._cards(db, interview.id))

    def answer(self, token: str | None, interview_id: int, answer: str) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            interview = self._owned(db, user.id, interview_id)
            if self._consume_remaining_time(interview):
                return self._serialise(interview, self._cards(db, interview.id))
            self._active(interview)
            if interview.current_question is None or interview.current_capability_index >= len(
                interview.capabilities
            ):
                raise MatchError(409, "本次面試已沒有可回答的問題，請結束並查看結果。")
            cards = self._cards(db, interview.id)
            capability = interview.capabilities[interview.current_capability_index]
            try:
                score = (
                    0
                    if _is_question_copy(interview.current_question, answer)
                    else self.processor.score(capability, answer)
                )
            except RuntimeError as error:
                snapshot = dict(interview.source_snapshot)
                snapshot["pending_answer"] = answer
                snapshot["processing_failure"] = str(error) or "面試處理暫時失敗。"
                interview.source_snapshot = snapshot
                interview.status = "processing_failed"
                interview.updated_at = self.now()
                return self._serialise(interview, cards)
            evidence_card = InterviewEvidenceCard(
                session_id=interview.id,
                sequence=len(cards) + 1,
                capability=capability,
                question=interview.current_question or "",
                answer_excerpt=answer[:500],
                score=score,
                rationale=_rationale(score),
                confidence="medium",
                created_at=self.now(),
            )
            asked_questions = self._historical_questions(
                db, user.id, interview.selected_job_id, interview.resume_version_id
            ) | {interview.current_question or ""}
            has_prior_evidence = any(card.capability == capability for card in cards)
            try:
                if score <= 1 and not has_prior_evidence:
                    interview.current_question = self._next_question(
                        asked_questions,
                        capability,
                        True,
                        str(interview.source_snapshot.get("job_title", "this role")),
                        str(interview.source_snapshot.get("job_summary", "")),
                        _snapshot_capabilities(interview),
                        _snapshot_repositories(interview),
                        _practice_round(interview),
                        interview.current_capability_index,
                    )
                else:
                    interview.current_capability_index += 1
                    if (
                        interview.duration_minutes == 15
                        and interview.current_capability_index == 1
                        and not isinstance(interview.source_snapshot.get("coding_result"), dict)
                    ):
                        snapshot = dict(interview.source_snapshot)
                        snapshot["coding_stage"] = "active"
                        snapshot["active_since"] = self.now().isoformat()
                        interview.source_snapshot = snapshot
                        interview.current_question = None
                    elif interview.current_capability_index < len(interview.capabilities):
                        interview.current_question = self._next_question(
                            asked_questions,
                            interview.capabilities[interview.current_capability_index],
                            False,
                            str(interview.source_snapshot.get("job_title", "this role")),
                            str(interview.source_snapshot.get("job_summary", "")),
                            _snapshot_capabilities(interview),
                            _snapshot_repositories(interview),
                            _practice_round(interview),
                            interview.current_capability_index,
                        )
                    else:
                        interview.current_question = None
                        interview.status = "completed"
            except RuntimeError as error:
                snapshot = dict(interview.source_snapshot)
                snapshot["pending_answer"] = answer
                snapshot["processing_failure"] = str(error) or "下一題準備暫時失敗。"
                interview.source_snapshot = snapshot
                interview.status = "processing_failed"
                interview.updated_at = self.now()
                return self._serialise(interview, cards)
            if interview.status == "active":
                snapshot = dict(interview.source_snapshot)
                snapshot["active_since"] = self.now().isoformat()
                interview.source_snapshot = snapshot
            db.add(evidence_card)
            interview.updated_at = self.now()
            db.flush()
            return self._serialise(interview, self._cards(db, interview.id))

    def pause(self, token: str | None, interview_id: int) -> dict[str, object]:
        return self._transition(token, interview_id, "paused")

    def retry(self, token: str | None, interview_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            interview = self._owned(db, user.id, interview_id)
            pending = interview.source_snapshot.get("pending_answer")
            if interview.status != "processing_failed" or not isinstance(pending, str):
                raise MatchError(409, "目前沒有可重試的面試處理。")
            snapshot = dict(interview.source_snapshot)
            snapshot.pop("pending_answer", None)
            snapshot.pop("processing_failure", None)
            snapshot["active_since"] = self.now().isoformat()
            interview.source_snapshot = snapshot
            interview.status = "active"
        return self.answer(token, interview_id, pending)

    def resume(self, token: str | None, interview_id: int) -> dict[str, object]:
        return self._transition(token, interview_id, "active")

    def finish(self, token: str | None, interview_id: int) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            interview = self._owned(db, user.id, interview_id)
            if self._consume_remaining_time(interview):
                return self._serialise(interview, self._cards(db, interview.id))
            if interview.source_snapshot.get("coding_stage") == "active":
                raise MatchError(
                    409, "Complete the coding task before viewing the interview result."
                )
            cards = self._cards(db, interview.id)
            interview.status = "completed"
            interview.current_question = None
            interview.updated_at = self.now()
            return self._serialise(interview, cards)

    def complete_coding_task(
        self, token: str | None, interview_id: int, task_id: str, result: dict[str, object]
    ) -> dict[str, object]:
        """Store the selected task's safe test summary and end its dedicated stage."""
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            interview = self._owned(db, user.id, interview_id)
            if self._consume_remaining_time(interview):
                return self._serialise(interview, self._cards(db, interview.id))
            task = interview.source_snapshot.get("coding_task")
            if (
                interview.status != "active"
                or interview.source_snapshot.get("coding_stage") != "active"
                or not isinstance(task, dict)
                or task.get("id") != task_id
            ):
                raise MatchError(409, "The coding task is not available for completion.")
            summary = result.get("test_summary")
            safe_summary = (
                {"passed": summary.get("passed"), "total": summary.get("total")}
                if isinstance(summary, dict)
                and isinstance(summary.get("passed"), int)
                and isinstance(summary.get("total"), int)
                else None
            )
            next_question = self._next_question(
                self._historical_questions(
                    db, user.id, interview.selected_job_id, interview.resume_version_id
                ),
                interview.capabilities[interview.current_capability_index],
                False,
                str(interview.source_snapshot.get("job_title", "this role")),
                str(interview.source_snapshot.get("job_summary", "")),
                _snapshot_capabilities(interview),
                _snapshot_repositories(interview),
                _practice_round(interview),
                interview.current_capability_index,
            )
            snapshot = dict(interview.source_snapshot)
            snapshot["coding_stage"] = "completed"
            snapshot["coding_result"] = {
                "status": result.get("status")
                if isinstance(result.get("status"), str)
                else "unknown",
                "test_summary": safe_summary,
                "completed_at": self.now().isoformat(),
            }
            snapshot["active_since"] = self.now().isoformat()
            interview.source_snapshot = snapshot
            interview.status = "active"
            interview.current_question = next_question
            interview.updated_at = self.now()
            return self._serialise(interview, self._cards(db, interview.id))

    def _transition(self, token: str | None, interview_id: int, target: str) -> dict[str, object]:
        user = self._user(token)
        with self.auth.sessions.begin() as db:
            interview = self._owned(db, user.id, interview_id)
            if self._consume_remaining_time(interview):
                return self._serialise(interview, self._cards(db, interview.id))
            if target == "active" and interview.status != "paused":
                raise MatchError(409, "只有暫停中的面試可以恢復。")
            if target == "paused" and interview.status != "active":
                raise MatchError(409, "只有進行中的面試可以暫停。")
            interview.status = target
            snapshot = dict(interview.source_snapshot)
            snapshot["active_since"] = self.now().isoformat() if target == "active" else None
            interview.source_snapshot = snapshot
            interview.updated_at = self.now()
            return self._serialise(interview, self._cards(db, interview.id))

    def _user(self, token: str | None) -> User:
        try:
            return self.auth.authenticate(token)
        except AuthError as error:
            raise MatchError(error.status_code, error.detail) from error

    def _owned(self, db: Session, user_id: int, interview_id: int) -> InterviewSession:
        interview = db.scalar(
            select(InterviewSession).where(
                InterviewSession.id == interview_id, InterviewSession.user_id == user_id
            )
        )
        if interview is None:
            raise MatchError(404, "找不到面試。")
        return interview

    def _active(self, interview: InterviewSession) -> None:
        if interview.status != "active":
            raise MatchError(409, "面試目前未在進行中。")

    def _consume_remaining_time(self, interview: InterviewSession) -> bool:
        now = self.now()
        if now > interview.expires_at:
            interview.status = "expired"
            interview.current_question = None
            return True
        if interview.status != "active":
            return interview.status == "expired"
        active_since = interview.source_snapshot.get("active_since")
        if isinstance(active_since, str):
            elapsed = max(0, int((now - datetime.fromisoformat(active_since)).total_seconds()))
            interview.remaining_seconds = max(0, interview.remaining_seconds - elapsed)
        snapshot = dict(interview.source_snapshot)
        snapshot["active_since"] = now.isoformat()
        interview.source_snapshot = snapshot
        if interview.remaining_seconds == 0:
            interview.status = "expired"
            interview.current_question = None
            return True
        return False

    def _analysis_repositories(self, db: Session, analysis_id: int) -> list[dict[str, object]]:
        return [
            {
                "repository": item.repository,
                "branch": item.branch,
                "commit": item.commit_sha,
            }
            for item in db.scalars(
                select(JobAnalysisRepositoryEvidence).where(
                    JobAnalysisRepositoryEvidence.analysis_id == analysis_id
                )
            ).all()
        ]

    def _cards(self, db: Session, interview_id: int) -> list[InterviewEvidenceCard]:
        return list(
            db.scalars(
                select(InterviewEvidenceCard)
                .where(InterviewEvidenceCard.session_id == interview_id)
                .order_by(InterviewEvidenceCard.sequence)
            ).all()
        )

    def _historical_questions(
        self, db: Session, user_id: int, job_id: int, resume_version_id: int
    ) -> set[str]:
        sessions = select(InterviewSession.id, InterviewSession.current_question).where(
            InterviewSession.user_id == user_id,
            InterviewSession.selected_job_id == job_id,
            InterviewSession.resume_version_id == resume_version_id,
        )
        session_rows = list(db.execute(sessions))
        questions = {
            question for _, question in session_rows if isinstance(question, str) and question
        }
        session_ids = [session_id for session_id, _ in session_rows]
        if session_ids:
            questions.update(
                db.scalars(
                    select(InterviewEvidenceCard.question).where(
                        InterviewEvidenceCard.session_id.in_(session_ids)
                    )
                ).all()
            )
        return questions

    def _next_question(
        self,
        historical_questions: set[str],
        capability: str,
        follow_up: bool,
        job_title: str,
        job_summary: str,
        requirements: list[str],
        repositories: list[dict[str, object]],
        practice_round: int,
        question_number: int,
    ) -> str:
        fallback = _next_question(
            historical_questions,
            capability,
            follow_up,
            job_title,
            job_summary,
            requirements,
            repositories,
            practice_round,
            question_number,
        )
        if self.question_generator is None:
            return fallback
        generated = self.question_generator(
            {
                "job": {"title": job_title, "content": job_summary},
                "capability": capability,
                "follow_up": follow_up,
                "repositories": repositories,
                "previous_questions": sorted(historical_questions),
                "fallback_question": fallback,
            }
        )
        if generated in historical_questions:
            raise RuntimeError("OpenAI generated a duplicate interview question")
        return generated

    def _serialise(
        self, interview: InterviewSession, cards: list[InterviewEvidenceCard]
    ) -> dict[str, object]:
        latest = {card.capability: card for card in cards}
        evaluated = set(latest)
        readiness = _weighted_readiness(latest)
        full_capabilities = interview.source_snapshot.get(
            "full_capabilities", interview.capabilities
        )
        all_capabilities = (
            full_capabilities if isinstance(full_capabilities, list) else interview.capabilities
        )
        coverage = round(len(evaluated) / len(all_capabilities) * 100) if all_capabilities else 0
        thresholds = interview.source_snapshot.get("critical_thresholds", [])
        evaluated_thresholds = (
            [
                item
                for item in thresholds
                if isinstance(item, dict)
                and isinstance(item.get("capability"), str)
                and item["capability"] in latest
            ]
            if isinstance(thresholds, list)
            else []
        )
        critical_threshold_met = bool(evaluated_thresholds) and all(
            isinstance(item.get("minimum_score"), int)
            and item["capability"] in latest
            and latest[item["capability"]].score >= item["minimum_score"]
            for item in evaluated_thresholds
        )
        resume_match = interview.source_snapshot.get("resume_match_score", 0)
        resume_score = resume_match if isinstance(resume_match, int | float) else 0
        composite = round(resume_score * 0.3 + readiness * 0.7)
        return {
            "id": interview.id,
            "status": interview.status,
            "duration_minutes": interview.duration_minutes,
            "remaining_seconds": interview.remaining_seconds,
            "coverage_target": _TARGETS[interview.duration_minutes],
            "coverage": coverage,
            "interview_readiness": readiness,
            "composite_score": composite,
            "current_question": interview.current_question,
            "failure_message": interview.source_snapshot.get("processing_failure"),
            "source_snapshot": interview.source_snapshot,
            "unevaluated_capabilities": [
                item for item in all_capabilities if item not in evaluated
            ],
            "critical_threshold_met": critical_threshold_met,
            "grade": _grade(readiness, critical_threshold_met),
            "evidence_cards": [
                {
                    "capability": card.capability,
                    "question": card.question,
                    "answer_excerpt": card.answer_excerpt,
                    "score": card.score,
                    "rationale": card.rationale,
                    "confidence": card.confidence,
                }
                for card in cards
            ],
        }


def _capabilities(text: str) -> list[str]:
    capabilities = ["Python", "Testing", "Observability", "Error handling", "Deployment"]
    for word, label in (
        ("fastapi", "FastAPI"),
        ("docker", "Docker"),
        ("sql", "SQL"),
        ("test", "Testing"),
    ):
        if word in text.lower():
            capabilities.append(label)
    return list(dict.fromkeys(capabilities))


def _planned_capabilities(capabilities: list[str], duration_minutes: int) -> list[str]:
    if len(capabilities) == 1 and capabilities[0] == "Python":
        capabilities = ["Python", "Error handling", "Testing", "Observability", "Deployment"]
    coverage_count = -(-len(capabilities) * _TARGETS[duration_minutes] // 100)
    target_count = max(_MINIMUM_QUESTION_COUNTS[duration_minutes], coverage_count)
    available_slots = [
        capability
        for repetition in range(_MAX_QUESTIONS_PER_CAPABILITY)
        for capability in capabilities
    ]
    return available_slots[:target_count]


def _snapshot_capabilities(interview: InterviewSession) -> list[str]:
    values = interview.source_snapshot.get("full_capabilities", interview.capabilities)
    if not isinstance(values, list):
        return interview.capabilities
    return [item for item in values if isinstance(item, str)]


def _snapshot_repositories(interview: InterviewSession) -> list[dict[str, object]]:
    values = interview.source_snapshot.get("repositories", [])
    return [item for item in values if isinstance(item, dict)] if isinstance(values, list) else []


def _practice_round(interview: InterviewSession) -> int:
    value = interview.source_snapshot.get("practice_round", 0)
    return value if isinstance(value, int) and value >= 0 else 0


def _question(
    capability: str,
    follow_up: bool,
    job_title: str,
    job_summary: str,
    requirements: list[str],
    repositories: list[dict[str, object]],
    practice_round: int = 0,
    question_number: int = 0,
) -> str:
    work_context = _job_context(job_summary)
    repository_prompt = _repository_prompt(repositories)
    if practice_round or question_number:
        scenario = _scenario((practice_round * 10) + question_number)
        focus = _question_focus((practice_round * 10) + question_number)
        return (
            f"你正在接受「{job_title}」技術主管的第 {practice_round + 1} 輪模擬面試，"
            f"第 {question_number + 1} 題。"
            f"團隊目前要處理：{work_context}；眼前情境是「{scenario}」。"
            f"請以 {capability} 提出具體決策，並特別說明 {focus}。"
            f"{repository_prompt}"
        )
    if follow_up:
        return (
            f"身為「{job_title}」的技術主管，我會追問：針對「{work_context}」這個任務，"
            f"你剛才的 {capability} 方案若在上線後失敗，會先看哪些訊號、如何縮小問題，"
            "以及如何驗證修復沒有造成新的風險？"
        )
    return (
        f"你正在接受「{job_title}」技術主管的面試。團隊目前要處理：{work_context}。"
        f"假設你下週接手這項工作，請提出以 {capability} 為核心的具體執行方案："
        "先做什麼、怎麼降低風險、以及用什麼證據判斷可以上線。"
        f"{repository_prompt}"
    )


def _next_question(
    historical_questions: set[str],
    capability: str,
    follow_up: bool,
    job_title: str,
    job_summary: str,
    requirements: list[str],
    repositories: list[dict[str, object]],
    practice_round: int,
    question_number: int,
) -> str:
    variation = (practice_round * max(_MINIMUM_QUESTION_COUNTS.values())) + question_number
    for offset in range(100):
        question = _question(
            capability,
            follow_up,
            job_title,
            job_summary,
            requirements,
            repositories,
            practice_round,
            variation + offset,
        )
        if question not in historical_questions:
            return question
    raise RuntimeError("could not generate a unique interview question")


def _scenario(question_variant: int) -> str:
    scenarios = (
        "尖峰流量下的重要 API 延遲持續升高",
        "上游系統回傳不完整資料，可能影響既有客戶",
        "正式環境要進行不可逆的資料結構調整",
        "新功能需要在不影響舊版使用者的前提下逐步釋出",
        "監控顯示錯誤率上升，但問題尚未能穩定重現",
        "團隊必須在交期與自動化品質防線之間做取捨",
    )
    return scenarios[question_variant % len(scenarios)]


def _question_focus(question_variant: int) -> str:
    focuses = (
        "為什麼採用這個方案，以及有哪些替代方案被排除",
        "如何驗證結果正確，包含測試資料與可觀測指標",
        "失敗時如何定位問題、降低影響並安排回滾",
        "服務規模成長十倍後，瓶頸與調整策略是什麼",
        "並發請求或重複事件進來時，如何維持一致性",
        "權限、機密資訊與輸入資料要如何保護",
        "效能、可靠性、開發速度與成本之間的取捨",
        "如何安全地部署到正式環境並監看釋出結果",
        "你會如何把 GitHub 中的既有實作延伸成可維運的團隊標準",
    )
    return focuses[question_variant % len(focuses)]


def _job_context(summary: str) -> str:
    text = summary.lower()
    responsibilities: list[str] = []
    if "api" in text or "fastapi" in text:
        responsibilities.append("設計並維運 API 服務")
    if "production" in text or "deploy" in text or "部署" in summary:
        responsibilities.append("將服務安全交付到正式環境")
    if "sql" in text or "database" in text or "資料庫" in summary:
        responsibilities.append("確保資料讀寫與交易正確")
    if "docker" in text or "container" in text or "容器" in summary:
        responsibilities.append("建立可重現的容器化部署")
    if "test" in text or "測試" in summary:
        responsibilities.append("以自動化測試守住品質")
    if responsibilities:
        return "、".join(responsibilities[:3])
    return "根據職缺需求交付可維運的 Python 服務"


def _repository_prompt(repositories: list[dict[str, object]]) -> str:
    if not repositories:
        return ""
    repository = repositories[0].get("repository")
    if not isinstance(repository, str) or not repository:
        return ""
    return (
        f" 你也提供了 GitHub 專案「{repository}」；請指出其中一項你實際做過、"
        "可被檢視的實作，並說明它如何支持上述方案。"
    )


def _score(capability: str, answer: str) -> int:
    text = answer.lower().strip()
    if not text:
        return 0
    if len(text) < 12:
        return 1
    keywords = {
        "Python": ("python", "async", "type", "exception"),
        "FastAPI": ("fastapi", "api", "endpoint", "pydantic"),
        "Docker": ("docker", "container", "image", "compose"),
        "SQL": ("sql", "query", "transaction", "index", "database"),
        "Testing": ("test", "pytest", "coverage", "mock", "測試"),
    }
    mentions_capability = any(
        word in text for word in keywords.get(capability, (capability.lower(),))
    )
    explains_implementation = any(
        word in text for word in ("build", "implement", "deploy", "設計", "實作", "部署")
    )
    verifies_result = any(
        word in text
        for word in ("test", "monitor", "metric", "rollback", "測試", "監控", "驗證", "回滾")
    )
    return min(
        4,
        1 + int(mentions_capability) + int(explains_implementation) + int(verifies_result),
    )


def _is_question_copy(question: str | None, answer: str) -> bool:
    """Reject a pasted prompt before applying keyword-based scoring."""
    if not question:
        return False
    question_text = "".join(character for character in question.casefold() if character.isalnum())
    answer_text = "".join(character for character in answer.casefold() if character.isalnum())
    return len(question_text) >= 24 and question_text in answer_text and (
        len(question_text) / max(len(answer_text), 1) >= 0.75
    )


def _basic_question(capability: str, snapshot: dict[str, object], practice_round: int = 0) -> str:
    job_title = str(snapshot.get("job_title", "this role"))
    if practice_round:
        return (
            f"第 {practice_round + 1} 輪要補強「{job_title}」的 {capability} 門檻（至少 2/4）。"
            f"請以「{_scenario(practice_round)}」為背景，提出一個具體實作與驗證案例。"
        )
    return (
        f"你剛才的回答不足以驗證「{job_title}」的 {capability} 門檻（至少 2/4）。"
        "請舉一個具體實作案例，說明做法與驗證方式。"
    )


def _rationale(score: int) -> str:
    return "回答包含充分且具體的實務說明。" if score >= 3 else "回答仍需補充具體做法與取捨。"


def _weighted_readiness(cards: dict[str, InterviewEvidenceCard]) -> int:
    weights = {"Python": 40, "FastAPI": 25, "Docker": 15, "SQL": 10, "Testing": 10}
    total_weight = sum(weights.get(capability, 10) for capability in cards)
    if total_weight == 0:
        return 0
    score = sum(card.score / 4 * weights.get(capability, 10) for capability, card in cards.items())
    return round(score / total_weight * 100)


def _coding_task(job_title: str, capabilities: list[str]) -> dict[str, str]:
    focus = next(
        (item for item in ("FastAPI", "Docker", "SQL", "Testing") if item in capabilities),
        "Python",
    )
    return {
        "id": "prepare-records-v1",
        "title": f"{job_title} 實作題",
        "focus": focus,
        "prompt": (
            f"你正在支援 {job_title} 的團隊。請以 {focus} 的實務情境完成下列函式："
            "接收一批紀錄，驗證必要欄位、排除無效資料，並回傳可供後續服務使用的結果。"
            "請說明你如何處理錯誤與邊界資料。"
        ),
        "starter_code": (
            "def prepare_records(records):\n"
            '    """Keep dict records with a non-empty string id and numeric value."""\n'
            "    # Return only valid records and preserve their order.\n"
            "    return []\n"
        ),
    }


def _grade(readiness: int, critical_threshold_met: bool) -> str:
    if not critical_threshold_met:
        return "關鍵門檻未達"
    return "準備充分" if readiness >= 75 else "持續準備"
