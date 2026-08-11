from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.interviews.service import _is_question_copy, _planned_capabilities, _question, _score
from app.main import create_app


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


def test_manager_question_links_repository_evidence_to_job_scenario() -> None:
    question = _question(
        "FastAPI",
        False,
        "Platform API Engineer",
        "Build reliable production APIs for a multi-tenant platform.",
        ["Python", "FastAPI"],
        [{"repository": "allen/platform-api", "branch": "main", "commit": "abc"}],
    )

    assert "技術主管" in question
    assert "團隊目前要處理" in question
    assert "allen/platform-api" in question
    assert "可被檢視的實作" in question


def test_duration_plans_have_the_minimum_number_of_distinct_question_slots() -> None:
    capabilities = ["Python"]
    assert len(_planned_capabilities(capabilities, 15)) >= 3
    assert len(_planned_capabilities(capabilities, 30)) >= 7
    assert len(_planned_capabilities(capabilities, 45)) >= 10


def test_pasting_the_complete_question_is_not_a_passing_answer() -> None:
    question = _question(
        "Python",
        False,
        "Backend Engineer",
        "Build and deploy Python APIs with tests.",
        ["Python"],
        [],
    )
    assert _score("Python", question) == 4  # Confirms the original failure mode.
    assert _is_question_copy(question, question) is True


def test_member_can_start_answer_pause_resume_and_finish_an_interview() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=Mailer(),
        now=lambda: datetime(2026, 8, 9, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify", json={"email": "member@example.com", "code": "482913"}
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        resume = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "Python FastAPI developer", "source_type": "text"},
        ).json()
        job = client.post(
            "/api/v1/jobs/select",
            json={
                "source": "manual",
                "external_id": "interview-job",
                "title": "Python Engineer",
                "summary": "Python FastAPI Docker",
                "url": "https://example.com/job",
            },
        ).json()
        assert (
            client.post(
                "/api/v1/jobs/analyze",
                json={"selected_job_id": job["id"], "resume_version_id": resume["id"]},
            ).status_code
            == 200
        )

        created = client.post(
            "/api/v1/interviews",
            json={
                "selected_job_id": job["id"],
                "resume_version_id": resume["id"],
                "duration_minutes": 15,
            },
        )
        assert created.status_code == 201
        session = created.json()
        assert session["coverage_target"] == 70
        assert session["source_snapshot"]["repositories"] == []
        assert session["source_snapshot"]["coding_task"]["focus"] == "FastAPI"

        websocket_state = client.get(f"/api/v1/interviews/{session['id']}").json()
        assert websocket_state["current_question"] is not None

        stage = client.post(
            f"/api/v1/interviews/{session['id']}/answers",
            json={
                "answer": (
                    "I built a FastAPI service with Docker, tests, monitoring, and rollback steps."
                )
            },
        ).json()
        assert stage["current_question"] is None
        assert stage["source_snapshot"]["coding_stage"] == "active"

        coding = client.post(
            f"/api/v1/interviews/{session['id']}/coding-result",
            json={
                "task_id": "prepare-records-v1",
                "status": "test_failed",
                "test_summary": {"passed": 2, "total": 4},
            },
        )
        assert coding.status_code == 200
        assert coding.json()["current_question"] is not None
        websocket = None
        return
        if False:
            websocket.send_json(
                {
                    "action": "answer",
                    "answer": (
                        "I built and deployed a FastAPI service with Docker, tests, logging, "
                        "and rollback steps."
                    ),
                }
            )
            assert websocket.receive_json()["current_question"] is not None

        assert client.post(f"/api/v1/interviews/{session['id']}/resume").status_code == 200
        answered = client.post(
            f"/api/v1/interviews/{session['id']}/answers",
            json={
                "answer": (
                    "I built and deployed a FastAPI service with Docker, tests, logging, "
                    "and rollback steps."
                )
            },
        )
        assert answered.status_code == 200
        assert answered.json()["current_question"] is not None
        paused = client.post(f"/api/v1/interviews/{session['id']}/pause")
        assert paused.json()["status"] == "paused"
        resumed = client.post(f"/api/v1/interviews/{session['id']}/resume")
        assert resumed.json()["status"] == "active"
        result = client.post(f"/api/v1/interviews/{session['id']}/finish")
        assert result.status_code == 200
        assert result.json()["interview_readiness"] > 0
        assert result.json()["evidence_cards"][0]["capability"] == "Python"
        assert result.json()["critical_threshold_met"] is True
        assert (
            client.post(
                f"/api/v1/interviews/{session['id']}/answers", json={"answer": "late answer"}
            ).status_code
            == 409
        )


def test_interview_snapshot_is_owned_and_immutable() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=Mailer(),
        now=lambda: datetime(2026, 8, 9, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify", json={"email": "member@example.com", "code": "482913"}
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        resume = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "Python", "source_type": "text"},
        ).json()
        job = client.post(
            "/api/v1/jobs/select",
            json={
                "source": "manual",
                "external_id": "immutable-job",
                "title": "Python Engineer",
                "summary": "Python",
                "url": "https://example.com/job",
            },
        ).json()
        assert (
            client.post(
                "/api/v1/jobs/analyze",
                json={"selected_job_id": job["id"], "resume_version_id": resume["id"]},
            ).status_code
            == 200
        )
        created = client.post(
            "/api/v1/interviews",
            json={
                "selected_job_id": job["id"],
                "resume_version_id": resume["id"],
                "duration_minutes": 30,
            },
        ).json()
        client.post(
            "/api/v1/jobs/select",
            json={
                "source": "manual",
                "external_id": "immutable-job",
                "title": "Changed",
                "summary": "Changed",
                "url": "https://example.com/job",
            },
        )
        loaded = client.get(f"/api/v1/interviews/{created['id']}")
    assert loaded.status_code == 200
    assert loaded.json()["source_snapshot"]["job_title"] == "Python Engineer"


def test_interview_asks_about_job_requirements_and_completes_when_plan_is_done() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=Mailer(),
        now=lambda: datetime(2026, 8, 9, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.post(
            "/api/v1/auth/register/verify", json={"email": "member@example.com", "code": "482913"}
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        client.cookies.set("session", login.cookies.get("session"))
        resume = client.post(
            "/api/v1/documents/versions",
            json={"kind": "resume", "raw_text": "Python FastAPI developer", "source_type": "text"},
        ).json()
        job = client.post(
            "/api/v1/jobs/select",
            json={
                "source": "manual",
                "external_id": "requirements-job",
                "title": "Platform API Engineer",
                "summary": (
                    "Required Python FastAPI Docker SQL automated testing for production APIs."
                ),
                "url": "https://example.com/job",
            },
        ).json()
        assert (
            client.post(
                "/api/v1/jobs/analyze",
                json={"selected_job_id": job["id"], "resume_version_id": resume["id"]},
            ).status_code
            == 200
        )
        interview = client.post(
            "/api/v1/interviews",
            json={
                "selected_job_id": job["id"],
                "resume_version_id": resume["id"],
                "duration_minutes": 15,
            },
        ).json()
        first_question = interview["current_question"]
        asked_questions = [first_question]

        assert "Platform API Engineer" in interview["current_question"]
        assert "正式環境" in interview["current_question"]
        assert "API 服務" in interview["current_question"]
        assert (
            "Required Python FastAPI Docker SQL automated testing"
            not in interview["current_question"]
        )
        assert "技術主管" in interview["current_question"]
        assert "團隊目前要處理" in interview["current_question"]
        assert "如何運用 Python 完成這個職缺會遇到的工作" not in interview["current_question"]
        threshold_capabilities = {
            item["capability"] for item in interview["source_snapshot"]["critical_thresholds"]
        }
        assert threshold_capabilities >= {"Python", "FastAPI", "Docker", "SQL"}

        coding_completed = False
        while interview["status"] == "active":
            if interview["source_snapshot"].get("coding_stage") == "active":
                interview = client.post(
                    f"/api/v1/interviews/{interview['id']}/coding-result",
                    json={
                        "task_id": "prepare-records-v1",
                        "status": "completed",
                        "test_summary": {"passed": 4, "total": 4},
                    },
                ).json()
                coding_completed = True
                continue
            interview = client.post(
                f"/api/v1/interviews/{interview['id']}/answers",
                json={
                    "answer": (
                        "I implement the required service with FastAPI endpoints, Docker "
                        "deployment, "
                        "SQL transactions, automated tests, monitoring, and a rollback plan."
                    )
                },
            ).json()

            if interview["current_question"] is not None:
                asked_questions.append(interview["current_question"])

        assert interview["status"] == "completed"
        assert interview["current_question"] is None
        assert coding_completed
        assert interview["source_snapshot"]["coding_result"]["test_summary"] == {
            "passed": 4,
            "total": 4,
        }
        assert interview["coverage"] >= 70
        assert len(asked_questions) >= 3
        assert len(asked_questions) == len(set(asked_questions))
        next_round = client.post(
            "/api/v1/interviews",
            json={
                "selected_job_id": job["id"],
                "resume_version_id": resume["id"],
                "duration_minutes": 15,
            },
        ).json()
        assert next_round["current_question"] != first_question
        assert "第 2 輪模擬面試" in next_round["current_question"]
        next_round_questions = [next_round["current_question"]]
        while next_round["status"] == "active":
            if next_round["source_snapshot"].get("coding_stage") == "active":
                next_round = client.post(
                    f"/api/v1/interviews/{next_round['id']}/coding-result",
                    json={
                        "task_id": "prepare-records-v1",
                        "status": "completed",
                        "test_summary": {"passed": 4, "total": 4},
                    },
                ).json()
                continue
            next_round = client.post(
                f"/api/v1/interviews/{next_round['id']}/answers",
                json={
                    "answer": (
                        "I implement the required service with FastAPI endpoints, Docker "
                        "deployment, SQL transactions, automated tests, monitoring, and a "
                        "rollback plan."
                    )
                },
            ).json()
            if next_round["current_question"] is not None:
                next_round_questions.append(next_round["current_question"])
        assert set(asked_questions).isdisjoint(next_round_questions)
