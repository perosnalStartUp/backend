from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.errors import AppError
from app.db.models.core import Lora, Model, SourceFile, TrainingJob, VoiceLoraSet
from app.repositories.styles import StyleRepository, StyleSummaryRow
from app.schemas.style import CreateStyleRequest, CreateStyleVersionRequest, SourceMetadata


@dataclass(frozen=True)
class StyleVersionDetails:
    lora: Lora
    sources: list[SourceFile]
    training_job: TrainingJob | None


@dataclass(frozen=True)
class CreatedStyle:
    style: VoiceLoraSet
    version: StyleVersionDetails


class StyleService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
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
        sources = initial.sourcesMetadata if initial is not None else payload.sourcesMetadata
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
            )
            source_rows = await self._create_source_rows(lora_id=lora.id, sources=sources)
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
            version=StyleVersionDetails(lora=lora, sources=source_rows, training_job=None),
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
            )
            sources = await self._create_source_rows(
                lora_id=lora.id,
                sources=payload.sourcesMetadata,
            )
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise AppError(
                "STYLE_VERSION_CONFLICT",
                "Style version could not be created.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        return StyleVersionDetails(lora=lora, sources=sources, training_job=None)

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
        style = await self._get_owned_style(user_id=user_id, style_id=style_id)
        await self._get_owned_version(user_id=user_id, style_id=style_id, version_id=version_id)
        if style.active_lora_id == version_id:
            raise AppError(
                "ACTIVE_STYLE_VERSION_CANNOT_BE_DELETED",
                "Active style version cannot be deleted.",
                status_code=status.HTTP_409_CONFLICT,
            )
        await self.styles.soft_delete_version(version_id)
        await self.db.commit()

    async def delete_style(self, *, user_id: UUID, style_id: UUID) -> None:
        await self._get_owned_style(user_id=user_id, style_id=style_id)
        await self.styles.soft_delete_style(style_id)
        await self.styles.soft_delete_versions_for_style(style_id)
        await self.db.commit()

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

    async def _create_source_rows(
        self,
        *,
        lora_id: UUID,
        sources: list[SourceMetadata],
    ) -> list[SourceFile]:
        normalized_sources = [
            (self._require_nonblank(source.filename, field_name="filename"), source.sizeBytes)
            for source in sources
        ]
        if not normalized_sources:
            return []
        return await self.styles.create_sources(lora_id=lora_id, sources=normalized_sources)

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
