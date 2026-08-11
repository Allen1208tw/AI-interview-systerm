from collections.abc import Callable
from contextlib import suppress

from fastapi import APIRouter, Cookie, HTTPException, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field

from app.auth.service import AuthService
from app.matches.service import MatchError

from .service import InterviewProcessor, InterviewService, InterviewStart, QuestionGenerator


class StartRequest(BaseModel):
    selected_job_id: int = Field(gt=0)
    resume_version_id: int = Field(gt=0)
    duration_minutes: int
    repositories: list[str] = Field(default_factory=list, max_length=50)


class AnswerRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=20_000)


class CodingResultRequest(BaseModel):
    task_id: str = Field(min_length=1, max_length=128)
    status: str = Field(min_length=1, max_length=64)
    test_summary: dict[str, int] | None = None


def create_interviews_router(
    provider: Callable[[], AuthService],
    processor: InterviewProcessor | None = None,
    question_generator: QuestionGenerator | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/interviews", tags=["interviews"])

    def service() -> InterviewService:
        return InterviewService(provider(), provider().now, processor, question_generator)

    def translate(error: MatchError) -> HTTPException:
        return HTTPException(error.status_code, detail=error.detail)

    @router.post("", status_code=status.HTTP_201_CREATED)
    def start(
        payload: StartRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().start(session, InterviewStart(**payload.model_dump()))
        except MatchError as error:
            raise translate(error) from error

    @router.get("/{interview_id}")
    def get(interview_id: int, session: str | None = Cookie(default=None)) -> dict[str, object]:
        try:
            return service().get(session, interview_id)
        except MatchError as error:
            raise translate(error) from error

    @router.post("/{interview_id}/answers")
    def answer(
        interview_id: int, payload: AnswerRequest, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            return service().answer(session, interview_id, payload.answer)
        except MatchError as error:
            raise translate(error) from error

    @router.post("/{interview_id}/coding-result")
    def complete_coding_result(
        interview_id: int,
        payload: CodingResultRequest,
        session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        try:
            return service().complete_coding_task(
                session, interview_id, payload.task_id, payload.model_dump()
            )
        except MatchError as error:
            raise translate(error) from error

    @router.post("/{interview_id}/{action}")
    def transition(
        interview_id: int, action: str, session: str | None = Cookie(default=None)
    ) -> dict[str, object]:
        try:
            if action == "pause":
                return service().pause(session, interview_id)
            if action == "resume":
                return service().resume(session, interview_id)
            if action == "retry":
                return service().retry(session, interview_id)
            if action == "finish":
                return service().finish(session, interview_id)
            raise MatchError(404, "找不到面試操作。")
        except MatchError as error:
            raise translate(error) from error

    @router.websocket("/{interview_id}/ws")
    async def conversation(websocket: WebSocket, interview_id: int) -> None:
        token = websocket.cookies.get("session")
        try:
            current = service().get(token, interview_id)
        except MatchError:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        await websocket.send_json(current)
        try:
            while True:
                message = await websocket.receive_json()
                action = message.get("action")
                if action == "answer" and isinstance(message.get("answer"), str):
                    current = service().answer(token, interview_id, message["answer"])
                elif action == "pause":
                    current = service().pause(token, interview_id)
                elif action == "finish":
                    current = service().finish(token, interview_id)
                else:
                    await websocket.send_json({"error": "不支援的面試操作。"})
                    continue
                await websocket.send_json(current)
        except WebSocketDisconnect:
            with suppress(MatchError):
                service().pause(token, interview_id)

    return router
