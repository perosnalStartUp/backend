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


class SourcePresignFileRequest(BaseModel):
    filename: str = Field(min_length=1)
    sizeBytes: int | None = Field(default=None, ge=0)
    contentType: str | None = None
    sha256: str | None = None


class SourcePresignRequest(BaseModel):
    files: list[SourcePresignFileRequest] = Field(min_length=1)


class SourcePresignedFileRead(BaseModel):
    sourceId: UUID
    objectKey: str
    uploadUrl: str
    headers: dict[str, str] = Field(default_factory=dict)


class SourcePresignResult(BaseModel):
    datasetId: UUID
    files: list[SourcePresignedFileRead]


class SourcePresignResponse(BaseModel):
    data: SourcePresignResult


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
