from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.api.deps import get_current_user, get_source_upload_service
from app.db.models.core import Profile, SourceFile
from app.schemas.source_upload import (
    SourceFileListRead,
    SourceFileRead,
    SourceMetadataResponse,
    SourceUploadResponse,
)
from app.services.source_upload_service import SourceFileListDetails, SourceUploadService

router = APIRouter(tags=["source-upload"])


def to_source_file_read(source: SourceFile) -> SourceFileRead:
    return SourceFileRead(
        id=source.id,
        filename=source.file_name,
        localPath=source.file_path_local,
        serverPath=source.file_path_server,
        sizeBytes=source.file_size,
        status=source.file_status,
        uploadedAt=source.upload_time,
    )


def to_file_list_read(details: SourceFileListDetails) -> SourceFileListRead:
    return SourceFileListRead(
        id=details.file_list.id,
        loraId=details.file_list.lora_id,
        uploadTime=details.file_list.upload_time,
        fileCount=details.file_list.file_count,
        files=[to_source_file_read(source) for source in details.files],
    )


@router.post("/source/upload", response_model=SourceUploadResponse)
async def upload_source_file(
    current_user: Annotated[Profile, Depends(get_current_user)],
    source_upload_service: Annotated[SourceUploadService, Depends(get_source_upload_service)],
    lora_id: Annotated[UUID, Form(alias="loraId")],
    file: Annotated[UploadFile, File()],
    local_path: Annotated[str | None, Form(alias="localPath")] = None,
) -> SourceUploadResponse:
    details = await source_upload_service.upload_source_file(
        user_id=current_user.id,
        lora_id=lora_id,
        upload=file,
        local_path=local_path,
    )
    return SourceUploadResponse(data=to_file_list_read(details))


@router.get("/source/metadata", response_model=SourceMetadataResponse)
async def get_source_metadata(
    current_user: Annotated[Profile, Depends(get_current_user)],
    source_upload_service: Annotated[SourceUploadService, Depends(get_source_upload_service)],
    lora_id: Annotated[UUID, Query(alias="loraId")],
) -> SourceMetadataResponse:
    details = await source_upload_service.get_source_metadata(
        user_id=current_user.id,
        lora_id=lora_id,
    )
    return SourceMetadataResponse(
        data=to_file_list_read(details) if details is not None else None,
    )
