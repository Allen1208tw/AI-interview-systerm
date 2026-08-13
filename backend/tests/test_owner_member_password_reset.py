from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.models import User, UserRole
from app.main import create_app


def test_owner_can_reset_a_member_password_and_revoke_existing_sessions() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        now=lambda: datetime(2026, 8, 10, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
    )
    with TestClient(app, base_url="https://testserver") as client:
        assert client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        ).status_code == 201
        member_login = client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        )
        assert member_login.status_code == 200

        assert client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        ).status_code == 200
        members = client.get("/api/v1/admin/members").json()
        member_id = next(row["id"] for row in members if row["role"] == "member")
        assert client.put(
            f"/api/v1/admin/members/{member_id}/password",
            json={
                "current_password": "Owner-password-123",
                "new_password": "Replacement-password-456",
            },
        ).status_code == 204

        assert client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        ).status_code == 401
        assert client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Replacement-password-456"},
        ).status_code == 200


def test_owner_can_permanently_delete_a_selected_member() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        now=lambda: datetime(2026, 8, 10, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
    )
    with TestClient(app, base_url="https://testserver") as client:
        assert client.post(
            "/api/v1/auth/register/request",
            json={"email": "member@example.com", "password": "Member-password-123"},
        ).status_code == 201
        assert client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        ).status_code == 200
        member_id = next(
            row["id"]
            for row in client.get("/api/v1/admin/members").json()
            if row["email"] == "member@example.com"
        )
        assert client.request(
            "DELETE",
            f"/api/v1/admin/members/{member_id}",
            json={
                "current_password": "Owner-password-123",
            },
        ).status_code == 204
        assert client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "Member-password-123"},
        ).status_code == 401


def test_owner_can_delete_a_surplus_owner_but_not_their_own_account() -> None:
    app = create_app(
        auth_database_url="sqlite+pysqlite:///:memory:",
        now=lambda: datetime(2026, 8, 10, tzinfo=UTC),
        bootstrap_owner=("owner@example.com", "Owner-password-123"),
    )
    with TestClient(app, base_url="https://testserver") as client:
        assert client.post(
            "/api/v1/auth/register/request",
            json={"email": "surplus@example.com", "password": "Surplus-password-123"},
        ).status_code == 201
        with app.state.auth_service.sessions.begin() as db:
            surplus = db.scalar(select(User).where(User.email == "surplus@example.com"))
            assert surplus is not None
            surplus.role = UserRole.OWNER

        assert client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "Owner-password-123"},
        ).status_code == 200
        rows = client.get("/api/v1/admin/members").json()
        surplus_id = next(row["id"] for row in rows if row["email"] == "surplus@example.com")
        owner_id = next(row["id"] for row in rows if row["email"] == "owner@example.com")

        assert client.request(
            "DELETE",
            f"/api/v1/admin/members/{surplus_id}",
            json={"current_password": "Owner-password-123"},
        ).status_code == 204
        assert client.post(
            "/api/v1/auth/login",
            json={"email": "surplus@example.com", "password": "Surplus-password-123"},
        ).status_code == 401
        assert client.request(
            "DELETE",
            f"/api/v1/admin/members/{owner_id}",
            json={"current_password": "Owner-password-123"},
        ).status_code == 400
