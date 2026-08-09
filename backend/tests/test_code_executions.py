from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.main import create_app


class Mailer:
    def send_code(self, recipient: str, code: str, smtp_settings: dict[str, object]) -> None:
        del recipient, code, smtp_settings

    def send_test(self, recipient: str, smtp_settings: dict[str, object]) -> None:
        del recipient, smtp_settings


def test_authenticated_member_can_run_python_and_read_exception_output() -> None:
    executed: list[str] = []

    def executor(source: str) -> dict[str, str]:
        executed.append(source)
        return {"status": "exception", "stdout": "", "stderr": "ValueError: invalid input"}

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=Mailer(),
        now=lambda: datetime(2026, 8, 9, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        code_executor=executor,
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

        response = client.post(
            "/api/v1/code-executions",
            json={"source": "raise ValueError('invalid input')"},
        )

    assert response.status_code == 200
    assert executed == ["raise ValueError('invalid input')"]
    assert response.json() == {
        "status": "exception",
        "stdout": "",
        "stderr": "ValueError: invalid input",
    }


def test_authenticated_member_receives_behaviour_based_test_summary() -> None:
    def executor(source: str) -> dict[str, object]:
        assert "prepare_records" in source
        if "latency" in source:
            actual = '[{"id":"latency","value":0.3005}]'
        elif "wrong-type" in source:
            actual = '[{"id":"valid","value":1}]'
        elif "api-1" in source:
            actual = '[{"id":"api-1","value":2},{"id":"api-2","value":4}]'
        else:
            actual = "[]"
        return {
            "status": "completed",
            "stdout": "__AI_INTERVIEW_ACTUAL__" + actual,
            "stderr": "",
        }

    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        mailer=Mailer(),
        now=lambda: datetime(2026, 8, 9, tzinfo=UTC),
        verification_code=lambda: "482913",
        smtp_ready=True,
        code_executor=executor,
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

        response = client.post(
            "/api/v1/code-executions",
            json={
                "source": "def prepare_records(records): return records",
                "task_id": "prepare-records-v1",
            },
        )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["test_summary"] == {"passed": 4, "total": 4}
