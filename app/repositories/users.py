from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import Profile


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
