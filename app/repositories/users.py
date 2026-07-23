from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import Profile, UserSession


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_email(self, email: str) -> Profile | None:
        result = await self.session.execute(select(Profile).where(Profile.email == email))
        return result.scalar_one_or_none()

    async def get_by_id(self, user_id: UUID) -> Profile | None:
        result = await self.session.execute(select(Profile).where(Profile.id == user_id))
        return result.scalar_one_or_none()

    async def create_with_password(self, *, email: str, password_hash: str) -> Profile:
        profile = Profile(email=email, password_hash=password_hash)
        self.session.add(profile)
        await self.session.flush()
        return profile

    async def update_name(self, *, user_id: UUID, name: str) -> Profile | None:
        profile = await self.get_by_id(user_id)
        if profile is None:
            return None
        profile.name = name
        await self.session.flush()
        return profile

    async def create_session(
        self,
        *,
        token_hash: str,
        user_id: UUID,
        expires_at: datetime,
        created_at: datetime,
    ) -> UserSession:
        session = UserSession(
            token_hash=token_hash,
            user_id=user_id,
            expires_at=expires_at,
            created_at=created_at,
        )
        self.session.add(session)
        await self.session.flush()
        return session

    async def get_session(self, *, token_hash: str) -> UserSession | None:
        result = await self.session.execute(
            select(UserSession).where(UserSession.token_hash == token_hash),
        )
        return result.scalar_one_or_none()

    async def revoke_session(self, *, token_hash: str) -> None:
        await self.session.execute(
            delete(UserSession).where(UserSession.token_hash == token_hash),
        )
