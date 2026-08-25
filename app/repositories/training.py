from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import (
    Lora,
    SourceFile,
    SourceFileList,
    SourceUploadFile,
    TrainingJob,
    TrainingOutbox,
    VoiceLoraSet,
)


class TrainingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned_version(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        version_id: UUID,
    ) -> tuple[Lora, VoiceLoraSet] | None:
        result = await self.session.execute(
            select(Lora, VoiceLoraSet)
            .join(VoiceLoraSet, VoiceLoraSet.id == Lora.set_id)
            .where(
                VoiceLoraSet.user_id == user_id,
                VoiceLoraSet.id == style_id,
                VoiceLoraSet.set_status != "deleted",
                Lora.id == version_id,
                Lora.lora_status != "deleted",
            ),
        )
        row = result.one_or_none()
        if row is None:
            return None
        return row[0], row[1]

    async def get_training_job_for_lora(self, *, lora_id: UUID) -> TrainingJob | None:
        result = await self.session.execute(
            select(TrainingJob).where(TrainingJob.lora_id == lora_id).with_for_update(),
        )
        return result.scalar_one_or_none()

    async def get_outbox_for_job(self, *, job_id: UUID) -> TrainingOutbox | None:
        result = await self.session.execute(
            select(TrainingOutbox).where(TrainingOutbox.job_id == job_id),
        )
        return result.scalar_one_or_none()

    async def upsert_outbox(
        self,
        *,
        job_id: UUID,
        message_body: dict[str, object],
    ) -> TrainingOutbox:
        outbox = await self.get_outbox_for_job(job_id=job_id)
        if outbox is None:
            outbox = TrainingOutbox(job_id=job_id, message_body=message_body)
            self.session.add(outbox)
        else:
            outbox.message_body = message_body
            outbox.published_at = None
            outbox.last_error = None
        await self.session.flush()
        return outbox

    async def mark_outbox_published(
        self,
        *,
        outbox_id: UUID,
        published_at: datetime,
    ) -> None:
        await self.session.execute(
            update(TrainingOutbox)
            .where(TrainingOutbox.id == outbox_id)
            .values(
                published_at=published_at,
                attempt_count=TrainingOutbox.attempt_count + 1,
                last_error=None,
            ),
        )

    async def mark_outbox_failed(self, *, outbox_id: UUID, error: str) -> None:
        await self.session.execute(
            update(TrainingOutbox)
            .where(TrainingOutbox.id == outbox_id)
            .values(
                attempt_count=TrainingOutbox.attempt_count + 1,
                last_error=error,
            ),
        )

    async def get_training_job(
        self,
        *,
        job_id: UUID,
    ) -> tuple[TrainingJob, Lora, VoiceLoraSet] | None:
        result = await self.session.execute(
            select(TrainingJob, Lora, VoiceLoraSet)
            .join(Lora, Lora.id == TrainingJob.lora_id)
            .join(VoiceLoraSet, VoiceLoraSet.id == Lora.set_id)
            .where(TrainingJob.id == job_id),
        )
        row = result.one_or_none()
        if row is None:
            return None
        return row[0], row[1], row[2]

    async def list_source_files_for_lora(self, *, lora_id: UUID) -> list[SourceFile]:
        result = await self.session.execute(
            select(SourceFile)
            .join(SourceFileList, SourceFileList.id == SourceFile.file_list_id)
            .where(
                SourceFileList.lora_id == lora_id,
                SourceFile.file_status == "uploaded",
            )
            .order_by(SourceFile.upload_time, SourceFile.file_name),
        )
        return list(result.scalars().all())

    async def list_uploaded_source_object_keys_for_lora(self, *, lora_id: UUID) -> list[str]:
        result = await self.session.execute(
            select(SourceFile.file_path_server)
            .join(SourceFileList, SourceFileList.id == SourceFile.file_list_id)
            .where(
                SourceFileList.lora_id == lora_id,
                SourceFile.file_status == "uploaded",
                SourceFile.file_path_server.is_not(None),
            )
        )
        return [
            object_key
            for object_key in result.scalars().all()
            if object_key is not None and self._is_temporary_source_object_key(object_key)
        ]

    @staticmethod
    def _is_temporary_source_object_key(object_key: str) -> bool:
        parts = object_key.split("/")
        return len(parts) == 6 and parts[0] == "datasets" and parts[3] == "source" and all(parts)

    async def mark_source_objects_deleted(
        self,
        *,
        lora_id: UUID,
        object_keys: list[str],
        deleted_at: datetime,
    ) -> None:
        if not object_keys:
            return
        await self.session.execute(
            update(SourceFile)
            .where(
                SourceFile.file_list_id.in_(
                    select(SourceFileList.id).where(SourceFileList.lora_id == lora_id),
                ),
                SourceFile.file_path_server.in_(object_keys),
            )
            .values(file_status="deleted", deleted_at=deleted_at),
        )
        await self.session.execute(
            update(SourceUploadFile)
            .where(SourceUploadFile.object_key.in_(object_keys))
            .values(file_status="deleted"),
        )

    async def create_training_job(
        self,
        *,
        job_id: UUID,
        lora_id: UUID,
        model_id: UUID,
        status: str,
        queued_at: datetime,
        dataset_s3_uri: str,
        adapter_s3_uri: str,
        checkpoint_prefix: str,
        training_log_path: str,
    ) -> TrainingJob:
        job = TrainingJob(
            id=job_id,
            lora_id=lora_id,
            model_id=model_id,
            status=status,
            queued_at=queued_at,
            dataset_s3_uri=dataset_s3_uri,
            adapter_s3_uri=adapter_s3_uri,
            checkpoint_prefix=checkpoint_prefix,
            training_log_path=training_log_path,
        )
        self.session.add(job)
        await self.session.flush()
        return job

    async def set_job_queued(
        self,
        *,
        job_id: UUID,
        lora_id: UUID,
        queued_at: datetime,
        dataset_s3_uri: str,
        adapter_s3_uri: str,
        checkpoint_prefix: str,
        training_log_path: str,
    ) -> None:
        await self.session.execute(
            update(TrainingJob)
            .where(TrainingJob.id == job_id)
            .values(
                status="queued",
                queued_at=queued_at,
                started_at=None,
                last_heartbeat_at=None,
                ended_at=None,
                error_message=None,
                dataset_s3_uri=dataset_s3_uri,
                adapter_s3_uri=adapter_s3_uri,
                artifact_version=None,
                artifact_sha256=None,
                checkpoint_prefix=checkpoint_prefix,
                training_log_path=training_log_path,
            ),
        )
        await self.session.execute(
            update(Lora)
            .where(Lora.id == lora_id)
            .values(
                lora_status="queued",
                save_path=None,
                artifact_version=None,
                artifact_sha256=None,
            ),
        )

    async def set_lora_status(self, *, lora_id: UUID, status: str, save_path: str | None) -> None:
        values: dict[str, object] = {"lora_status": status}
        if save_path is not None:
            values["save_path"] = save_path
        await self.session.execute(update(Lora).where(Lora.id == lora_id).values(**values))

    async def apply_running_status(
        self,
        *,
        job_id: UUID,
        lora_id: UUID,
        now: datetime,
        instance_id: str | None,
        training_log_path: str | None,
        metrics_path: str | None,
    ) -> None:
        values: dict[str, object] = {
            "status": "running",
            "last_heartbeat_at": now,
        }
        if instance_id is not None:
            values["instance_id"] = instance_id
        if training_log_path is not None:
            values["training_log_path"] = training_log_path
        if metrics_path is not None:
            values["metrics_path"] = metrics_path
        values["started_at"] = now
        await self.session.execute(
            update(TrainingJob).where(TrainingJob.id == job_id).values(**values),
        )
        await self.set_lora_status(lora_id=lora_id, status="running", save_path=None)

    async def apply_terminal_status(
        self,
        *,
        job_id: UUID,
        lora_id: UUID,
        status: str,
        now: datetime,
        instance_id: str | None,
        adapter_s3_uri: str | None,
        artifact_version: str | None,
        artifact_sha256: str | None,
        training_log_path: str | None,
        metrics_path: str | None,
        error_message: str | None,
    ) -> None:
        values: dict[str, object] = {
            "status": status,
            "ended_at": now,
            "last_heartbeat_at": now,
        }
        if instance_id is not None:
            values["instance_id"] = instance_id
        if adapter_s3_uri is not None:
            values["adapter_s3_uri"] = adapter_s3_uri
        if artifact_version is not None:
            values["artifact_version"] = artifact_version
        if artifact_sha256 is not None:
            values["artifact_sha256"] = artifact_sha256
        if training_log_path is not None:
            values["training_log_path"] = training_log_path
        if metrics_path is not None:
            values["metrics_path"] = metrics_path
        if error_message is not None:
            values["error_message"] = error_message
        await self.session.execute(
            update(TrainingJob).where(TrainingJob.id == job_id).values(**values),
        )
        lora_values: dict[str, object] = {"lora_status": status}
        if status == "succeeded":
            lora_values.update(
                {
                    "save_path": adapter_s3_uri,
                    "artifact_version": artifact_version,
                    "artifact_sha256": artifact_sha256,
                },
            )
        await self.session.execute(
            update(Lora).where(Lora.id == lora_id).values(**lora_values),
        )
