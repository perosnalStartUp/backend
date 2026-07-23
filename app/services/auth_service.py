from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import NoReturn

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    SessionRecord,
    generate_session_token,
    hash_password,
    hash_session_token,
    normalize_email,
    verify_password,
)
from app.db.models.core import Profile
from app.repositories.users import UserRepository

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
MIN_PASSWORD_LENGTH = 8


@dataclass(frozen=True)
class AuthSession:
    token: str
    max_age_seconds: int
    record: SessionRecord


@dataclass(frozen=True)
class AuthResult:
    user: Profile
    session: AuthSession


class AuthService:
    """Authenticate local email/password users with PostgreSQL-backed sessions.

    Password hashes and SHA-256 session-token hashes are stored in PostgreSQL;
    only the opaque token is returned for the HTTP-only cookie.  This works
    across API instances sharing the database.

    Password reset and WeChat OAuth are not stubbed here.  Add dedicated start,
    callback, and completion endpoints once their email/redirect/session
    contracts are defined, then reuse this service's session creation path.
    """

    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)

    async def register(self, *, email: str, password: str) -> AuthResult:
        normalized_email = self._validate_email(email)
        self._validate_password(password)

        existing_user = await self.users.get_by_email(normalized_email)
        if existing_user is not None:
            raise AppError(
                "EMAIL_ALREADY_EXISTS",
                "An account with this email already exists.",
                status_code=status.HTTP_409_CONFLICT,
            )

        try:
            user = await self.users.create_with_password(
                email=normalized_email,
                password_hash=hash_password(password),
            )
            session = await self._create_session(user, remember=False)
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise AppError(
                "EMAIL_ALREADY_EXISTS",
                "An account with this email already exists.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        return AuthResult(user=user, session=session)

    async def login(self, *, email: str, password: str, remember: bool) -> AuthResult:
        normalized_email = normalize_email(email)
        user = await self.users.get_by_email(normalized_email)
        if user is None:
            self._raise_invalid_credentials()
        password_hash = user.password_hash
        if password_hash is None:
            self._raise_invalid_credentials()
        if not verify_password(password, password_hash):
            self._raise_invalid_credentials()
        session = await self._create_session(user, remember=remember)
        await self.db.commit()
        return AuthResult(user=user, session=session)

    async def logout(self, *, token: str) -> None:
        await self.users.revoke_session(token_hash=hash_session_token(token))
        await self.db.commit()

    async def get_session(self, *, token: str) -> SessionRecord | None:
        stored = await self.users.get_session(token_hash=hash_session_token(token))
        if stored is None:
            return None
        if stored.expires_at <= datetime.now(UTC):
            await self.users.revoke_session(token_hash=stored.token_hash)
            await self.db.commit()
            return None
        return SessionRecord(
            user_id=stored.user_id,
            expires_at=stored.expires_at,
            created_at=stored.created_at,
        )

    async def get_authenticated_user(self, *, token: str) -> Profile:
        record = await self.get_session(token=token)
        if record is None:
            raise AppError(
                "UNAUTHORIZED",
                "Authentication required.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        user = await self.users.get_by_id(record.user_id)
        if user is None:
            await self.users.revoke_session(token_hash=hash_session_token(token))
            await self.db.commit()
            raise AppError(
                "UNAUTHORIZED",
                "Authentication required.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        return user

    async def _create_session(self, user: Profile, *, remember: bool) -> AuthSession:
        max_age_seconds = self._session_max_age_seconds(remember=remember)
        token = generate_session_token()
        now = datetime.now(UTC)
        record = SessionRecord(
            user_id=user.id,
            expires_at=now + timedelta(seconds=max_age_seconds),
            created_at=now,
        )
        await self.users.create_session(
            token_hash=hash_session_token(token),
            user_id=user.id,
            expires_at=record.expires_at,
            created_at=record.created_at,
        )
        return AuthSession(token=token, max_age_seconds=max_age_seconds, record=record)

    def _session_max_age_seconds(self, *, remember: bool) -> int:
        days = (
            self.settings.remember_me_expire_days
            if remember
            else self.settings.session_expire_days
        )
        return days * 24 * 60 * 60

    @staticmethod
    def _validate_email(email: str) -> str:
        normalized_email = normalize_email(email)
        if not EMAIL_PATTERN.match(normalized_email):
            raise AppError(
                "INVALID_EMAIL",
                "Enter a valid email address.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return normalized_email

    @staticmethod
    def _validate_password(password: str) -> None:
        if len(password) < MIN_PASSWORD_LENGTH:
            raise AppError(
                "WEAK_PASSWORD",
                "Use at least 8 characters.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

    @staticmethod
    def _raise_invalid_credentials() -> NoReturn:
        raise AppError(
            "INVALID_CREDENTIALS",
            "Email or password is incorrect.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
