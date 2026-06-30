from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import NoReturn

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    SessionRecord,
    hash_password,
    normalize_email,
    session_store,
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
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise AppError(
                "EMAIL_ALREADY_EXISTS",
                "An account with this email already exists.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        return AuthResult(user=user, session=self._create_session(user, remember=False))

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
        return AuthResult(user=user, session=self._create_session(user, remember=remember))

    def logout(self, *, token: str) -> None:
        session_store.revoke(token)

    def get_session(self, *, token: str) -> SessionRecord | None:
        return session_store.get(token)

    async def get_authenticated_user(self, *, token: str) -> Profile:
        record = self.get_session(token=token)
        if record is None:
            raise AppError(
                "UNAUTHORIZED",
                "Authentication required.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        user = await self.users.get_by_id(record.user_id)
        if user is None:
            session_store.revoke(token)
            raise AppError(
                "UNAUTHORIZED",
                "Authentication required.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        return user

    def _create_session(self, user: Profile, *, remember: bool) -> AuthSession:
        max_age_seconds = self._session_max_age_seconds(remember=remember)
        token, record = session_store.create(
            user_id=user.id,
            ttl=timedelta(seconds=max_age_seconds),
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
