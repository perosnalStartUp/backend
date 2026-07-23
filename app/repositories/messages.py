from __future__ import annotations

from uuid import UUID

from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import Chat, Message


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

    async def list_recent(self, *, chat_id: UUID, limit: int) -> list[Message]:
        result = await self.session.execute(
            select(Message)
            .where(Message.chat_id == chat_id)
            .order_by(desc(Message.sequence_number))
            .limit(limit),
        )
        return list(reversed(result.scalars().all()))

    async def next_sequence_number(self, *, chat_id: UUID) -> int:
        result = await self.session.execute(
            select(func.coalesce(func.max(Message.sequence_number), 0)).where(
                Message.chat_id == chat_id,
            ),
        )
        return int(result.scalar_one()) + 1

    async def create(
        self,
        *,
        chat_id: UUID,
        sequence_number: int,
        role: str,
        content: str,
        token_count: int | None = None,
    ) -> Message:
        message = Message(
            chat_id=chat_id,
            sequence_number=sequence_number,
            role=role,
            content=content,
            token_count=token_count,
        )
        self.session.add(message)
        await self.session.flush()
        return message

    async def touch_chat(self, *, chat_id: UUID) -> None:
        await self.session.execute(
            update(Chat).where(Chat.id == chat_id).values(updated_at=func.now()),
        )
