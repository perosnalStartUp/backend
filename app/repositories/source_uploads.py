from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.core import Lora, SourceFile, SourceFileList, VoiceLoraSet


class SourceUploadRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owned_lora(self, *, lora_id: UUID, user_id: UUID) -> Lora | None:
        result = await self.session.execute(
            select(Lora)
            .join(VoiceLoraSet, VoiceLoraSet.id == Lora.set_id)
            .where(
                Lora.id == lora_id,
                Lora.lora_status != "deleted",
                VoiceLoraSet.user_id == user_id,
                VoiceLoraSet.set_status != "deleted",
            ),
        )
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
        file_list_id: UUID,
        filename: str,
        local_path: str | None,
        server_path: str,
        size_bytes: int,
    ) -> SourceFile:
        source = SourceFile(
            file_list_id=file_list_id,
            file_name=filename,
            file_path_local=local_path,
            file_path_server=server_path,
            file_size=size_bytes,
            file_status="uploaded",
        )
        self.session.add(source)
        await self.session.flush()
        return source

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
