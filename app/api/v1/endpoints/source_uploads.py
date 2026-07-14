from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.api.deps import get_current_user, get_source_upload_service
from app.db.models.core import Profile, SourceFile
from app.schemas.source_upload import (
    CompletedSourceFileRead,
    SourceFileListRead,
    SourceFileRead,
    SourceMetadataResponse,
    SourcePresignedFileRead,
    SourcePresignRequest,
    SourcePresignResponse,
    SourcePresignResult,
    SourceUploadCompleteRequest,
    SourceUploadCompleteResponse,
    SourceUploadCompleteResult,
    SourceUploadResponse,
)
from app.services.source_upload_service import (
    SourceFileListDetails,
    SourcePresignDetails,
    SourceUploadCompletionDetails,
    SourceUploadService,
)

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


def to_presign_response(details: SourcePresignDetails) -> SourcePresignResponse:
    return SourcePresignResponse(
        data=SourcePresignResult(
            datasetId=details.dataset_id,
            files=[
                SourcePresignedFileRead(
                    sourceId=file.source_id,
                    objectKey=file.object_key,
                    uploadUrl=file.upload_url,
                    headers=file.headers,
                )
                for file in details.files
            ],
        ),
    )


def to_complete_response(
    details: SourceUploadCompletionDetails,
) -> SourceUploadCompleteResponse:
    return SourceUploadCompleteResponse(
        data=SourceUploadCompleteResult(
            datasetId=details.dataset_id,
            sourceFileListId=details.source_file_list_id,
            datasetS3Uri=details.dataset_s3_uri,
            files=[
                CompletedSourceFileRead(
                    id=file.source_id,
                    filename=file.filename,
                    objectKey=file.object_key,
                    uploadedAt=file.uploaded_at,
                    sizeBytes=file.size_bytes,
                )
                for file in details.files
            ],
        ),
    )


@router.post("/source-files/presign", response_model=SourcePresignResponse)
async def presign_source_files(
    payload: SourcePresignRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    source_upload_service: Annotated[SourceUploadService, Depends(get_source_upload_service)],
) -> SourcePresignResponse:
    details = await source_upload_service.presign_source_files(
        user_id=current_user.id,
        payload=payload.files,
    )
    return to_presign_response(details)


@router.post("/source-files/complete", response_model=SourceUploadCompleteResponse)
async def complete_source_upload(
    payload: SourceUploadCompleteRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    source_upload_service: Annotated[SourceUploadService, Depends(get_source_upload_service)],
) -> SourceUploadCompleteResponse:
    details = await source_upload_service.complete_source_upload(
        user_id=current_user.id,
        payload=payload,
    )
    return to_complete_response(details)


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
