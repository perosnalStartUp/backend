from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import Message


class MessageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_by_chat(
        self,
        *,
        chat_id: UUID,
        after_sequence: int | None,
        limit: int,
    ) -> list[Message]:
        statement = select(Message).where(Message.chat_id == chat_id)
        if after_sequence is not None:
            statement = statement.where(Message.sequence_number > after_sequence)
        statement = statement.order_by(Message.sequence_number.asc()).limit(limit)
        result = await self.session.execute(statement)
        return list(result.scalars().all())
