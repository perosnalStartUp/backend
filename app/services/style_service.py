from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models.core import Lora, Model, SourceFile, TrainingJob, VoiceLoraSet
from app.repositories.styles import StyleRepository, StyleSummaryRow
from app.schemas.style import CreateStyleRequest, CreateStyleVersionRequest
from app.services.adapter_artifacts import validate_adapter_artifact_location
from app.services.aws_clients import ObjectStorageClient


@dataclass(frozen=True)
class StyleVersionDetails:
    lora: Lora
    sources: list[SourceFile]
    training_job: TrainingJob | None


@dataclass(frozen=True)
class CreatedStyle:
    style: VoiceLoraSet
    version: StyleVersionDetails


@dataclass(frozen=True)
class ArtifactCleanupSummary:
    attempted: int
    succeeded: int
    failed: int


class StyleService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings | None = None,
        storage: ObjectStorageClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.storage = storage
        self.styles = StyleRepository(db)

    async def list_base_models(self) -> list[Model]:
        return await self.styles.list_active_models()

    async def list_styles(self, *, user_id: UUID) -> list[StyleSummaryRow]:
        return await self.styles.list_style_summaries(user_id)

    async def create_style(self, *, user_id: UUID, payload: CreateStyleRequest) -> CreatedStyle:
        initial = payload.initialVersion
        base_model_id = initial.baseModelId if initial is not None else payload.baseModelId
        if base_model_id is None:
            raise AppError(
                "MODEL_REQUIRED",
                "baseModelId is required.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        display_version = (
            initial.displayVersion
            if initial is not None and initial.displayVersion is not None
            else payload.displayVersion
        )
        short_description = (
            initial.shortDescription if initial is not None else payload.shortDescription
        )
        constraints = initial.constraints if initial is not None else payload.constraints
        remarks = initial.remarks if initial is not None else payload.remarks
        normalized_name = self._require_nonblank(payload.name, field_name="name")
        base_model = await self._get_active_model(base_model_id)

        try:
            style = await self.styles.create_style(user_id=user_id, name=normalized_name)
            version_number = await self.styles.get_next_version_number(style.id)
            lora = await self.styles.create_lora(
                style_id=style.id,
                base_model=base_model,
                version_number=version_number,
                display_version=self._normalize_display_version(
                    display_version,
                    version_number=version_number,
                ),
                short_description=self._normalize_optional_text(short_description),
                based_on_lora_id=None,
                constraints=self._normalize_optional_text(constraints),
                remarks=self._normalize_optional_text(remarks),
            )
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise AppError(
                "STYLE_ALREADY_EXISTS",
                "A style with this name already exists.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        return CreatedStyle(
            style=style,
            version=StyleVersionDetails(lora=lora, sources=[], training_job=None),
        )

    async def list_versions(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
    ) -> list[StyleVersionDetails]:
        await self._get_owned_style(user_id=user_id, style_id=style_id)
        versions = await self.styles.list_versions(style_id)
        sources_by_lora = await self.styles.list_sources_by_lora_ids(
            [version.id for version in versions],
        )
        jobs_by_lora = await self.styles.get_training_job_by_lora_ids(
            [version.id for version in versions],
        )
        return [
            StyleVersionDetails(
                lora=version,
                sources=sources_by_lora.get(version.id, []),
                training_job=jobs_by_lora.get(version.id),
            )
            for version in versions
        ]

    async def create_version(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        payload: CreateStyleVersionRequest,
    ) -> StyleVersionDetails:
        await self._get_owned_style(user_id=user_id, style_id=style_id)
        if payload.basedOnVersionId is not None:
            await self._get_owned_version(
                user_id=user_id,
                style_id=style_id,
                version_id=payload.basedOnVersionId,
            )
        base_model = await self._get_active_model(payload.baseModelId)
        try:
            version_number = await self.styles.get_next_version_number(style_id)
            lora = await self.styles.create_lora(
                style_id=style_id,
                base_model=base_model,
                version_number=version_number,
                display_version=self._normalize_display_version(
                    payload.displayVersion,
                    version_number=version_number,
                ),
                short_description=self._normalize_optional_text(payload.shortDescription),
                based_on_lora_id=payload.basedOnVersionId,
                constraints=self._normalize_optional_text(payload.constraints),
                remarks=self._normalize_optional_text(payload.remarks),
            )
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise AppError(
                "STYLE_VERSION_CONFLICT",
                "Style version could not be created.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        return StyleVersionDetails(lora=lora, sources=[], training_job=None)

    async def activate_version(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        version_id: UUID,
    ) -> tuple[UUID, UUID]:
        lora = await self._get_owned_version(
            user_id=user_id,
            style_id=style_id,
            version_id=version_id,
        )
        if lora.lora_status != "succeeded":
            raise AppError(
                "STYLE_VERSION_NOT_READY",
                "Only succeeded style versions can be activated.",
                status_code=status.HTTP_409_CONFLICT,
            )
        await self.styles.set_active_lora(style_id=style_id, lora_id=version_id)
        await self.db.commit()
        return style_id, version_id

    async def delete_version(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        version_id: UUID,
    ) -> None:
        await self.drain_artifact_cleanup_outbox()
        style = await self._get_owned_style(user_id=user_id, style_id=style_id)
        lora = await self._get_owned_version(
            user_id=user_id,
            style_id=style_id,
            version_id=version_id,
        )
        if style.active_lora_id == version_id:
            raise AppError(
                "ACTIVE_STYLE_VERSION_CANNOT_BE_DELETED",
                "Active style version cannot be deleted.",
                status_code=status.HTTP_409_CONFLICT,
            )
        cleanup_ids = await self._enqueue_artifact_cleanups(
            user_id=user_id,
            loras=[lora],
        )
        await self.styles.soft_delete_version(version_id)
        await self.db.commit()
        await self.drain_artifact_cleanup_outbox(cleanup_ids=cleanup_ids)

    async def delete_style(self, *, user_id: UUID, style_id: UUID) -> None:
        await self.drain_artifact_cleanup_outbox()
        await self._get_owned_style(user_id=user_id, style_id=style_id)
        versions = await self.styles.list_versions(style_id)
        cleanup_ids = await self._enqueue_artifact_cleanups(
            user_id=user_id,
            loras=versions,
        )
        await self.styles.soft_delete_style(style_id)
        await self.styles.soft_delete_versions_for_style(style_id)
        await self.db.commit()
        await self.drain_artifact_cleanup_outbox(cleanup_ids=cleanup_ids)

    async def drain_artifact_cleanup_outbox(
        self,
        *,
        limit: int = 100,
        cleanup_ids: list[UUID] | None = None,
    ) -> ArtifactCleanupSummary:
        cleanups = await self.styles.list_pending_artifact_cleanups(
            limit=limit,
            cleanup_ids=cleanup_ids,
        )
        succeeded = 0
        failed = 0
        for cleanup in cleanups:
            try:
                if self.storage is None:
                    raise RuntimeError("AWS object storage client is not configured")
                configured_bucket = self._require_artifact_bucket()
                if cleanup.bucket_name != configured_bucket:
                    raise RuntimeError("Artifact cleanup bucket no longer matches configuration")
                await asyncio.to_thread(
                    self.storage.delete_prefix,
                    object_prefix=cleanup.object_prefix,
                )
            except Exception as exc:
                failed += 1
                await self.styles.mark_artifact_cleanup_failed(
                    cleanup_id=cleanup.id,
                    error=str(exc)[:1000],
                )
            else:
                succeeded += 1
                await self.styles.mark_artifact_cleanup_completed(
                    cleanup_id=cleanup.id,
                    completed_at=datetime.now(UTC),
                )
            await self.db.commit()
        return ArtifactCleanupSummary(
            attempted=len(cleanups),
            succeeded=succeeded,
            failed=failed,
        )

    async def cancel_training_job(self, *, user_id: UUID, job_id: UUID) -> TrainingJob:
        result = await self.styles.get_training_job_for_user(job_id=job_id, user_id=user_id)
        if result is None:
            raise AppError(
                "TRAINING_JOB_NOT_FOUND",
                "Training job was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        job, lora, _style = result
        if job.status not in {"queued", "running"}:
            raise AppError(
                "TRAINING_JOB_ALREADY_FINISHED",
                "Only queued or running training jobs can be canceled.",
                status_code=status.HTTP_409_CONFLICT,
            )
        await self.styles.cancel_training_job(job_id=job.id, lora_id=lora.id)
        await self.db.commit()
        job.status = "canceled"
        return job

    async def _get_active_model(self, model_id: UUID) -> Model:
        model = await self.styles.get_active_model(model_id)
        if model is None:
            raise AppError(
                "MODEL_NOT_AVAILABLE",
                "Model is not available.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return model

    async def _get_owned_style(self, *, user_id: UUID, style_id: UUID) -> VoiceLoraSet:
        style = await self.styles.get_style_for_user(style_id=style_id, user_id=user_id)
        if style is None:
            raise AppError(
                "STYLE_NOT_FOUND",
                "Style was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return style

    async def _get_owned_version(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        version_id: UUID,
    ) -> Lora:
        await self._get_owned_style(user_id=user_id, style_id=style_id)
        lora = await self.styles.get_version_for_style(
            style_id=style_id,
            version_id=version_id,
        )
        if lora is None:
            raise AppError(
                "STYLE_VERSION_NOT_FOUND",
                "Style version was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return lora

    async def _enqueue_artifact_cleanups(
        self,
        *,
        user_id: UUID,
        loras: list[Lora],
    ) -> list[UUID]:
        artifact_loras = [lora for lora in loras if lora.save_path is not None]
        if not artifact_loras:
            return []
        bucket = self._require_artifact_bucket()
        jobs_by_lora = await self.styles.get_training_job_by_lora_ids(
            [lora.id for lora in artifact_loras],
        )
        cleanup_ids: list[UUID] = []
        for lora in artifact_loras:
            job = jobs_by_lora.get(lora.id)
            if job is None:
                raise AppError(
                    "ADAPTER_ARTIFACT_JOB_MISSING",
                    "Adapter cleanup requires its originating training job.",
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
            location = validate_adapter_artifact_location(
                uri=lora.save_path,
                artifact_version=lora.artifact_version,
                artifact_sha256=lora.artifact_sha256,
                expected_bucket=bucket,
                user_id=user_id,
                job_id=job.id,
            )
            cleanup = await self.styles.upsert_artifact_cleanup(
                lora_id=lora.id,
                bucket_name=location.bucket,
                object_prefix=location.object_prefix,
            )
            cleanup_ids.append(cleanup.id)
        return cleanup_ids

    def _require_artifact_bucket(self) -> str:
        bucket = self.settings.effective_s3_bucket if self.settings is not None else None
        if bucket is None or not bucket.strip():
            raise AppError(
                "AWS_S3_BUCKET_NOT_CONFIGURED",
                "AWS S3 bucket is not configured for adapter cleanup.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return bucket

    @staticmethod
    def _normalize_display_version(value: str | None, *, version_number: int) -> str:
        if value is None:
            return f"V{version_number}"
        normalized = value.strip()
        if not normalized:
            return f"V{version_number}"
        return normalized

    @staticmethod
    def _require_nonblank(value: str, *, field_name: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise AppError(
                "VALIDATION_ERROR",
                f"{field_name} must not be blank.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return normalized

    @staticmethod
    def _normalize_optional_text(value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None
