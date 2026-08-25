from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, case, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import (
    ArtifactCleanupOutbox,
    Chat,
    Lora,
    Model,
    SourceFile,
    SourceFileList,
    TrainingJob,
    VoiceLoraSet,
)


@dataclass(frozen=True)
class StyleSummaryRow:
    style: VoiceLoraSet
    version_count: int
    sidebar_status: str
    last_activity_at: datetime


class StyleRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_active_models(self) -> list[Model]:
        result = await self.session.execute(
            select(Model)
            .where(Model.model_status == "active")
            .order_by(Model.model_name),
        )
        return list(result.scalars().all())

    async def get_active_model(self, model_id: UUID) -> Model | None:
        result = await self.session.execute(
            select(Model).where(Model.id == model_id, Model.model_status == "active"),
        )
        return result.scalar_one_or_none()

    async def list_style_summaries(self, user_id: UUID) -> list[StyleSummaryRow]:
        version_count = func.count(Lora.id).label("version_count")
        status_priority = func.coalesce(
            func.max(
                case(
                    (Lora.lora_status.in_(("queued", "running")), 4),
                    (Lora.lora_status == "created", 3),
                    (Lora.lora_status == "failed", 2),
                    (Lora.lora_status == "canceled", 1),
                    else_=0,
                ),
            ),
            0,
        ).label("status_priority")
        last_activity_at = func.coalesce(
            func.max(Lora.updated_at),
            VoiceLoraSet.updated_at,
        ).label("last_activity_at")
        result = await self.session.execute(
            select(VoiceLoraSet, version_count, status_priority, last_activity_at)
            .outerjoin(
                Lora,
                (Lora.set_id == VoiceLoraSet.id) & (Lora.lora_status != "deleted"),
            )
            .where(
                VoiceLoraSet.user_id == user_id,
                VoiceLoraSet.set_status != "deleted",
            )
            .group_by(VoiceLoraSet.id)
            .order_by(desc(last_activity_at), desc(VoiceLoraSet.created_at)),
        )
        status_by_priority = {
            4: "training",
            3: "created",
            2: "error",
            1: "canceled",
            0: "ready",
        }
        return [
            StyleSummaryRow(
                style=row[0],
                version_count=int(row[1] or 0),
                sidebar_status=status_by_priority.get(int(row[2] or 0), "ready"),
                last_activity_at=row[3],
            )
            for row in result.all()
        ]

    async def get_style_for_user(self, *, style_id: UUID, user_id: UUID) -> VoiceLoraSet | None:
        result = await self.session.execute(
            select(VoiceLoraSet).where(
                VoiceLoraSet.id == style_id,
                VoiceLoraSet.user_id == user_id,
                VoiceLoraSet.set_status != "deleted",
            ),
        )
        return result.scalar_one_or_none()

    async def create_style(self, *, user_id: UUID, name: str) -> VoiceLoraSet:
        style = VoiceLoraSet(user_id=user_id, set_name=name, set_status="active")
        self.session.add(style)
        await self.session.flush()
        return style

    async def get_next_version_number(self, style_id: UUID) -> int:
        result = await self.session.execute(
            select(func.coalesce(func.max(Lora.version), 0)).where(Lora.set_id == style_id),
        )
        return int(result.scalar_one()) + 1

    async def create_lora(
        self,
        *,
        style_id: UUID,
        base_model: Model,
        version_number: int,
        display_version: str,
        short_description: str | None,
        based_on_lora_id: UUID | None,
        constraints: str | None,
        remarks: str | None,
    ) -> Lora:
        lora = Lora(
            set_id=style_id,
            base_model_id=base_model.id,
            based_on_lora_id=based_on_lora_id,
            base_model_name=base_model.model_name,
            version=version_number,
            lora_name=display_version,
            display_version=display_version,
            lora_status="created",
            description=short_description,
            constraints=constraints,
            remarks=remarks,
        )
        self.session.add(lora)
        await self.session.flush()
        return lora

    async def create_sources(
        self,
        *,
        lora_id: UUID,
        sources: list[tuple[str, int | None]],
    ) -> list[SourceFile]:
        file_list = SourceFileList(lora_id=lora_id, file_count=len(sources))
        self.session.add(file_list)
        await self.session.flush()
        files: list[SourceFile] = []
        for filename, size_bytes in sources:
            source = SourceFile(
                file_list_id=file_list.id,
                file_name=filename,
                file_size=size_bytes,
                file_status="uploaded",
            )
            self.session.add(source)
            files.append(source)
        await self.session.flush()
        return files

    async def list_versions(self, style_id: UUID) -> list[Lora]:
        result = await self.session.execute(
            select(Lora)
            .where(Lora.set_id == style_id, Lora.lora_status != "deleted")
            .order_by(desc(Lora.version), desc(Lora.created_at)),
        )
        return list(result.scalars().all())

    async def get_version_for_style(self, *, style_id: UUID, version_id: UUID) -> Lora | None:
        result = await self.session.execute(
            select(Lora).where(
                Lora.id == version_id,
                Lora.set_id == style_id,
                Lora.lora_status != "deleted",
            ),
        )
        return result.scalar_one_or_none()

    async def list_sources_by_lora_ids(self, lora_ids: list[UUID]) -> dict[UUID, list[SourceFile]]:
        if not lora_ids:
            return {}
        result = await self.session.execute(
            select(SourceFileList.lora_id, SourceFile)
            .join(SourceFile, SourceFile.file_list_id == SourceFileList.id)
            .where(SourceFileList.lora_id.in_(lora_ids))
            .order_by(SourceFile.upload_time, SourceFile.file_name),
        )
        grouped: dict[UUID, list[SourceFile]] = {}
        for lora_id, source in result.all():
            grouped.setdefault(lora_id, []).append(source)
        return grouped

    async def get_training_job_by_lora_ids(self, lora_ids: list[UUID]) -> dict[UUID, TrainingJob]:
        if not lora_ids:
            return {}
        result = await self.session.execute(
            select(TrainingJob).where(TrainingJob.lora_id.in_(lora_ids)),
        )
        return {job.lora_id: job for job in result.scalars().all()}

    async def upsert_artifact_cleanup(
        self,
        *,
        lora_id: UUID,
        bucket_name: str,
        object_prefix: str,
    ) -> ArtifactCleanupOutbox:
        result = await self.session.execute(
            select(ArtifactCleanupOutbox).where(ArtifactCleanupOutbox.lora_id == lora_id),
        )
        cleanup = result.scalar_one_or_none()
        if cleanup is None:
            cleanup = ArtifactCleanupOutbox(
                lora_id=lora_id,
                bucket_name=bucket_name,
                object_prefix=object_prefix,
            )
            self.session.add(cleanup)
        else:
            cleanup.bucket_name = bucket_name
            cleanup.object_prefix = object_prefix
            cleanup.completed_at = None
            cleanup.last_error = None
        await self.session.flush()
        return cleanup

    async def list_pending_artifact_cleanups(
        self,
        *,
        limit: int,
        cleanup_ids: list[UUID] | None = None,
    ) -> list[ArtifactCleanupOutbox]:
        statement = (
            select(ArtifactCleanupOutbox)
            .where(ArtifactCleanupOutbox.completed_at.is_(None))
            .order_by(ArtifactCleanupOutbox.created_at, ArtifactCleanupOutbox.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        if cleanup_ids is not None:
            if not cleanup_ids:
                return []
            statement = statement.where(ArtifactCleanupOutbox.id.in_(cleanup_ids))
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def mark_artifact_cleanup_completed(
        self,
        *,
        cleanup_id: UUID,
        completed_at: datetime,
    ) -> None:
        await self.session.execute(
            update(ArtifactCleanupOutbox)
            .where(ArtifactCleanupOutbox.id == cleanup_id)
            .values(
                completed_at=completed_at,
                attempt_count=ArtifactCleanupOutbox.attempt_count + 1,
                last_error=None,
            ),
        )

    async def mark_artifact_cleanup_failed(self, *, cleanup_id: UUID, error: str) -> None:
        await self.session.execute(
            update(ArtifactCleanupOutbox)
            .where(ArtifactCleanupOutbox.id == cleanup_id)
            .values(
                attempt_count=ArtifactCleanupOutbox.attempt_count + 1,
                last_error=error,
            ),
        )

    async def set_active_lora(self, *, style_id: UUID, lora_id: UUID) -> None:
        await self.session.execute(
            update(VoiceLoraSet)
            .where(VoiceLoraSet.id == style_id)
            .values(active_lora_id=lora_id),
        )

    async def soft_delete_style(self, style_id: UUID) -> None:
        await self.session.execute(
            update(VoiceLoraSet)
            .where(VoiceLoraSet.id == style_id)
            .values(set_status="deleted", active_lora_id=None),
        )

    async def soft_delete_versions_for_style(self, style_id: UUID) -> None:
        await self.session.execute(
            update(Lora)
            .where(Lora.set_id == style_id, Lora.lora_status != "deleted")
            .values(lora_status="deleted"),
        )

    async def soft_delete_version(self, version_id: UUID) -> None:
        await self.session.execute(
            update(Lora).where(Lora.id == version_id).values(lora_status="deleted"),
        )

    async def clear_active_lora(self, *, style_id: UUID, lora_id: UUID) -> None:
        await self.session.execute(
            update(VoiceLoraSet)
            .where(VoiceLoraSet.id == style_id, VoiceLoraSet.active_lora_id == lora_id)
            .values(active_lora_id=None),
        )

    async def chat_count_for_loras(self, lora_ids: list[UUID]) -> int:
        if not lora_ids:
            return 0
        result = await self.session.execute(
            select(func.count(Chat.id)).where(Chat.lora_id.in_(lora_ids)),
        )
        return int(result.scalar_one())

    async def get_training_job_for_user(
        self,
        *,
        job_id: UUID,
        user_id: UUID,
    ) -> tuple[TrainingJob, Lora, VoiceLoraSet] | None:
        statement: Select[tuple[TrainingJob, Lora, VoiceLoraSet]] = (
            select(TrainingJob, Lora, VoiceLoraSet)
            .join(Lora, Lora.id == TrainingJob.lora_id)
            .join(VoiceLoraSet, VoiceLoraSet.id == Lora.set_id)
            .where(
                TrainingJob.id == job_id,
                VoiceLoraSet.user_id == user_id,
                VoiceLoraSet.set_status != "deleted",
            )
        )
        result = await self.session.execute(statement)
        row = result.one_or_none()
        if row is None:
            return None
        return row[0], row[1], row[2]

    async def cancel_training_job(self, *, job_id: UUID, lora_id: UUID) -> None:
        await self.session.execute(
            update(TrainingJob)
            .where(TrainingJob.id == job_id)
            .values(status="canceled", ended_at=func.now(), cancel_requested_at=func.now()),
        )
        await self.session.execute(
            update(Lora).where(Lora.id == lora_id).values(lora_status="canceled"),
        )
