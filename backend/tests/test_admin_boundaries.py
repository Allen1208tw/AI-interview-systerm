from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.main import create_app


def _app() -> object:
    return create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        now=lambda: datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
    )


def test_removed_smtp_administration_is_not_exposed() -> None:
    with TestClient(_app(), base_url="https://testserver") as owner:
        assert (
            owner.post(
                "/api/v1/auth/login",
                json={"email": "owner@example.com", "password": "Owner-password-123"},
            ).status_code
            == 200
        )
        assert owner.get("/api/v1/admin/smtp").status_code == 404


def test_owner_can_suspend_member_without_private_content_fields() -> None:
    with TestClient(_app(), base_url="https://testserver") as client:
        assert (
            client.post(
                "/api/v1/auth/register/request",
                json={"email": "member@example.com", "password": "Member-password-123"},
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "member@example.com", "password": "Member-password-123"},
            ).status_code
            == 200
        )
        assert client.get("/api/v1/admin/members").status_code == 403
        member_session = client.cookies.get("session")

        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "owner@example.com", "password": "Owner-password-123"},
            ).status_code
            == 200
        )
        listed = client.get("/api/v1/admin/members")
        assert listed.status_code == 200
        member_row = next(row for row in listed.json() if row["role"] == "member")
        assert set(member_row) == {"id", "email", "role", "status"}
        assert (
            client.patch(
                f"/api/v1/admin/members/{member_row['id']}", json={"status": "suspended"}
            ).status_code
            == 200
        )

        assert member_session is not None
        client.cookies.set("session", member_session)
        assert client.get("/api/v1/auth/me").status_code == 401
