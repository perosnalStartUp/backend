from __future__ import annotations

import re
import shlex
import subprocess
import zipfile
from dataclasses import dataclass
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

ALLOWED_SOURCE_EXTENSIONS = {".doc", ".docx", ".md"}
SAFE_FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9._-]+")
WORD_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass(frozen=True)
class SourceFileListDetails:
    file_list: SourceFileList
    files: list[SourceFile]


class SourceUploadService:
    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.sources = SourceUploadRepository(db)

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
