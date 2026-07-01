from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProjectRead(BaseModel):
    id: UUID
    name: str
    description: str | None = None
    createdAt: datetime
    updatedAt: datetime


class ProjectListResponse(BaseModel):
    data: list[ProjectRead]


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=1)
    description: str | None = None


class ProjectResponse(BaseModel):
    data: ProjectRead


class ChatRead(BaseModel):
    id: UUID
    projectId: UUID
    title: str
    modelId: UUID
    loraId: UUID
    createdAt: datetime
    updatedAt: datetime


class PageInfo(BaseModel):
    nextCursor: str | None = None


class ChatListResponse(BaseModel):
    data: list[ChatRead]
    pageInfo: PageInfo = PageInfo()


class CreateChatRequest(BaseModel):
    projectId: UUID
    title: str = Field(min_length=1)
    modelId: UUID
    loraId: UUID


class ChatResponse(BaseModel):
    data: ChatRead


class MessageRead(BaseModel):
    id: str
    chatId: UUID
    sequenceNumber: int
    role: str
    content: str
    tokenCount: int | None = None
    createdAt: datetime


class MessageListResponse(BaseModel):
    data: list[MessageRead]
    nextAfterSequence: int | None = None


class GenerateChatRequest(BaseModel):
    content: str = Field(min_length=1)


class MessageResponse(BaseModel):
    data: MessageRead


class ProjectListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatListQuery(BaseModel):
    projectId: UUID | None = None
    limit: int = Field(default=50, ge=1, le=100)
    cursor: str | None = None
