from __future__ import annotations

import re
import shlex
import subprocess
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4
from xml.etree import ElementTree

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models.core import SourceFile, SourceFileList
from app.repositories.source_uploads import SourceUploadRepository
from app.schemas.source_upload import SourcePresignFileRequest, SourceUploadCompleteRequest
from app.services.aws_clients import ObjectStorageClient

ALLOWED_SOURCE_EXTENSIONS = {".doc", ".docx", ".md"}
SAFE_FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9._-]+")
WORD_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass(frozen=True)
class SourceFileListDetails:
    file_list: SourceFileList
    files: list[SourceFile]


@dataclass(frozen=True)
class PresignedSourceFile:
    source_id: UUID
    object_key: str
    upload_url: str
    headers: dict[str, str]


@dataclass(frozen=True)
class SourcePresignDetails:
    dataset_id: UUID
    files: list[PresignedSourceFile]


@dataclass(frozen=True)
class CompletedSourceUploadFile:
    source_id: UUID
    filename: str
    object_key: str
    uploaded_at: datetime
    size_bytes: int


@dataclass(frozen=True)
class SourceUploadCompletionDetails:
    dataset_id: UUID
    source_file_list_id: UUID
    dataset_s3_uri: str
    files: list[CompletedSourceUploadFile]


class SourceUploadService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        storage: ObjectStorageClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.storage = storage
        self.sources = SourceUploadRepository(db)

    async def presign_source_files(
        self,
        *,
        user_id: UUID,
        payload: SourcePresignFileRequest | list[SourcePresignFileRequest],
    ) -> SourcePresignDetails:
        files = [payload] if isinstance(payload, SourcePresignFileRequest) else payload
        if not files:
            raise AppError(
                "SOURCE_FILES_REQUIRED",
                "At least one source file is required.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        storage = self._require_storage()
        bucket = self._require_bucket()
        dataset_id = uuid4()
        dataset_s3_uri = self._dataset_s3_uri(bucket=bucket, user_id=user_id, dataset_id=dataset_id)
        await self.sources.create_upload_batch(
            batch_id=dataset_id,
            user_id=user_id,
            dataset_s3_uri=dataset_s3_uri,
        )
        presigned_files: list[PresignedSourceFile] = []
        for file in files:
            filename = self._validate_filename(file.filename)
            source_id = uuid4()
            object_key = (
                f"datasets/{user_id}/{dataset_id}/source/{source_id}/{filename}"
            )
            await self.sources.create_upload_file(
                source_id=source_id,
                batch_id=dataset_id,
                filename=filename,
                object_key=object_key,
                size_bytes=file.sizeBytes,
                content_type=self._normalize_optional_text(file.contentType),
                sha256=self._normalize_optional_text(file.sha256),
            )
            upload_url = storage.generate_presigned_upload_url(
                object_key=object_key,
                content_type=self._normalize_optional_text(file.contentType),
                expires_in_seconds=3600,
            )
            headers: dict[str, str] = {}
            if file.contentType:
                headers["Content-Type"] = file.contentType
            presigned_files.append(
                PresignedSourceFile(
                    source_id=source_id,
                    object_key=object_key,
                    upload_url=upload_url,
                    headers=headers,
                ),
            )
        await self.db.commit()
        return SourcePresignDetails(dataset_id=dataset_id, files=presigned_files)

    async def complete_source_upload(
        self,
        *,
        user_id: UUID,
        payload: SourceUploadCompleteRequest,
    ) -> SourceUploadCompletionDetails:
        await self._ensure_owned_lora(user_id=user_id, lora_id=payload.loraId)
        storage = self._require_storage()
        unique_source_ids = list(dict.fromkeys(payload.sourceIds))
        rows = await self.sources.list_upload_files_for_user(
            user_id=user_id,
            source_ids=unique_source_ids,
        )
        if len(rows) != len(unique_source_ids):
            raise AppError(
                "SOURCE_UPLOAD_NOT_FOUND",
                "One or more source uploads were not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        batch_ids = {batch.id for batch, _upload_file in rows}
        if len(batch_ids) != 1:
            raise AppError(
                "SOURCE_UPLOAD_BATCH_MISMATCH",
                "Source uploads must belong to the same dataset.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        batch = rows[0][0]
        if batch.status not in {"presigned", "completed"}:
            raise AppError(
                "SOURCE_UPLOAD_NOT_COMPLETABLE",
                "Source upload batch cannot be completed.",
                status_code=status.HTTP_409_CONFLICT,
            )

        file_list = await self.sources.get_or_create_file_list(lora_id=payload.loraId)
        uploaded_at = datetime.now(UTC)
        completed_files: list[CompletedSourceUploadFile] = []
        for _batch, upload_file in rows:
            object_info = storage.get_object_info(object_key=upload_file.object_key)
            size_mismatch = (
                upload_file.file_size is not None
                and object_info.size_bytes != upload_file.file_size
            )
            if size_mismatch:
                raise AppError(
                    "SOURCE_UPLOAD_SIZE_MISMATCH",
                    "Uploaded source file size does not match the presigned metadata.",
                    status_code=status.HTTP_409_CONFLICT,
                    details={"sourceId": str(upload_file.id)},
                )
            if not await self.sources.source_file_exists(
                file_list_id=file_list.id,
                server_path=upload_file.object_key,
            ):
                await self.sources.create_source_file(
                    file_list_id=file_list.id,
                    filename=upload_file.file_name,
                    local_path=None,
                    server_path=upload_file.object_key,
                    size_bytes=object_info.size_bytes,
                )
            await self.sources.mark_upload_file_uploaded(
                source_id=upload_file.id,
                size_bytes=object_info.size_bytes,
                uploaded_at=uploaded_at,
            )
            completed_files.append(
                CompletedSourceUploadFile(
                    source_id=upload_file.id,
                    filename=upload_file.file_name,
                    object_key=upload_file.object_key,
                    uploaded_at=uploaded_at,
                    size_bytes=object_info.size_bytes,
                ),
            )
        await self.sources.update_file_count(file_list_id=file_list.id)
        await self.sources.mark_upload_batch_completed(
            batch_id=batch.id,
            completed_at=uploaded_at,
        )
        await self.db.commit()
        dataset_s3_uri = batch.dataset_s3_uri
        if dataset_s3_uri is None:
            dataset_s3_uri = self._dataset_s3_uri(
                bucket=self._require_bucket(),
                user_id=user_id,
                dataset_id=batch.id,
            )
        return SourceUploadCompletionDetails(
            dataset_id=batch.id,
            source_file_list_id=file_list.id,
            dataset_s3_uri=dataset_s3_uri,
            files=completed_files,
        )

    async def upload_source_file(
        self,
        *,
        user_id: UUID,
        lora_id: UUID,
        upload: UploadFile,
        local_path: str | None,
    ) -> SourceFileListDetails:
        await self._ensure_owned_lora(user_id=user_id, lora_id=lora_id)
        filename = self._validate_filename(upload.filename)
        normalized_local_path = self._normalize_optional_text(local_path)
        file_list = await self.sources.get_or_create_file_list(lora_id=lora_id)
        stored_filename, server_path, size_bytes = await self._save_upload(
            lora_id=lora_id,
            upload=upload,
            filename=filename,
        )
        await self.sources.create_source_file(
            file_list_id=file_list.id,
            filename=stored_filename,
            local_path=normalized_local_path,
            server_path=server_path,
            size_bytes=size_bytes,
        )
        await self.sources.update_file_count(file_list_id=file_list.id)
        await self.db.commit()
        details = await self.get_source_metadata(user_id=user_id, lora_id=lora_id)
        if details is None:
            raise AppError(
                "SOURCE_METADATA_NOT_FOUND",
                "Source metadata was not found after upload.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return details

    async def get_source_metadata(
        self,
        *,
        user_id: UUID,
        lora_id: UUID,
    ) -> SourceFileListDetails | None:
        await self._ensure_owned_lora(user_id=user_id, lora_id=lora_id)
        file_list = await self.sources.get_file_list(lora_id=lora_id)
        if file_list is None:
            return None
        files = await self.sources.list_files(file_list_id=file_list.id)
        return SourceFileListDetails(file_list=file_list, files=files)

    async def _ensure_owned_lora(self, *, user_id: UUID, lora_id: UUID) -> None:
        lora = await self.sources.get_owned_lora(lora_id=lora_id, user_id=user_id)
        if lora is None:
            raise AppError(
                "LORA_NOT_FOUND",
                "LoRA was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

    async def _save_upload(
        self,
        *,
        lora_id: UUID,
        upload: UploadFile,
        filename: str,
    ) -> tuple[str, str, int]:
        base_dir = Path(self.settings.source_upload_local_dir).expanduser()
        target_dir = base_dir / str(lora_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        content = await upload.read()
        await upload.close()

        markdown_filename = self._markdown_filename(filename)
        markdown_bytes = self._to_markdown_bytes(filename=filename, content=content)
        target_path = target_dir / f"{uuid4().hex}_{markdown_filename}"
        target_path.write_bytes(markdown_bytes)
        return markdown_filename, str(target_path), len(markdown_bytes)

    def _to_markdown_bytes(self, *, filename: str, content: bytes) -> bytes:
        extension = Path(filename).suffix.lower()
        if extension == ".md":
            return content
        if extension == ".docx":
            markdown = self._docx_to_markdown(content)
            return markdown.encode("utf-8")
        if extension == ".doc":
            return self._doc_to_markdown_bytes(filename=filename, content=content)
        raise AppError(
            "UNSUPPORTED_SOURCE_FILE_TYPE",
            "Only .doc, .docx, and .md source files are supported.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    def _doc_to_markdown_bytes(self, *, filename: str, content: bytes) -> bytes:
        command_template = self.settings.source_doc_converter_command
        if not command_template:
            raise AppError(
                "DOC_CONVERSION_NOT_CONFIGURED",
                "Legacy .doc conversion requires SOURCE_DOC_CONVERTER_COMMAND.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        with TemporaryDirectory() as temp_dir_name:
            temp_dir = Path(temp_dir_name)
            input_path = temp_dir / filename
            output_path = temp_dir / self._markdown_filename(filename)
            input_path.write_bytes(content)
            command = [
                part.format(input=str(input_path), output=str(output_path))
                for part in shlex.split(command_template)
            ]
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
            )
            if completed.returncode != 0:
                raise AppError(
                    "DOC_CONVERSION_FAILED",
                    "Legacy .doc conversion failed.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    details={"stderr": completed.stderr[-1000:] if completed.stderr else None},
                )
            if not output_path.exists():
                raise AppError(
                    "DOC_CONVERSION_FAILED",
                    "Legacy .doc converter did not produce markdown output.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            return output_path.read_bytes()

    @staticmethod
    def _docx_to_markdown(content: bytes) -> str:
        try:
            with zipfile.ZipFile(BytesIO(content)) as archive:
                document_xml = archive.read("word/document.xml")
        except (KeyError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
            raise AppError(
                "DOCX_CONVERSION_FAILED",
                "Uploaded .docx file could not be read.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

        root = ElementTree.fromstring(document_xml)
        body = root.find(f"{WORD_NAMESPACE}body")
        if body is None:
            return ""

        blocks: list[str] = []
        for child in body:
            if child.tag == f"{WORD_NAMESPACE}p":
                paragraph = SourceUploadService._paragraph_to_markdown(child)
                if paragraph:
                    blocks.append(paragraph)
            elif child.tag == f"{WORD_NAMESPACE}tbl":
                table = SourceUploadService._table_to_markdown(child)
                if table:
                    blocks.append(table)
        return "\n\n".join(blocks).strip() + "\n"

    @staticmethod
    def _paragraph_to_markdown(paragraph: ElementTree.Element) -> str:
        text = SourceUploadService._collect_text(paragraph).strip()
        if not text:
            return ""
        style = paragraph.find(f".//{WORD_NAMESPACE}pStyle")
        style_value = style.attrib.get(f"{WORD_NAMESPACE}val", "") if style is not None else ""
        heading_match = re.fullmatch(r"Heading([1-6])", style_value)
        if heading_match:
            return f"{'#' * int(heading_match.group(1))} {text}"
        return text

    @staticmethod
    def _table_to_markdown(table: ElementTree.Element) -> str:
        rows: list[list[str]] = []
        for row in table.findall(f"{WORD_NAMESPACE}tr"):
            cells = [
                SourceUploadService._collect_text(cell).strip().replace("|", "\\|")
                for cell in row.findall(f"{WORD_NAMESPACE}tc")
            ]
            if any(cells):
                rows.append(cells)
        if not rows:
            return ""
        width = max(len(row) for row in rows)
        normalized = [row + [""] * (width - len(row)) for row in rows]
        header = normalized[0]
        separator = ["---"] * width
        body = normalized[1:]
        lines = [
            "| " + " | ".join(header) + " |",
            "| " + " | ".join(separator) + " |",
        ]
        lines.extend("| " + " | ".join(row) + " |" for row in body)
        return "\n".join(lines)

    @staticmethod
    def _collect_text(element: ElementTree.Element) -> str:
        parts: list[str] = []
        for node in element.iter():
            if node.tag == f"{WORD_NAMESPACE}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{WORD_NAMESPACE}tab":
                parts.append("\t")
            elif node.tag == f"{WORD_NAMESPACE}br":
                parts.append("\n")
        return "".join(parts)

    @staticmethod
    def _markdown_filename(filename: str) -> str:
        path = Path(filename)
        if path.suffix.lower() == ".md":
            return filename
        return f"{path.stem}.md"

    @staticmethod
    def _validate_filename(filename: str | None) -> str:
        if filename is None:
            raise AppError(
                "SOURCE_FILE_NAME_REQUIRED",
                "Source filename is required.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        name = Path(filename).name.strip()
        if not name:
            raise AppError(
                "SOURCE_FILE_NAME_REQUIRED",
                "Source filename is required.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        extension = Path(name).suffix.lower()
        if extension not in ALLOWED_SOURCE_EXTENSIONS:
            raise AppError(
                "UNSUPPORTED_SOURCE_FILE_TYPE",
                "Only .doc, .docx, and .md source files are supported.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return SAFE_FILENAME_PATTERN.sub("_", name)

    @staticmethod
    def _normalize_optional_text(value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    def _require_storage(self) -> ObjectStorageClient:
        if self.storage is None:
            raise AppError(
                "AWS_STORAGE_NOT_CONFIGURED",
                "AWS object storage client is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return self.storage

    def _require_bucket(self) -> str:
        bucket = self.settings.effective_s3_bucket
        if bucket is None:
            raise AppError(
                "AWS_S3_BUCKET_NOT_CONFIGURED",
                "AWS S3 bucket is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return bucket

    @staticmethod
    def _dataset_s3_uri(*, bucket: str, user_id: UUID, dataset_id: UUID) -> str:
        return f"s3://{bucket}/datasets/{user_id}/{dataset_id}/processed.jsonl"
