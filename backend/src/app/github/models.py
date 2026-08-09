from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import Base


class GitHubAppInstallation(Base):
    __tablename__ = "github_app_installations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    github_installation_id: Mapped[int] = mapped_column(Integer(), unique=True, index=True)
    account_login: Mapped[str] = mapped_column(String(255))
    connected_at: Mapped[datetime] = mapped_column(DateTime())
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)


class GitHubRepositoryConnection(Base):
    __tablename__ = "github_repository_connections"
    __table_args__ = (UniqueConstraint("installation_id", "github_repository_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    installation_id: Mapped[int] = mapped_column(
        ForeignKey("github_app_installations.id"), index=True
    )
    github_repository_id: Mapped[int] = mapped_column(Integer())
    full_name: Mapped[str] = mapped_column(String(512))
    visibility: Mapped[str] = mapped_column(String(16))
    default_branch: Mapped[str] = mapped_column(String(255))
    connected_at: Mapped[datetime] = mapped_column(DateTime())
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)


class GitHubAppAuthorizationState(Base):
    __tablename__ = "github_app_authorization_states"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    state_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime())
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
