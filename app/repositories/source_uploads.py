from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import (
    Lora,
    SourceFile,
    SourceFileList,
    SourceUploadBatch,
    SourceUploadFile,
    VoiceLoraSet,
)


class SourceUploadRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned_lora(
        self,
        *,
        lora_id: UUID,
        user_id: UUID,
        for_update: bool = False,
    ) -> Lora | None:
        statement = (
            select(Lora)
            .join(VoiceLoraSet, VoiceLoraSet.id == Lora.set_id)
            .where(
                Lora.id == lora_id,
                Lora.lora_status != "deleted",
                VoiceLoraSet.user_id == user_id,
                VoiceLoraSet.set_status != "deleted",
            )
        )
        if for_update:
            statement = statement.with_for_update(of=Lora)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def get_file_list(self, *, lora_id: UUID) -> SourceFileList | None:
        result = await self.session.execute(
            select(SourceFileList).where(SourceFileList.lora_id == lora_id),
        )
        return result.scalar_one_or_none()

    async def get_or_create_file_list(self, *, lora_id: UUID) -> SourceFileList:
        existing = await self.get_file_list(lora_id=lora_id)
        if existing is not None:
            return existing
        file_list = SourceFileList(lora_id=lora_id, file_count=0)
        self.session.add(file_list)
        await self.session.flush()
        return file_list

    async def create_source_file(
        self,
        *,
        source_id: UUID,
        file_list_id: UUID,
        filename: str,
        local_path: str | None,
        server_path: str,
        size_bytes: int,
        content_sha256: str | None = None,
    ) -> SourceFile:
        source = SourceFile(
            id=source_id,
            file_list_id=file_list_id,
            file_name=filename,
            file_path_local=local_path,
            file_path_server=server_path,
            file_size=size_bytes,
            content_sha256=content_sha256,
            file_status="uploaded",
        )
        self.session.add(source)
        await self.session.flush()
        return source

    async def get_uploaded_file_by_hash(
        self,
        *,
        file_list_id: UUID,
        content_sha256: str,
    ) -> SourceFile | None:
        result = await self.session.execute(
            select(SourceFile).where(
                SourceFile.file_list_id == file_list_id,
                SourceFile.content_sha256 == content_sha256,
                SourceFile.file_status == "uploaded",
            ),
        )
        return result.scalar_one_or_none()

    async def uploaded_size_bytes(self, *, file_list_id: UUID) -> int:
        result = await self.session.execute(
            select(func.coalesce(func.sum(SourceFile.file_size), 0)).where(
                SourceFile.file_list_id == file_list_id,
                SourceFile.file_status == "uploaded",
            ),
        )
        return int(result.scalar_one() or 0)

    async def source_file_exists(self, *, file_list_id: UUID, server_path: str) -> bool:
        result = await self.session.execute(
            select(func.count(SourceFile.id)).where(
                SourceFile.file_list_id == file_list_id,
                SourceFile.file_path_server == server_path,
            ),
        )
        return int(result.scalar_one()) > 0

    async def update_file_count(self, *, file_list_id: UUID) -> None:
        result = await self.session.execute(
            select(func.count(SourceFile.id)).where(SourceFile.file_list_id == file_list_id),
        )
        file_count = int(result.scalar_one())
        await self.session.execute(
            update(SourceFileList)
            .where(SourceFileList.id == file_list_id)
            .values(file_count=file_count),
        )

    async def list_files(self, *, file_list_id: UUID) -> list[SourceFile]:
        result = await self.session.execute(
            select(SourceFile)
            .where(SourceFile.file_list_id == file_list_id)
            .order_by(SourceFile.upload_time, SourceFile.file_name),
        )
        return list(result.scalars().all())

    async def create_upload_batch(
        self,
        *,
        batch_id: UUID,
        user_id: UUID,
        dataset_s3_uri: str,
    ) -> SourceUploadBatch:
        batch = SourceUploadBatch(
            id=batch_id,
            user_id=user_id,
            status="presigned",
            dataset_s3_uri=dataset_s3_uri,
        )
        self.session.add(batch)
        await self.session.flush()
        return batch

    async def create_upload_file(
        self,
        *,
        source_id: UUID,
        batch_id: UUID,
        filename: str,
        object_key: str,
        size_bytes: int | None,
        content_type: str | None,
        sha256: str | None,
    ) -> SourceUploadFile:
        upload_file = SourceUploadFile(
            id=source_id,
            batch_id=batch_id,
            file_name=filename,
            file_size=size_bytes,
            content_type=content_type,
            sha256=sha256,
            object_key=object_key,
            file_status="presigned",
        )
        self.session.add(upload_file)
        await self.session.flush()
        return upload_file

    async def list_upload_files_for_user(
        self,
        *,
        user_id: UUID,
        source_ids: list[UUID],
    ) -> list[tuple[SourceUploadBatch, SourceUploadFile]]:
        result = await self.session.execute(
            select(SourceUploadBatch, SourceUploadFile)
            .join(SourceUploadFile, SourceUploadFile.batch_id == SourceUploadBatch.id)
            .where(
                SourceUploadBatch.user_id == user_id,
                SourceUploadFile.id.in_(source_ids),
            )
            .order_by(SourceUploadFile.created_at, SourceUploadFile.file_name),
        )
        return [(row[0], row[1]) for row in result.all()]

    async def mark_upload_file_uploaded(
        self,
        *,
        source_id: UUID,
        size_bytes: int,
        uploaded_at: datetime,
    ) -> None:
        await self.session.execute(
            update(SourceUploadFile)
            .where(SourceUploadFile.id == source_id)
            .values(
                file_status="uploaded",
                file_size=size_bytes,
                uploaded_at=uploaded_at,
            ),
        )

    async def mark_upload_batch_completed(
        self,
        *,
        batch_id: UUID,
        completed_at: datetime,
    ) -> None:
        await self.session.execute(
            update(SourceUploadBatch)
            .where(SourceUploadBatch.id == batch_id)
            .values(status="completed", completed_at=completed_at),
        )
