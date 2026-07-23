from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user, get_workspace_service
from app.db.models.core import Message, Profile
from app.schemas.workspace import (
    GenerateChatRequest,
    MessageListResponse,
    MessageRead,
    MessageResponse,
)
from app.services.workspace_service import WorkspaceService

router = APIRouter(tags=["messages"])


def to_message_read(message: Message) -> MessageRead:
    return MessageRead(
        id=str(message.id),
        chatId=message.chat_id,
        sequenceNumber=message.sequence_number,
        role=message.role,
        content=message.content,
        tokenCount=message.token_count,
        createdAt=message.created_at,
    )


@router.get("/chats/{chat_id}/messages", response_model=MessageListResponse)
async def list_messages(
    chat_id: UUID,
    current_user: Annotated[Profile, Depends(get_current_user)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
    after_sequence: Annotated[int | None, Query(alias="afterSequence", ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> MessageListResponse:
    """Read persisted chat history; ``afterSequence`` supports incremental polling."""
    messages = await workspace_service.list_messages(
        user_id=current_user.id,
        chat_id=chat_id,
        after_sequence=after_sequence,
        limit=limit,
    )
    last_sequence = messages[-1].sequence_number if messages else after_sequence
    return MessageListResponse(
        data=[to_message_read(message) for message in messages],
        nextAfterSequence=last_sequence,
    )


@router.post("/chats/{chat_id}/generate", response_model=MessageResponse)
async def generate_chat_response(
    chat_id: UUID,
    payload: GenerateChatRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
) -> MessageResponse:
    """Generate one assistant message through the chat's configured LoRA and vLLM.

    ``WorkspaceService`` loads PostgreSQL context, calls vLLM, and commits the
    user/assistant message pair only after inference succeeds.
    """
    message = await workspace_service.generate_chat_response(
        user_id=current_user.id,
        chat_id=chat_id,
        content=payload.content,
    )
    return MessageResponse(data=to_message_read(message))
