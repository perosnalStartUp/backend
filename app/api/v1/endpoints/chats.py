from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user, get_workspace_service
from app.db.models.core import Chat, Profile
from app.schemas.workspace import (
    ChatListResponse,
    ChatRead,
    ChatResponse,
    CreateChatRequest,
    PageInfo,
)
from app.services.workspace_service import WorkspaceService

router = APIRouter(tags=["chats"])


def to_chat_read(chat: Chat) -> ChatRead:
    return ChatRead(
        id=chat.id,
        projectId=chat.workspace_id,
        title=chat.title,
        modelId=chat.model_id,
        loraId=chat.lora_id,
        createdAt=chat.created_at,
        updatedAt=chat.updated_at,
    )


@router.get("/chats", response_model=ChatListResponse)
async def list_chats(
    current_user: Annotated[Profile, Depends(get_current_user)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
    project_id: Annotated[UUID | None, Query(alias="projectId")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> ChatListResponse:
    """List the current user's chats, optionally scoped to one project.

    Integration note: ``cursor`` is reserved by the API contract but is not
    consumed yet.  Add keyset pagination in ``ChatRepository.list_by_user``
    using the existing ``updated_at DESC, created_at DESC`` order, then encode
    and return the last row as ``pageInfo.nextCursor``.
    """
    _ = cursor
    chats = await workspace_service.list_chats(
        user_id=current_user.id,
        project_id=project_id,
        limit=limit,
    )
    return ChatListResponse(
        data=[to_chat_read(chat) for chat in chats],
        pageInfo=PageInfo(nextCursor=None),
    )


@router.post("/chats", response_model=ChatResponse)
async def create_chat(
    payload: CreateChatRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
) -> ChatResponse:
    chat = await workspace_service.create_chat(
        user_id=current_user.id,
        project_id=payload.projectId,
        title=payload.title,
        model_id=payload.modelId,
        lora_id=payload.loraId,
    )
    return ChatResponse(data=to_chat_read(chat))
