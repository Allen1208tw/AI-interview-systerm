from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.main import create_app


def _app() -> object:
    return create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
    )


def _register(client: TestClient, email: str, password: str) -> None:
    assert (
        client.post(
            "/api/v1/auth/register/request", json={"email": email, "password": password}
        ).status_code
        == 201
    )


def test_owner_password_reset_revokes_member_sessions_and_allows_new_login() -> None:
    with TestClient(_app(), base_url="https://testserver") as client:
        _register(client, "member@example.com", "Old-password-123")
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "Old-password-123"},
            ).status_code
            == 200
        )
        assert client.get("/api/v1/auth/me").status_code == 200

        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "owner@example.com", "password": "Owner-password-123"},
            ).status_code
            == 200
        )
        member = next(
            row for row in client.get("/api/v1/admin/members").json() if row["role"] == "member"
        )
        assert (
            client.put(
                f"/api/v1/admin/members/{member['id']}/password",
                json={"current_password": "Owner-password-123", "new_password": "New-password-456"},
            ).status_code
            == 204
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "Old-password-123"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "New-password-456"},
            ).status_code
            == 200
        )


def test_logout_revokes_only_current_session() -> None:
    with TestClient(_app(), base_url="https://testserver") as client:
        _register(client, "member@example.com", "Member-password-123")
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "Member-password-123"},
            ).status_code
            == 200
        )
        assert client.post("/api/v1/auth/logout").status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401


def test_authenticated_password_change_revokes_all_old_sessions() -> None:
    with TestClient(_app(), base_url="https://testserver") as client:
        _register(client, "member@example.com", "Old-password-123")
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "Old-password-123"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/auth/password/change",
                json={
                    "current_password": "Old-password-123",
                    "new_password": "Changed-password-456",
                },
            ).status_code
            == 200
        )
        assert client.get("/api/v1/auth/me").status_code == 401
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "Changed-password-456"},
            ).status_code
            == 200
        )


def test_user_can_explicitly_revoke_all_sessions() -> None:
    with TestClient(_app(), base_url="https://testserver") as client:
        _register(client, "member@example.com", "Member-password-123")
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "Member-password-123"},
            ).status_code
            == 200
        )
        first_session = client.cookies.get("session")
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "Member-password-123"},
            ).status_code
            == 200
        )
        second_session = client.cookies.get("session")
        assert (
            client.post(
                "/api/v1/auth/sessions/revoke-all", json={"current_password": "Member-password-123"}
            ).status_code
            == 204
        )
        for token in (first_session, second_session):
            assert token is not None
            client.cookies.set("session", token)
            assert client.get("/api/v1/auth/me").status_code == 401
