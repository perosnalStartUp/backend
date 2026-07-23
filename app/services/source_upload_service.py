from __future__ import annotations

import asyncio
import hashlib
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
from app.core.source_limits import MAX_SOURCE_FILE_BYTES, MAX_TRAINING_SOURCE_BYTES
from app.db.models.core import SourceFile, SourceFileList
from app.repositories.source_uploads import SourceUploadRepository
from app.schemas.source_upload import SourceUploadCompleteRequest
from app.services.aws_clients import ObjectStorageClient

ALLOWED_SOURCE_EXTENSIONS = {".doc", ".docx", ".md", ".txt"}
SAFE_FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9._-]+")
WORD_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass(frozen=True)
class SourceFileListDetails:
    file_list: SourceFileList
    files: list[SourceFile]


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
    """Normalize browser uploads, store source objects in S3, and retain DB metadata.

    Required resources are an ``AsyncSession``, an S3 bucket/credentials from
    ``Settings``, and an ``ObjectStorageClient``.  The active upload path owns
    the S3 ``PutObject`` call; it is not a presigned browser-upload workflow.

    ``.txt``/``.md`` are normalized as UTF-8 and ``.docx`` is parsed locally.
    Legacy ``.doc`` support is an integration seam: configure
    ``SOURCE_DOC_CONVERTER_COMMAND`` with ``{input}`` and ``{output}``
    placeholders for an installed converter.  No converter is bundled.
    """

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

    async def complete_source_upload(
        self,
        *,
        user_id: UUID,
        payload: SourceUploadCompleteRequest,
    ) -> SourceUploadCompletionDetails:
        """Complete historical presigned rows; not used by the active frontend flow."""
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
            object_info = await asyncio.to_thread(
                storage.get_object_info,
                object_key=upload_file.object_key,
            )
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
                    source_id=upload_file.id,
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
        """Upload one normalized source object and atomically persist its metadata."""
        await self._ensure_owned_lora(user_id=user_id, lora_id=lora_id)
        filename = self._validate_filename(upload.filename)
        normalized_local_path = self._normalize_optional_text(local_path)
        try:
            content = await upload.read(MAX_SOURCE_FILE_BYTES + 1)
        finally:
            await upload.close()
        if len(content) > MAX_SOURCE_FILE_BYTES:
            raise AppError(
                "SOURCE_FILE_TOO_LARGE",
                "Each source file must be 5 MB or smaller.",
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                details={"maxBytes": MAX_SOURCE_FILE_BYTES},
            )
        stored_filename = self._markdown_filename(filename)
        markdown_bytes = self._to_markdown_bytes(filename=filename, content=content)
        if len(markdown_bytes) > MAX_SOURCE_FILE_BYTES:
            raise AppError(
                "SOURCE_FILE_TOO_LARGE",
                "Converted source content must be 5 MB or smaller.",
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                details={"maxBytes": MAX_SOURCE_FILE_BYTES},
            )
        content_sha256 = hashlib.sha256(markdown_bytes).hexdigest()

        storage = self._require_storage()
        self._require_bucket()
        # Serialize active uploads for one LoRA so concurrent browser requests
        # cannot bypass content deduplication or the aggregate size limit.
        await self._ensure_owned_lora(user_id=user_id, lora_id=lora_id, for_update=True)
        file_list = await self.sources.get_or_create_file_list(lora_id=lora_id)
        duplicate = await self.sources.get_uploaded_file_by_hash(
            file_list_id=file_list.id,
            content_sha256=content_sha256,
        )
        if duplicate is not None:
            await self.db.rollback()
            details = await self.get_source_metadata(user_id=user_id, lora_id=lora_id)
            if details is None:
                raise AppError(
                    "SOURCE_METADATA_NOT_FOUND",
                    "Source metadata was not found after duplicate detection.",
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
            return details
        uploaded_size = await self.sources.uploaded_size_bytes(file_list_id=file_list.id)
        if uploaded_size + len(markdown_bytes) > MAX_TRAINING_SOURCE_BYTES:
            await self.db.rollback()
            raise AppError(
                "SOURCE_DATASET_TOO_LARGE",
                "Training source files must total 100 MB or less.",
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                details={"maxBytes": MAX_TRAINING_SOURCE_BYTES},
            )
        source_id = uuid4()
        object_key = (
            f"datasets/{user_id}/{file_list.id}/source/{source_id}/{stored_filename}"
        )
        try:
            await asyncio.to_thread(
                storage.put_object,
                object_key=object_key,
                content=markdown_bytes,
                content_type="text/markdown",
            )
        except Exception as exc:
            await self.db.rollback()
            raise AppError(
                "SOURCE_UPLOAD_FAILED",
                "Source file could not be uploaded to AWS S3.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        try:
            await self.sources.create_source_file(
                source_id=source_id,
                file_list_id=file_list.id,
                filename=stored_filename,
                local_path=normalized_local_path,
                server_path=object_key,
                size_bytes=len(markdown_bytes),
                content_sha256=content_sha256,
            )
            await self.sources.update_file_count(file_list_id=file_list.id)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            try:
                await asyncio.to_thread(storage.delete_object, object_key=object_key)
            except Exception:
                pass
            raise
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

    async def _ensure_owned_lora(
        self,
        *,
        user_id: UUID,
        lora_id: UUID,
        for_update: bool = False,
    ) -> None:
        lora = await self.sources.get_owned_lora(
            lora_id=lora_id,
            user_id=user_id,
            for_update=for_update,
        )
        if lora is None:
            raise AppError(
                "LORA_NOT_FOUND",
                "LoRA was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

    def _to_markdown_bytes(self, *, filename: str, content: bytes) -> bytes:
        extension = Path(filename).suffix.lower()
        if extension in {".md", ".txt"}:
            try:
                return content.decode("utf-8").encode("utf-8")
            except UnicodeDecodeError as exc:
                raise AppError(
                    "SOURCE_TEXT_ENCODING_INVALID",
                    "Text and Markdown source files must use UTF-8 encoding.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                ) from exc
        if extension == ".docx":
            markdown = self._docx_to_markdown(content)
            return markdown.encode("utf-8")
        if extension == ".doc":
            return self._doc_to_markdown_bytes(filename=filename, content=content)
        raise AppError(
            "UNSUPPORTED_SOURCE_FILE_TYPE",
            "Only .txt, .md, .doc, and .docx source files are supported.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    def _doc_to_markdown_bytes(self, *, filename: str, content: bytes) -> bytes:
        # The external converter contract is intentionally command-based so a
        # deployment can choose LibreOffice, antiword, or an isolated conversion
        # service wrapper without adding that binary to the API image.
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
                "Only .txt, .md, .doc, and .docx source files are supported.",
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
