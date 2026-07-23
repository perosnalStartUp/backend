from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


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


class SourceUploadCompleteRequest(BaseModel):
    sourceIds: list[UUID] = Field(min_length=1)
    loraId: UUID


class CompletedSourceFileRead(BaseModel):
    id: UUID
    filename: str
    objectKey: str
    uploadedAt: datetime
    sizeBytes: int | None = None


class SourceUploadCompleteResult(BaseModel):
    datasetId: UUID
    sourceFileListId: UUID
    datasetS3Uri: str
    files: list[CompletedSourceFileRead]


class SourceUploadCompleteResponse(BaseModel):
    data: SourceUploadCompleteResult
