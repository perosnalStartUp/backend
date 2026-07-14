from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class SourceFileRead(BaseModel):
    id: UUID
    filename: str
    localPath: str | None = None
    serverPath: str | None = None
    sizeBytes: int | None = None
    status: str
    uploadedAt: datetime


class SourceFileListRead(BaseModel):
    id: UUID
    loraId: UUID
    uploadTime: datetime
    fileCount: int
    files: list[SourceFileRead]


class SourceMetadataResponse(BaseModel):
    data: SourceFileListRead | None


class SourceUploadResponse(BaseModel):
    data: SourceFileListRead
