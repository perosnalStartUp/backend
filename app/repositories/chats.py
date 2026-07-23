from __future__ import annotations

from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import Chat, Lora, Model, VoiceLoraSet


class ChatRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_by_user(
        self,
        *,
        user_id: UUID,
        workspace_id: UUID | None,
        limit: int,
    ) -> list[Chat]:
        statement = select(Chat).where(Chat.user_id == user_id)
        if workspace_id is not None:
            statement = statement.where(Chat.workspace_id == workspace_id)
        statement = statement.order_by(desc(Chat.updated_at), desc(Chat.created_at)).limit(limit)
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def get_by_id_for_user(self, *, chat_id: UUID, user_id: UUID) -> Chat | None:
        result = await self.session.execute(
            select(Chat).where(
                Chat.id == chat_id,
                Chat.user_id == user_id,
            ),
        )
        return result.scalar_one_or_none()

    async def lock_by_id_for_user(self, *, chat_id: UUID, user_id: UUID) -> Chat | None:
        result = await self.session.execute(
            select(Chat)
            .where(Chat.id == chat_id, Chat.user_id == user_id)
            .with_for_update(),
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        user_id: UUID,
        workspace_id: UUID,
        title: str,
        model_id: UUID,
        lora_id: UUID,
    ) -> Chat:
        chat = Chat(
            user_id=user_id,
            workspace_id=workspace_id,
            title=title,
            model_id=model_id,
            lora_id=lora_id,
        )
        self.session.add(chat)
        await self.session.flush()
        return chat


class ModelRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_active_by_id(self, model_id: UUID) -> Model | None:
        result = await self.session.execute(
            select(Model).where(
                Model.id == model_id,
                Model.model_status == "active",
            ),
        )
        return result.scalar_one_or_none()


class LoraRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned_by_id(self, *, lora_id: UUID, user_id: UUID) -> Lora | None:
        result = await self.session.execute(
            select(Lora)
            .join(VoiceLoraSet, VoiceLoraSet.id == Lora.set_id)
            .where(
                Lora.id == lora_id,
                VoiceLoraSet.user_id == user_id,
            ),
        )
        return result.scalar_one_or_none()
