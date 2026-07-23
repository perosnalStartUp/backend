from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header

from app.api.deps import get_current_user, get_style_service, get_training_service
from app.db.models.core import Model, Profile, SourceFile, VoiceLoraSet
from app.repositories.styles import StyleSummaryRow
from app.schemas.style import (
    ActivateStyleVersionRead,
    ActivateStyleVersionResponse,
    BaseModelListResponse,
    BaseModelRead,
    CancelTrainingJobRead,
    CancelTrainingJobResponse,
    CreateStyleRequest,
    CreateStyleResponse,
    CreateStyleResult,
    CreateStyleVersionRequest,
    DeleteResponse,
    SourceRead,
    StyleListResponse,
    StyleRead,
    StyleSummaryRead,
    StyleVersionListResponse,
    StyleVersionRead,
    StyleVersionResponse,
    SubmitTrainingJobRead,
    SubmitTrainingJobRequest,
    SubmitTrainingJobResponse,
    TrainingStatusCallbackRead,
    TrainingStatusCallbackRequest,
    TrainingStatusCallbackResponse,
)
from app.services.style_service import CreatedStyle, StyleService, StyleVersionDetails
from app.services.training_service import TrainingService

router = APIRouter(tags=["styles"])


def to_base_model_read(model: Model) -> BaseModelRead:
    return BaseModelRead(
        id=model.id,
        name=model.model_name,
        providerModelId=model.provider_model_id,
        maxContext=model.max_content,
        maxOutput=model.max_output,
        status=model.model_status,
    )


def to_style_summary_read(row: StyleSummaryRow) -> StyleSummaryRead:
    return StyleSummaryRead(
        id=row.style.id,
        name=row.style.set_name,
        activeVersionId=row.style.active_lora_id,
        sidebarStatus=row.sidebar_status,
        lastActivityAt=row.last_activity_at,
        versionCount=row.version_count,
    )


def to_style_read(style: VoiceLoraSet) -> StyleRead:
    return StyleRead(
        id=style.id,
        name=style.set_name,
        activeVersionId=style.active_lora_id,
        createdAt=style.created_at,
        updatedAt=style.updated_at,
    )


def to_source_read(source: SourceFile) -> SourceRead:
    return SourceRead(
        id=source.id,
        filename=source.file_name,
        uploadedAt=source.upload_time,
        sizeBytes=source.file_size,
    )


def to_version_read(details: StyleVersionDetails) -> StyleVersionRead:
    return StyleVersionRead(
        id=details.lora.id,
        styleProfileId=details.lora.set_id,
        displayVersion=details.lora.display_version,
        shortDescription=details.lora.description,
        baseModelId=details.lora.base_model_id,
        basedOnVersionId=details.lora.based_on_lora_id,
        status=details.lora.lora_status,
        sources=[to_source_read(source) for source in details.sources],
        remarks=details.lora.remarks,
        constraints=details.lora.constraints,
        createdAt=details.lora.created_at,
        updatedAt=details.lora.updated_at,
        trainingJobId=details.training_job.id if details.training_job is not None else None,
    )


def to_create_style_response(created: CreatedStyle) -> CreateStyleResponse:
    return CreateStyleResponse(
        data=CreateStyleResult(
            style=to_style_read(created.style),
            version=to_version_read(created.version),
        ),
    )


@router.get("/base-models", response_model=BaseModelListResponse)
async def list_base_models(
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> BaseModelListResponse:
    _ = current_user
    models = await style_service.list_base_models()
    return BaseModelListResponse(data=[to_base_model_read(model) for model in models])


@router.get("/styles", response_model=StyleListResponse)
async def list_styles(
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> StyleListResponse:
    styles = await style_service.list_styles(user_id=current_user.id)
    return StyleListResponse(data=[to_style_summary_read(style) for style in styles])


@router.post("/styles", response_model=CreateStyleResponse)
async def create_style(
    payload: CreateStyleRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> CreateStyleResponse:
    created = await style_service.create_style(user_id=current_user.id, payload=payload)
    return to_create_style_response(created)


@router.delete("/styles/{style_id}", response_model=DeleteResponse)
async def delete_style(
    style_id: UUID,
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> DeleteResponse:
    await style_service.delete_style(user_id=current_user.id, style_id=style_id)
    return DeleteResponse()


@router.get("/styles/{style_id}/versions", response_model=StyleVersionListResponse)
async def list_style_versions(
    style_id: UUID,
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> StyleVersionListResponse:
    versions = await style_service.list_versions(user_id=current_user.id, style_id=style_id)
    return StyleVersionListResponse(data=[to_version_read(version) for version in versions])


@router.post("/styles/{style_id}/versions", response_model=StyleVersionResponse)
async def create_style_version(
    style_id: UUID,
    payload: CreateStyleVersionRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> StyleVersionResponse:
    version = await style_service.create_version(
        user_id=current_user.id,
        style_id=style_id,
        payload=payload,
    )
    return StyleVersionResponse(data=to_version_read(version))


@router.post(
    "/styles/{style_id}/versions/{version_id}/activate",
    response_model=ActivateStyleVersionResponse,
)
async def activate_style_version(
    style_id: UUID,
    version_id: UUID,
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> ActivateStyleVersionResponse:
    active_style_id, active_version_id = await style_service.activate_version(
        user_id=current_user.id,
        style_id=style_id,
        version_id=version_id,
    )
    return ActivateStyleVersionResponse(
        data=ActivateStyleVersionRead(
            styleId=active_style_id,
            activeVersionId=active_version_id,
        ),
    )


@router.delete("/styles/{style_id}/versions/{version_id}", response_model=DeleteResponse)
async def delete_style_version(
    style_id: UUID,
    version_id: UUID,
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> DeleteResponse:
    await style_service.delete_version(
        user_id=current_user.id,
        style_id=style_id,
        version_id=version_id,
    )
    return DeleteResponse()


@router.post("/training-jobs/{job_id}/cancel", response_model=CancelTrainingJobResponse)
async def cancel_training_job(
    job_id: UUID,
    current_user: Annotated[Profile, Depends(get_current_user)],
    style_service: Annotated[StyleService, Depends(get_style_service)],
) -> CancelTrainingJobResponse:
    """Record a cooperative cancellation request in PostgreSQL.

    This endpoint deliberately does not connect to a GPU instance.  Future
    worker integration must consume cancellation by polling a dedicated job
    control endpoint or by subscribing to a cancellation queue, then post the
    final ``canceled`` status to the internal callback below.
    """
    job = await style_service.cancel_training_job(user_id=current_user.id, job_id=job_id)
    return CancelTrainingJobResponse(
        data=CancelTrainingJobRead(jobId=job.id, status=job.status),
    )


@router.post(
    "/styles/{style_id}/versions/{version_id}/training-jobs",
    response_model=SubmitTrainingJobResponse,
)
async def submit_training_job(
    style_id: UUID,
    version_id: UUID,
    payload: SubmitTrainingJobRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    training_service: Annotated[TrainingService, Depends(get_training_service)],
) -> SubmitTrainingJobResponse:
    """Persist a training job and publish its worker contract to AWS SQS.

    The SQS message contains source S3 object keys, output/log/checkpoint
    prefixes, model/LoRA identifiers, and the callback path.  An outbox row is
    committed before publish so retrying this same API can safely retry a
    failed queue send.
    """
    submitted = await training_service.submit_training_job(
        user_id=current_user.id,
        style_id=style_id,
        version_id=version_id,
        payload=payload,
    )
    return SubmitTrainingJobResponse(
        data=SubmitTrainingJobRead(
            jobId=submitted.job.id,
            status=submitted.job.status,
            datasetS3Uri=submitted.dataset_s3_uri,
            adapterOutputPrefix=submitted.adapter_output_prefix,
        ),
    )


@router.post(
    "/internal/training-jobs/{job_id}/status",
    response_model=TrainingStatusCallbackResponse,
)
async def training_status_callback(
    job_id: UUID,
    payload: TrainingStatusCallbackRequest,
    training_service: Annotated[TrainingService, Depends(get_training_service)],
    callback_token: Annotated[
        str | None,
        Header(alias="X-Training-Callback-Token"),
    ] = None,
) -> TrainingStatusCallbackResponse:
    """Accept authenticated running/terminal status updates from the GPU worker.

    Workers authenticate with ``X-Training-Callback-Token``.  A successful
    callback records the adapter S3 URI; every terminal callback deletes the
    temporary source objects while retaining their PostgreSQL metadata.
    """
    accepted = await training_service.accept_status_callback(
        job_id=job_id,
        callback_token=callback_token,
        payload=payload,
    )
    return TrainingStatusCallbackResponse(
        data=TrainingStatusCallbackRead(
            jobId=accepted.job_id,
            status=accepted.status,
            accepted=accepted.accepted,
        ),
    )
