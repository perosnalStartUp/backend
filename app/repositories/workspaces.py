from __future__ import annotations

from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import Workspace


class WorkspaceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_by_user(self, user_id: UUID) -> list[Workspace]:
        result = await self.session.execute(
            select(Workspace)
            .where(Workspace.user_id == user_id)
            .order_by(desc(Workspace.updated_at), desc(Workspace.created_at)),
        )
        return list(result.scalars().all())

    async def get_by_id_for_user(self, *, workspace_id: UUID, user_id: UUID) -> Workspace | None:
        result = await self.session.execute(
            select(Workspace).where(
                Workspace.id == workspace_id,
                Workspace.user_id == user_id,
            ),
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        user_id: UUID,
        name: str,
        description: str | None,
    ) -> Workspace:
        workspace = Workspace(
            user_id=user_id,
            workspace_name=name,
            description=description,
        )
        self.session.add(workspace)
        await self.session.flush()
        return workspace
