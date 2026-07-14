from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BaseModelRead(BaseModel):
    id: UUID
    name: str
    providerModelId: str | None = None
    maxContext: int | None = None
    maxOutput: int | None = None
    status: str


class BaseModelListResponse(BaseModel):
    data: list[BaseModelRead]


class SourceMetadata(BaseModel):
    filename: str = Field(min_length=1)
    sizeBytes: int | None = Field(default=None, ge=0)
    fingerprint: str | None = None
    contentType: str | None = None


class CreateStyleInitialVersion(BaseModel):
    baseModelId: UUID
    displayVersion: str | None = Field(default=None, min_length=1)
    shortDescription: str | None = None
    sourcesMetadata: list[SourceMetadata] = Field(default_factory=list)
    constraints: str | None = None
    remarks: str | None = None


class CreateStyleRequest(BaseModel):
    name: str = Field(min_length=1)
    initialVersion: CreateStyleInitialVersion | None = None

    # Compatibility with the current style form shape.
    baseModelId: UUID | None = None
    displayVersion: str | None = Field(default=None, min_length=1)
    shortDescription: str | None = None
    sourcesMetadata: list[SourceMetadata] = Field(default_factory=list)
    constraints: str | None = None
    remarks: str | None = None


class CreateStyleVersionRequest(BaseModel):
    baseModelId: UUID
    basedOnVersionId: UUID | None = None
    displayVersion: str | None = Field(default=None, min_length=1)
    shortDescription: str | None = None
    sourcesMetadata: list[SourceMetadata] = Field(default_factory=list)
    constraints: str | None = None
    remarks: str | None = None


class StyleSummaryRead(BaseModel):
    id: UUID
    name: str
    activeVersionId: UUID | None = None
    sidebarStatus: str
    lastActivityAt: datetime
    versionCount: int


class StyleListResponse(BaseModel):
    data: list[StyleSummaryRead]


class StyleRead(BaseModel):
    id: UUID
    name: str
    activeVersionId: UUID | None = None
    createdAt: datetime
    updatedAt: datetime


class SourceRead(BaseModel):
    id: UUID
    filename: str
    uploadedAt: datetime
    sizeBytes: int | None = None


class StyleVersionRead(BaseModel):
    id: UUID
    styleProfileId: UUID
    displayVersion: str
    shortDescription: str | None = None
    baseModelId: UUID
    basedOnVersionId: UUID | None = None
    status: str
    sources: list[SourceRead] = Field(default_factory=list)
    remarks: str | None = None
    constraints: str | None = None
    createdAt: datetime
    updatedAt: datetime
    trainingJobId: UUID | None = None


class StyleVersionListResponse(BaseModel):
    data: list[StyleVersionRead]


class CreateStyleResult(BaseModel):
    style: StyleRead
    version: StyleVersionRead


class CreateStyleResponse(BaseModel):
    data: CreateStyleResult


class StyleVersionResponse(BaseModel):
    data: StyleVersionRead


class ActivateStyleVersionRead(BaseModel):
    styleId: UUID
    activeVersionId: UUID


class ActivateStyleVersionResponse(BaseModel):
    data: ActivateStyleVersionRead


class CancelTrainingJobRead(BaseModel):
    jobId: UUID
    status: str


class CancelTrainingJobResponse(BaseModel):
    data: CancelTrainingJobRead


class SubmitTrainingJobRequest(BaseModel):
    sourceUploadBatchId: UUID | None = None


class SubmitTrainingJobRead(BaseModel):
    jobId: UUID
    status: str
    datasetS3Uri: str
    adapterOutputPrefix: str


class SubmitTrainingJobResponse(BaseModel):
    data: SubmitTrainingJobRead


class TrainingStatusCallbackRequest(BaseModel):
    status: Literal["running", "succeeded", "failed", "canceled"]
    instanceId: str | None = None
    progressPct: float | None = Field(default=None, ge=0, le=100)
    adapterS3Uri: str | None = None
    trainingLogPath: str | None = None
    metricsS3Uri: str | None = None
    errorMessage: str | None = None


class TrainingStatusCallbackRead(BaseModel):
    jobId: UUID
    status: str
    accepted: bool


class TrainingStatusCallbackResponse(BaseModel):
    data: TrainingStatusCallbackRead


class DeleteResponse(BaseModel):
    ok: bool = True


class StyleListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
