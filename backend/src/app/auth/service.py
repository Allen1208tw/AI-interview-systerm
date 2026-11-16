import hashlib
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Protocol

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Engine, bindparam, create_engine, delete, func, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.models import (
    Base,
    RateLimitEvent,
    SessionRecord,
    SharedOpenAIKeyAuditEvent,
    SharedOpenAIKeyConfiguration,
    SmtpConfiguration,
    User,
    UserRole,
    UserStatus,
    VerificationChallenge,
)
from app.auth.security import (
    hash_password,
    hash_secret,
    new_session_token,
    secrets_match,
    verify_password,
)


class Mailer(Protocol):
    def send_code(self, recipient: str, code: str, smtp_settings: Mapping[str, object]) -> None: ...

    def send_test(self, recipient: str, smtp_settings: Mapping[str, object]) -> None: ...


def _normalise_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class AuthService:
    def __init__(
        self,
        database_url: str,
        mailer: Mailer,
        now: Callable[[], datetime],
        verification_code: Callable[[], str],
        bootstrap_owner: tuple[str, str] | None,
        smtp_ready: bool,
        secret_pepper: str = "development-only-pepper",
        settings_encryption_key: str = ("MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="),
    ) -> None:
        engine_args: dict[str, object] = {"pool_pre_ping": True}
        if database_url.startswith("sqlite"):
            engine_args["connect_args"] = {"check_same_thread": False}
            if database_url.endswith(":memory:"):
                engine_args["poolclass"] = StaticPool
        self.engine: Engine = create_engine(database_url, **engine_args)
        self.sessions: sessionmaker[Session] = sessionmaker(self.engine, expire_on_commit=False)
        self.mailer = mailer
        self.now: Callable[[], datetime] = lambda: _normalise_time(now())
        self.verification_code = verification_code
        self.smtp_ready = smtp_ready
        self.secret_pepper = secret_pepper
        try:
            self.fernet: Fernet | None = Fernet(settings_encryption_key.encode())
        except (TypeError, ValueError):
            # Never fall back to plaintext if server key material is absent or invalid.
            self.fernet = None
        Base.metadata.create_all(self.engine)
        if bootstrap_owner is not None:
            self._bootstrap_owner(*bootstrap_owner)
        with self.sessions() as db:
            saved_smtp = db.get(SmtpConfiguration, 1)
            self.smtp_ready = self.smtp_ready or bool(
                saved_smtp is not None and saved_smtp.last_test_succeeded
            )

    def _bootstrap_owner(self, email: str, password: str) -> None:
        email = email.strip().lower()
        with self.sessions.begin() as db:
            if db.scalar(select(User).where(User.role == UserRole.OWNER)) is None:
                db.add(
                    User(
                        email=email,
                        password_hash=hash_password(password),
                        role=UserRole.OWNER,
                        status=UserStatus.ACTIVE,
                        created_at=self.now(),
                    )
                )

    def close(self) -> None:
        self.engine.dispose()

    def _consume_rate_limit(
        self, action: str, subject: str, maximum: int, window: timedelta
    ) -> None:
        with self.sessions.begin() as db:
            self._record_rate_limit(db, action, subject, maximum, window)

    def _record_rate_limit(
        self,
        db: Session,
        action: str,
        subject: str,
        maximum: int,
        window: timedelta,
    ) -> None:
        cutoff = self.now() - window
        count = db.scalar(
            select(func.count(RateLimitEvent.id)).where(
                RateLimitEvent.action == action,
                RateLimitEvent.subject == subject,
                RateLimitEvent.created_at >= cutoff,
            )
        )
        if count is not None and count >= maximum:
            raise AuthError(429, "請求過於頻繁，請稍後再試")
        db.add(RateLimitEvent(action=action, subject=subject, created_at=self.now()))

    def request_registration(self, email: str, password: str, source_ip: str) -> None:
        email = email.strip().lower()
        if len(password) < 8:
            raise AuthError(422, "密碼至少需要 8 個字元")
        now = self.now()
        self._consume_rate_limit("register_ip", source_ip, 10, timedelta(minutes=15))
        self._consume_rate_limit("register_email", email, 3, timedelta(hours=1))
        with self.sessions.begin() as db:
            user = db.scalar(select(User).where(User.email == email))
            if user is not None and user.status != UserStatus.PENDING:
                raise AuthError(409, "此電子郵件已註冊")
            if user is None:
                user = User(
                    email=email,
                    password_hash=hash_password(password),
                    role=UserRole.MEMBER,
                    status=UserStatus.ACTIVE,
                    created_at=now,
                )
                db.add(user)
            else:
                user.password_hash = hash_password(password)
                user.status = UserStatus.ACTIVE

    def verify_registration(self, email: str, code: str) -> None:
        email = email.strip().lower()
        error: AuthError | None = None
        with self.sessions() as db:
            challenge = db.scalar(
                select(VerificationChallenge).where(
                    VerificationChallenge.email == email,
                    VerificationChallenge.purpose == "registration",
                )
            )
            user = db.scalar(select(User).where(User.email == email))
            if user is not None and user.status == UserStatus.ACTIVE:
                db.commit()
                return
            if challenge is None or user is None or challenge.consumed_at is not None:
                error = AuthError(400, "驗證碼無效")
            elif challenge.expires_at <= self.now() or challenge.attempts >= 5:
                error = AuthError(400, "驗證碼已失效")
            elif not secrets_match(code, challenge.code_hash, self.secret_pepper):
                challenge.attempts += 1
                error = AuthError(400, "驗證碼無效")
            else:
                challenge.consumed_at = self.now()
                user.status = UserStatus.ACTIVE
            db.commit()
        if error is not None:
            raise error

    def resend_registration(self, email: str, source_ip: str) -> None:
        email = email.strip().lower()
        now = self.now()
        code = ""
        with self.sessions.begin() as db:
            user = db.scalar(select(User).where(User.email == email))
            challenge = db.scalar(
                select(VerificationChallenge)
                .where(
                    VerificationChallenge.email == email,
                    VerificationChallenge.purpose == "registration",
                )
                .with_for_update()
            )
            if user is not None and user.status == UserStatus.ACTIVE:
                return
            if user is None or user.status != UserStatus.PENDING or challenge is None:
                raise AuthError(400, "沒有待驗證的註冊")
            if challenge.sent_at + timedelta(seconds=60) > now:
                raise AuthError(429, "請在 60 秒後再重寄")
            self._record_rate_limit(db, "register_ip", source_ip, 10, timedelta(minutes=15))
            self._record_rate_limit(db, "register_email", email, 3, timedelta(hours=1))
            code = self.verification_code()
            challenge.code_hash = hash_secret(code, self.secret_pepper)
            challenge.expires_at = now + timedelta(minutes=10)
            challenge.attempts = 0
            challenge.sent_at = now
            challenge.consumed_at = None
        self._deliver_code(email, code)

    def login(
        self, email: str, password: str, source_ip: str = "service"
    ) -> tuple[User, str]:
        email = email.strip().lower()
        # Bound online password guessing before running the expensive Argon2 check.
        self._consume_rate_limit("login_ip", source_ip, 30, timedelta(minutes=15))
        self._consume_rate_limit("login_email", email, 10, timedelta(minutes=15))
        with self.sessions.begin() as db:
            user = db.scalar(select(User).where(User.email == email))
            if user is None or not verify_password(password, user.password_hash):
                raise AuthError(401, "電子郵件或密碼錯誤")
            if user.status != UserStatus.ACTIVE:
                raise AuthError(403, "帳號尚未啟用或已停用")
            token = new_session_token()
            db.add(
                SessionRecord(
                    user_id=user.id,
                    token_hash=hash_secret(token, self.secret_pepper),
                    created_at=self.now(),
                    expires_at=(
                        None if user.role == UserRole.OWNER else self.now() + timedelta(days=30)
                    ),
                )
            )
            return user, token

    def authenticate(self, token: str | None) -> User:
        if token is None:
            raise AuthError(401, "尚未登入")
        with self.sessions() as db:
            record = db.scalar(
                select(SessionRecord).where(
                    SessionRecord.token_hash == hash_secret(token, self.secret_pepper)
                )
            )
            if (
                record is None
                or record.revoked_at is not None
                or (record.expires_at is not None and record.expires_at <= self.now())
            ):
                raise AuthError(401, "工作階段已失效")
            user = db.get(User, record.user_id)
            if user is None or user.status != UserStatus.ACTIVE:
                raise AuthError(401, "工作階段已失效")
            return user

    def logout(self, token: str | None) -> None:
        if token is None:
            return
        with self.sessions.begin() as db:
            record = db.scalar(
                select(SessionRecord).where(
                    SessionRecord.token_hash == hash_secret(token, self.secret_pepper)
                )
            )
            if record is not None and record.revoked_at is None:
                record.revoked_at = self.now()

    def request_password_reset(self, email: str, source_ip: str) -> None:
        email = email.strip().lower()
        if not self.smtp_ready:
            raise AuthError(503, "電子郵件服務目前無法使用")
        self._consume_rate_limit("reset_ip", source_ip, 10, timedelta(minutes=15))
        self._consume_rate_limit("reset_email", email, 3, timedelta(hours=1))
        with self.sessions() as db:
            user = db.scalar(
                select(User).where(
                    User.email == email,
                    User.status == UserStatus.ACTIVE,
                )
            )
            recent = db.scalar(
                select(VerificationChallenge).where(
                    VerificationChallenge.email == email,
                    VerificationChallenge.purpose == "password_reset",
                )
            )
        if user is None:
            return
        if recent is not None and recent.sent_at + timedelta(seconds=60) > self.now():
            return
        code = self.verification_code()
        now = self.now()
        with self.sessions.begin() as db:
            challenge = db.scalar(
                select(VerificationChallenge).where(
                    VerificationChallenge.email == email,
                    VerificationChallenge.purpose == "password_reset",
                )
            )
            if challenge is None:
                challenge = VerificationChallenge(
                    email=email,
                    purpose="password_reset",
                    code_hash="",
                    expires_at=now,
                    sent_at=now,
                )
                db.add(challenge)
            challenge.code_hash = hash_secret(code, self.secret_pepper)
            challenge.expires_at = now + timedelta(minutes=10)
            challenge.attempts = 0
            challenge.sent_at = now
            challenge.consumed_at = None
        self._deliver_code(email, code)

    def reset_password(self, email: str, code: str, new_password: str) -> None:
        email = email.strip().lower()
        if len(new_password) < 8:
            raise AuthError(422, "密碼至少需要 8 個字元")
        error: AuthError | None = None
        now = self.now()
        with self.sessions() as db:
            challenge = db.scalar(
                select(VerificationChallenge).where(
                    VerificationChallenge.email == email,
                    VerificationChallenge.purpose == "password_reset",
                )
            )
            user = db.scalar(select(User).where(User.email == email))
            if challenge is None or user is None or challenge.consumed_at is not None:
                error = AuthError(400, "驗證碼無效")
            elif challenge.expires_at <= now or challenge.attempts >= 5:
                error = AuthError(400, "驗證碼已失效")
            elif not secrets_match(code, challenge.code_hash, self.secret_pepper):
                challenge.attempts += 1
                error = AuthError(400, "驗證碼無效")
            else:
                challenge.consumed_at = now
                user.password_hash = hash_password(new_password)
                for record in db.scalars(
                    select(SessionRecord).where(
                        SessionRecord.user_id == user.id,
                        SessionRecord.revoked_at.is_(None),
                    )
                ):
                    record.revoked_at = now
            db.commit()
        if error is not None:
            raise error

    def change_password(self, token: str | None, current_password: str, new_password: str) -> None:
        user = self.authenticate(token)
        if len(new_password) < 8:
            raise AuthError(422, "密碼至少需要 8 個字元")
        if not verify_password(current_password, user.password_hash):
            raise AuthError(403, "目前密碼不正確")
        with self.sessions.begin() as db:
            saved_user = db.get(User, user.id)
            if saved_user is None:
                raise AuthError(401, "工作階段已失效")
            saved_user.password_hash = hash_password(new_password)
            for record in db.scalars(
                select(SessionRecord).where(
                    SessionRecord.user_id == saved_user.id,
                    SessionRecord.revoked_at.is_(None),
                )
            ):
                record.revoked_at = self.now()

    def _require_owner(self, token: str | None) -> User:
        user = self.authenticate(token)
        if user.role != UserRole.OWNER:
            raise AuthError(403, "只有系統擁有者可以執行此操作")
        return user

    def _smtp_settings(self, config: SmtpConfiguration) -> dict[str, object]:
        if self.fernet is None:
            raise AuthError(503, "伺服器加密金鑰無法使用")
        return {
            "host": config.host,
            "port": config.port,
            "username": config.username,
            "password": self.fernet.decrypt(config.password_ciphertext.encode()).decode(),
            "sender_email": config.sender_email,
            "use_tls": config.use_tls,
        }

    def _deliver_code(self, email: str, code: str) -> None:
        with self.sessions() as db:
            config = db.get(SmtpConfiguration, 1)
            settings = self._smtp_settings(config) if config is not None else {}
        try:
            self.mailer.send_code(email, code, settings)
        except Exception as error:
            self.smtp_ready = False
            with self.sessions.begin() as db:
                saved = db.get(SmtpConfiguration, 1)
                if saved is not None:
                    saved.last_test_succeeded = False
            raise AuthError(503, "驗證信暫時無法寄出，請稍後再試") from error

    def smtp_status(self, token: str | None) -> dict[str, object]:
        self._require_owner(token)
        with self.sessions() as db:
            config = db.get(SmtpConfiguration, 1)
            if config is None:
                return {
                    "configured": False,
                    "host": None,
                    "port": None,
                    "username": None,
                    "sender_email": None,
                    "use_tls": True,
                    "has_password": False,
                    "last_test_succeeded": False,
                }
            return {
                "configured": True,
                "host": config.host,
                "port": config.port,
                "username": config.username,
                "sender_email": config.sender_email,
                "use_tls": config.use_tls,
                "has_password": bool(config.password_ciphertext),
                "last_test_succeeded": config.last_test_succeeded,
            }

    def configure_smtp(
        self,
        token: str | None,
        current_password: str,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        sender_email: str,
        use_tls: bool,
    ) -> dict[str, object]:
        owner = self._require_owner(token)
        if not verify_password(current_password, owner.password_hash):
            raise AuthError(403, "目前密碼不正確")
        settings: dict[str, object] = {
            "host": host,
            "port": port,
            "username": username,
            "password": password,
            "sender_email": sender_email,
            "use_tls": use_tls,
        }
        try:
            self.mailer.send_test(owner.email, settings)
        except Exception as error:
            self.smtp_ready = False
            with self.sessions.begin() as db:
                saved = db.get(SmtpConfiguration, 1)
                if saved is not None:
                    saved.last_test_succeeded = False
            raise AuthError(502, "SMTP 測試失敗，請檢查設定") from error
        if self.fernet is None:
            raise AuthError(503, "伺服器加密金鑰無法使用")
        with self.sessions.begin() as db:
            config = db.get(SmtpConfiguration, 1)
            if config is None:
                config = SmtpConfiguration(
                    id=1,
                    host=host,
                    port=port,
                    username=username,
                    password_ciphertext="",
                    sender_email=sender_email,
                    use_tls=use_tls,
                    updated_at=self.now(),
                )
                db.add(config)
            config.host = host
            config.port = port
            config.username = username
            config.password_ciphertext = self.fernet.encrypt(password.encode()).decode()
            config.sender_email = sender_email
            config.use_tls = use_tls
            config.last_test_succeeded = True
            config.updated_at = self.now()
        self.smtp_ready = True
        return self.smtp_status(token)

    def delete_smtp(self, token: str | None, current_password: str) -> None:
        owner = self._require_owner(token)
        if not verify_password(current_password, owner.password_hash):
            raise AuthError(403, "目前密碼不正確")
        with self.sessions.begin() as db:
            config = db.get(SmtpConfiguration, 1)
            if config is not None:
                db.delete(config)
        self.smtp_ready = False

    def shared_openai_key_status(self, token: str | None) -> dict[str, object]:
        self._require_owner(token)
        with self.sessions() as db:
            config = db.get(SharedOpenAIKeyConfiguration, 1)
            if config is None:
                return {
                    "configured": False,
                    "key_fingerprint": None,
                    "last_test_succeeded": False,
                    "last_tested_at": None,
                    "updated_at": None,
                }
            return {
                "configured": True,
                "key_fingerprint": config.key_fingerprint,
                "last_test_succeeded": config.last_test_succeeded,
                "last_tested_at": (
                    None if config.last_tested_at is None else config.last_tested_at.isoformat()
                ),
                "updated_at": config.updated_at.isoformat(),
            }

    def _store_shared_openai_key(
        self, owner_id: int, token: str | None, value: str
    ) -> dict[str, object]:
        if self.fernet is None:
            self._record_shared_key_audit(owner_id, "configure", "protection_fail")
            raise AuthError(503, "OpenAI API Key cannot be safely stored")
        fingerprint = f"sha256:{hashlib.sha256(value.encode()).hexdigest()[:12]}"
        with self.sessions.begin() as db:
            config = db.get(SharedOpenAIKeyConfiguration, 1)
            if config is None:
                config = SharedOpenAIKeyConfiguration(
                    id=1,
                    ciphertext="",
                    key_fingerprint=fingerprint,
                    last_test_succeeded=True,
                    last_tested_at=self.now(),
                    updated_at=self.now(),
                )
                db.add(config)
            config.ciphertext = self.fernet.encrypt(value.encode()).decode()
            config.key_fingerprint = fingerprint
            config.last_test_succeeded = True
            config.last_tested_at = self.now()
            config.updated_at = self.now()
            db.add(
                SharedOpenAIKeyAuditEvent(
                    actor_user_id=owner_id,
                    action="configure",
                    outcome="succeeded",
                    created_at=self.now(),
                )
            )
        return self.shared_openai_key_status(token)

    def _delete_shared_openai_key(self, owner_id: int) -> None:
        with self.sessions.begin() as db:
            config = db.get(SharedOpenAIKeyConfiguration, 1)
            if config is not None:
                db.delete(config)
            db.add(
                SharedOpenAIKeyAuditEvent(
                    actor_user_id=owner_id,
                    action="delete",
                    outcome="succeeded",
                    created_at=self.now(),
                )
            )

    def _record_shared_openai_key_validation(self, succeeded: bool) -> None:
        """Retain validation status only when a saved configuration already exists."""
        with self.sessions.begin() as db:
            config = db.get(SharedOpenAIKeyConfiguration, 1)
            if config is not None:
                config.last_test_succeeded = succeeded
                config.last_tested_at = self.now()

    def shared_openai_key_for_runtime(self) -> str:
        """Unseal the sole persisted key material for trusted server runtime code."""
        from app.auth.shared_openai_key import SharedOpenAIKeyUnavailable

        if self.fernet is None:
            raise SharedOpenAIKeyUnavailable("shared OpenAI key is unavailable")
        with self.sessions() as db:
            config = db.get(SharedOpenAIKeyConfiguration, 1)
            ciphertext = None if config is None else config.ciphertext
        if not ciphertext:
            raise SharedOpenAIKeyUnavailable("shared OpenAI key is unavailable")
        try:
            value = self.fernet.decrypt(ciphertext.encode()).decode().strip()
        except (InvalidToken, UnicodeDecodeError, ValueError) as error:
            raise SharedOpenAIKeyUnavailable("shared OpenAI key is unavailable") from error
        if not value:
            raise SharedOpenAIKeyUnavailable("shared OpenAI key is unavailable")
        return value

    def configure_shared_openai_key(
        self,
        token: str | None,
        current_password: str,
        api_key: str,
        *,
        validate: Callable[[str], None],
    ) -> dict[str, object]:
        """Validate first, then atomically replace the encrypted server key."""
        owner = self._require_owner(token)
        if not verify_password(current_password, owner.password_hash):
            self._record_shared_key_audit(owner.id, "configure", "denied")
            raise AuthError(403, "目前密碼不正確")
        value = api_key.strip()
        if not value:
            self._record_shared_key_audit(owner.id, "configure", "rejected")
            raise AuthError(422, "OpenAI API Key 不可為空白")
        try:
            validate(value)
        except Exception as error:
            self._record_shared_openai_key_validation(False)
            self._record_shared_key_audit(owner.id, "configure", "validation_fail")
            raise AuthError(502, "OpenAI API Key 驗證失敗，既有設定未變更") from error
        return self._store_shared_openai_key(owner.id, token, value)

    def test_shared_openai_key(
        self,
        token: str | None,
        current_password: str,
        api_key: str,
        *,
        validate: Callable[[str], None],
    ) -> None:
        owner = self._require_owner(token)
        if not verify_password(current_password, owner.password_hash):
            self._record_shared_key_audit(owner.id, "test", "denied")
            raise AuthError(403, "目前密碼不正確")
        value = api_key.strip()
        if not value:
            self._record_shared_key_audit(owner.id, "test", "rejected")
            raise AuthError(422, "OpenAI API Key 不可為空白")
        try:
            validate(value)
        except Exception as error:
            self._record_shared_openai_key_validation(False)
            self._record_shared_key_audit(owner.id, "test", "validation_fail")
            raise AuthError(502, "OpenAI API Key 驗證失敗") from error
        self._record_shared_openai_key_validation(True)
        self._record_shared_key_audit(owner.id, "test", "succeeded")

    def delete_shared_openai_key(self, token: str | None, current_password: str) -> None:
        owner = self._require_owner(token)
        if not verify_password(current_password, owner.password_hash):
            self._record_shared_key_audit(owner.id, "delete", "denied")
            raise AuthError(403, "目前密碼不正確")
        self._delete_shared_openai_key(owner.id)

    def _record_shared_key_audit(self, actor_user_id: int, action: str, outcome: str) -> None:
        with self.sessions.begin() as db:
            db.add(
                SharedOpenAIKeyAuditEvent(
                    actor_user_id=actor_user_id,
                    action=action,
                    outcome=outcome,
                    created_at=self.now(),
                )
            )

    def list_members(self, token: str | None) -> list[dict[str, object]]:
        self._require_owner(token)
        with self.sessions() as db:
            users = db.scalars(select(User).order_by(User.id)).all()
            return [
                {"id": user.id, "email": user.email, "role": user.role, "status": user.status}
                for user in users
            ]

    def set_member_status(self, token: str | None, user_id: int, status: str) -> dict[str, object]:
        self._require_owner(token)
        if status not in {UserStatus.ACTIVE, UserStatus.SUSPENDED}:
            raise AuthError(422, "不支援的會員狀態")
        with self.sessions.begin() as db:
            user = db.get(User, user_id)
            if user is None:
                raise AuthError(404, "找不到會員")
            if user.role == UserRole.OWNER:
                raise AuthError(400, "不能停用唯一擁有者")
            user.status = status
            if status == UserStatus.SUSPENDED:
                for record in db.scalars(
                    select(SessionRecord).where(
                        SessionRecord.user_id == user.id,
                        SessionRecord.revoked_at.is_(None),
                    )
                ):
                    record.revoked_at = self.now()
            return {"id": user.id, "email": user.email, "role": user.role, "status": user.status}

    def reset_member_password(
        self,
        token: str | None,
        user_id: int,
        current_password: str,
        new_password: str,
    ) -> None:
        owner = self._require_owner(token)
        if not verify_password(current_password, owner.password_hash):
            raise AuthError(403, "目前密碼不正確")
        if len(new_password) < 8:
            raise AuthError(422, "新密碼至少需要 8 個字元")
        with self.sessions.begin() as db:
            member = db.get(User, user_id)
            if member is None or member.role != UserRole.MEMBER:
                raise AuthError(404, "找不到可重設密碼的使用者")
            member.password_hash = hash_password(new_password)
            for record in db.scalars(
                select(SessionRecord).where(
                    SessionRecord.user_id == member.id,
                    SessionRecord.revoked_at.is_(None),
                )
            ):
                record.revoked_at = self.now()

    def delete_member_account(
        self,
        token: str | None,
        user_id: int,
        current_password: str,
    ) -> None:
        """Permanently erase another account and every record owned by it."""
        from app.documents.models import DocumentVersion, SourceSnapshot
        from app.github.models import (
            GitHubAppAuthorizationState,
            GitHubAppInstallation,
            GitHubRepositoryConnection,
        )
        from app.interviews.models import InterviewEvidenceCard, InterviewSession
        from app.jobs.models import (
            JobAnalysis,
            JobAnalysisRepositoryEvidence,
            JobSourceSnapshot,
            SelectedJob,
        )
        from app.matches.models import (
            AdministratorSummaryAuditEvent,
            AnalysisJob,
            CapabilityEvidence,
            CriticalRequirement,
            JobPreflightSnapshot,
            MatchResult,
            MatchScope,
            RepositorySnapshot,
        )
        from app.reports.models import UserReport

        owner = self._require_owner(token)
        if not verify_password(current_password, owner.password_hash):
            raise AuthError(403, "目前密碼不正確")
        with self.sessions.begin() as db:
            member = db.get(User, user_id)
            if member is None:
                raise AuthError(404, "找不到可刪除的使用者")
            if member.id == owner.id:
                raise AuthError(400, "不能刪除目前登入的擁有者帳號")
            if member.role == UserRole.OWNER:
                owner_count = db.scalar(
                    select(func.count()).select_from(User).where(User.role == UserRole.OWNER)
                )
                if owner_count is None or owner_count <= 1:
                    raise AuthError(400, "至少必須保留一個擁有者帳號")
            db.execute(delete(UserReport).where(UserReport.user_id == member.id))
            interview_ids = db.scalars(
                select(InterviewSession.id).where(InterviewSession.user_id == member.id)
            ).all()
            if interview_ids:
                db.execute(
                    delete(InterviewEvidenceCard).where(
                        InterviewEvidenceCard.session_id.in_(interview_ids)
                    )
                )
            db.execute(delete(InterviewSession).where(InterviewSession.user_id == member.id))

            result_ids = db.scalars(
                select(MatchResult.id).where(MatchResult.user_id == member.id)
            ).all()
            if result_ids:
                db.execute(
                    delete(CapabilityEvidence).where(CapabilityEvidence.result_id.in_(result_ids))
                )
                db.execute(
                    delete(CriticalRequirement).where(CriticalRequirement.result_id.in_(result_ids))
                )
                db.execute(
                    delete(AdministratorSummaryAuditEvent).where(
                        AdministratorSummaryAuditEvent.result_id.in_(result_ids)
                    )
                )
            db.execute(
                delete(AdministratorSummaryAuditEvent).where(
                    AdministratorSummaryAuditEvent.actor_id == member.id
                )
            )
            db.execute(delete(MatchResult).where(MatchResult.user_id == member.id))

            scope_ids = db.scalars(
                select(MatchScope.id).where(MatchScope.user_id == member.id)
            ).all()
            if scope_ids:
                db.execute(
                    delete(RepositorySnapshot).where(RepositorySnapshot.scope_id.in_(scope_ids))
                )
                db.execute(
                    delete(JobPreflightSnapshot).where(JobPreflightSnapshot.scope_id.in_(scope_ids))
                )
            db.execute(delete(AnalysisJob).where(AnalysisJob.user_id == member.id))
            db.execute(delete(MatchScope).where(MatchScope.user_id == member.id))

            analysis_ids = db.scalars(
                select(JobAnalysis.id).where(JobAnalysis.user_id == member.id)
            ).all()
            if analysis_ids:
                db.execute(
                    delete(JobAnalysisRepositoryEvidence).where(
                        JobAnalysisRepositoryEvidence.analysis_id.in_(analysis_ids)
                    )
                )
            db.execute(delete(JobAnalysis).where(JobAnalysis.user_id == member.id))

            selected_job_ids = db.scalars(
                select(SelectedJob.id).where(SelectedJob.user_id == member.id)
            ).all()
            if selected_job_ids:
                # Goal 6's company-context table was retired from the product
                # model, but existing deployments can still have its FK rows.
                # Remove those legacy rows before their selected jobs.
                if db.bind is not None and inspect(db.bind).has_table("company_context_sources"):
                    db.execute(
                        text(
                            "DELETE FROM company_context_sources "
                            "WHERE user_id = :user_id OR selected_job_id IN :selected_job_ids"
                        ).bindparams(bindparam("selected_job_ids", expanding=True)),
                        {"user_id": member.id, "selected_job_ids": selected_job_ids},
                    )
                db.execute(
                    delete(JobSourceSnapshot).where(
                        JobSourceSnapshot.selected_job_id.in_(selected_job_ids)
                    )
                )
            db.execute(delete(SelectedJob).where(SelectedJob.user_id == member.id))

            installation_ids = db.scalars(
                select(GitHubAppInstallation.id).where(GitHubAppInstallation.user_id == member.id)
            ).all()
            if installation_ids:
                db.execute(
                    delete(GitHubRepositoryConnection).where(
                        GitHubRepositoryConnection.installation_id.in_(installation_ids)
                    )
                )
            db.execute(
                delete(GitHubAppAuthorizationState).where(
                    GitHubAppAuthorizationState.user_id == member.id
                )
            )
            db.execute(
                delete(GitHubAppInstallation).where(GitHubAppInstallation.user_id == member.id)
            )

            db.execute(delete(DocumentVersion).where(DocumentVersion.user_id == member.id))
            db.execute(delete(SourceSnapshot).where(SourceSnapshot.user_id == member.id))
            db.execute(delete(SessionRecord).where(SessionRecord.user_id == member.id))
            db.execute(
                delete(VerificationChallenge).where(VerificationChallenge.email == member.email)
            )
            db.execute(delete(RateLimitEvent).where(RateLimitEvent.subject == member.email))
            db.delete(member)

    def revoke_all_sessions(self, token: str | None, current_password: str) -> None:
        user = self.authenticate(token)
        if not verify_password(current_password, user.password_hash):
            raise AuthError(403, "目前密碼不正確")
        with self.sessions.begin() as db:
            for record in db.scalars(
                select(SessionRecord).where(
                    SessionRecord.user_id == user.id,
                    SessionRecord.revoked_at.is_(None),
                )
            ):
                record.revoked_at = self.now()
