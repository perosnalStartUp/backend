from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import bcrypt


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SessionRecord:
    user_id: UUID
    expires_at: datetime
    created_at: datetime


class InMemorySessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionRecord] = {}

    def create(self, *, user_id: UUID, ttl: timedelta) -> tuple[str, SessionRecord]:
        token = generate_session_token()
        now = datetime.now(UTC)
        record = SessionRecord(
            user_id=user_id,
            expires_at=now + ttl,
            created_at=now,
        )
        self._sessions[hash_session_token(token)] = record
        return token, record

    def get(self, token: str) -> SessionRecord | None:
        token_hash = hash_session_token(token)
        record = self._sessions.get(token_hash)
        if record is None:
            return None
        if record.expires_at <= datetime.now(UTC):
            self._sessions.pop(token_hash, None)
            return None
        return record

    def revoke(self, token: str) -> None:
        self._sessions.pop(hash_session_token(token), None)

    def clear(self) -> None:
        self._sessions.clear()


session_store = InMemorySessionStore()
