from __future__ import annotations

import asyncio
import os
import zipfile
from collections.abc import Coroutine, Iterator
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, TypeVar
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_source_upload_service
from app.core.config import Settings, get_settings
from app.db.models.core import Profile
from app.main import app
from app.schemas.source_upload import (
    SourcePresignFileRequest,
    SourceUploadCompleteRequest,
)
from app.services.source_upload_service import (
    CompletedSourceUploadFile,
    PresignedSourceFile,
    SourcePresignDetails,
    SourceUploadCompletionDetails,
)

T = TypeVar("T")


def get_database_url() -> str | None:
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    env_path = Path(".env")
    if not env_path.exists():
        return None
    for line in env_path.read_text().splitlines():
        if line.startswith("DATABASE_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def async_run(coroutine: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coroutine)


async def fetchrow(query: str, *args: object) -> asyncpg.Record | None:
    database_url = get_database_url()
    if database_url is None:
        pytest.skip("DATABASE_URL is not configured")
    conn = await asyncpg.connect(database_url.replace("+asyncpg", ""))
    try:
        return await conn.fetchrow(query, *args)
    finally:
        await conn.close()


async def fetchval(query: str, *args: object) -> object:
    database_url = get_database_url()
    if database_url is None:
        pytest.skip("DATABASE_URL is not configured")
    conn = await asyncpg.connect(database_url.replace("+asyncpg", ""))
    try:
        return await conn.fetchval(query, *args)
    finally:
        await conn.close()


async def execute(query: str, *args: object) -> None:
    database_url = get_database_url()
    if database_url is None:
        pytest.skip("DATABASE_URL is not configured")
    conn = await asyncpg.connect(database_url.replace("+asyncpg", ""))
    try:
        await conn.execute(query, *args)
    finally:
        await conn.close()


@pytest.fixture
def source_upload_ids() -> Iterator[dict[str, UUID]]:
    ids = {
        "user_id": uuid4(),
        "model_id": uuid4(),
        "set_id": uuid4(),
        "lora_id": uuid4(),
    }
    unique = ids["user_id"].hex
    async_run(
        execute(
            """
            insert into user_profiles (id, email, name)
            values ($1, $2, $3)
            """,
            ids["user_id"],
            f"source-upload-{unique}@example.com",
            "Source Upload Test",
        ),
    )
    async_run(
        execute(
            """
            insert into models (id, model_name, provider_model_id, model_status)
            values ($1, $2, $3, 'active')
            """,
            ids["model_id"],
            f"source-upload-model-{unique}",
            f"provider-source-upload-model-{unique}",
        ),
    )
    async_run(
        execute(
            """
            insert into voice_lora_sets (id, user_id, set_name)
            values ($1, $2, $3)
            """,
            ids["set_id"],
            ids["user_id"],
            f"source-upload-set-{unique}",
        ),
    )
    async_run(
        execute(
            """
            insert into loras (
                id,
                set_id,
                base_model_id,
                version,
                lora_name,
                display_version,
                lora_status
            )
            values ($1, $2, $3, 1, $4, $4, 'created')
            """,
            ids["lora_id"],
            ids["set_id"],
            ids["model_id"],
            f"source-upload-lora-{unique}",
        ),
    )
    try:
        yield ids
    finally:
        async_run(execute("delete from loras where id = $1", ids["lora_id"]))
        async_run(execute("delete from voice_lora_sets where id = $1", ids["set_id"]))
        async_run(execute("delete from models where id = $1", ids["model_id"]))
        async_run(execute("delete from user_profiles where id = $1", ids["user_id"]))


def override_current_user(user_id: UUID) -> None:
    async def fake_current_user() -> Profile:
        return Profile(id=user_id, email=f"{user_id.hex}@example.com")

    app.dependency_overrides[get_current_user] = fake_current_user


def override_settings(upload_dir: Path) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        source_upload_local_dir=str(upload_dir),
    )


def clear_overrides() -> None:
    app.dependency_overrides.clear()


class FakeSourceUploadService:
    def __init__(self) -> None:
        self.presign_payload: dict[str, object] | None = None
        self.complete_payload: dict[str, object] | None = None

    async def presign_source_files(
        self,
        *,
        user_id: UUID,
        payload: list[SourcePresignFileRequest],
    ) -> SourcePresignDetails:
        self.presign_payload = {"user_id": user_id, "payload": payload}
        dataset_id = uuid4()
        return SourcePresignDetails(
            dataset_id=dataset_id,
            files=[
                PresignedSourceFile(
                    source_id=uuid4(),
                    object_key=f"datasets/{user_id}/{dataset_id}/source/src/founder-posts.md",
                    upload_url="https://example.com/presigned",
                    headers={"Content-Type": "text/markdown"},
                ),
            ],
        )

    async def complete_source_upload(
        self,
        *,
        user_id: UUID,
        payload: SourceUploadCompleteRequest,
    ) -> SourceUploadCompletionDetails:
        self.complete_payload = {"user_id": user_id, "payload": payload}
        uploaded_at = datetime.fromisoformat("2026-07-14T20:00:00+00:00")
        dataset_id = uuid4()
        return SourceUploadCompletionDetails(
            dataset_id=dataset_id,
            source_file_list_id=uuid4(),
            dataset_s3_uri=f"s3://bucket/datasets/{user_id}/{dataset_id}/processed.jsonl",
            files=[
                CompletedSourceUploadFile(
                    source_id=payload.sourceIds[0],
                    filename="founder-posts.md",
                    object_key=f"datasets/{user_id}/{dataset_id}/source/src/founder-posts.md",
                    uploaded_at=uploaded_at,
                    size_bytes=12345,
                ),
            ],
        )


def make_docx_bytes() -> bytes:
    document_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
      <w:r><w:t>Founder Voice</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>Write clearly.</w:t></w:r>
    </w:p>
  </w:body>
</w:document>
"""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "")
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


def test_source_presign_endpoint_returns_dataset_and_upload_urls() -> None:
    user_id = uuid4()
    fake_service = FakeSourceUploadService()
    override_current_user(user_id)
    app.dependency_overrides[get_source_upload_service] = lambda: fake_service
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/source-files/presign",
                json={
                    "files": [
                        {
                            "filename": "founder-posts.md",
                            "sizeBytes": 12345,
                            "contentType": "text/markdown",
                        },
                    ],
                },
            )
            assert response.status_code == 200
            payload = response.json()["data"]
            assert payload["datasetId"]
            assert payload["files"][0]["objectKey"].endswith("/founder-posts.md")
            assert payload["files"][0]["uploadUrl"] == "https://example.com/presigned"
            assert payload["files"][0]["headers"] == {"Content-Type": "text/markdown"}
            assert fake_service.presign_payload is not None
            assert fake_service.presign_payload["user_id"] == user_id
    finally:
        clear_overrides()


def test_source_complete_endpoint_returns_dataset_binding() -> None:
    user_id = uuid4()
    source_id = uuid4()
    lora_id = uuid4()
    fake_service = FakeSourceUploadService()
    override_current_user(user_id)
    app.dependency_overrides[get_source_upload_service] = lambda: fake_service
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/source-files/complete",
                json={"sourceIds": [str(source_id)], "loraId": str(lora_id)},
            )
            assert response.status_code == 200
            payload = response.json()["data"]
            assert payload["datasetS3Uri"].startswith(f"s3://bucket/datasets/{user_id}/")
            assert payload["files"][0] == {
                "id": str(source_id),
                "filename": "founder-posts.md",
                "objectKey": payload["files"][0]["objectKey"],
                "uploadedAt": "2026-07-14T20:00:00Z",
                "sizeBytes": 12345,
            }
            assert fake_service.complete_payload is not None
            assert fake_service.complete_payload["user_id"] == user_id
    finally:
        clear_overrides()


def test_source_upload_persists_file_and_metadata(
    source_upload_ids: dict[str, UUID],
    tmp_path: Path,
) -> None:
    override_current_user(source_upload_ids["user_id"])
    override_settings(tmp_path)
    uploaded_paths: list[Path] = []
    try:
        with TestClient(app) as client:
            upload_response = client.post(
                "/api/v1/source/upload",
                data={
                    "loraId": str(source_upload_ids["lora_id"]),
                    "localPath": "/Users/eric/Desktop/founder-posts.md",
                },
                files={
                    "file": (
                        "founder-posts.md",
                        b"# Founder posts\n\nTraining sample.",
                        "text/markdown",
                    ),
                },
            )
            assert upload_response.status_code == 200
            upload_payload = upload_response.json()["data"]
            assert upload_payload["loraId"] == str(source_upload_ids["lora_id"])
            assert upload_payload["fileCount"] == 1
            source = upload_payload["files"][0]
            assert source["filename"] == "founder-posts.md"
            assert source["localPath"] == "/Users/eric/Desktop/founder-posts.md"
            assert source["sizeBytes"] == len(b"# Founder posts\n\nTraining sample.")
            uploaded_path = Path(source["serverPath"])
            uploaded_paths.append(uploaded_path)
            assert uploaded_path.exists()
            assert uploaded_path.read_bytes() == b"# Founder posts\n\nTraining sample."

            metadata_response = client.get(
                f"/api/v1/source/metadata?loraId={source_upload_ids['lora_id']}",
            )
            assert metadata_response.status_code == 200
            metadata_payload = metadata_response.json()["data"]
            assert metadata_payload["id"] == upload_payload["id"]
            assert metadata_payload["files"][0]["id"] == source["id"]

        file_list_row = async_run(
            fetchrow(
                """
                select id, lora_id, file_count
                from source_file_lists
                where lora_id = $1
                """,
                source_upload_ids["lora_id"],
            ),
        )
        assert file_list_row is not None
        assert file_list_row["file_count"] == 1

        source_row = async_run(
            fetchrow(
                """
                select file_name, file_path_local, file_path_server, file_size, file_status
                from source_files
                where file_list_id = $1
                """,
                file_list_row["id"],
            ),
        )
        assert source_row is not None
        assert source_row["file_name"] == "founder-posts.md"
        assert source_row["file_path_local"] == "/Users/eric/Desktop/founder-posts.md"
        assert source_row["file_size"] == len(b"# Founder posts\n\nTraining sample.")
        assert source_row["file_status"] == "uploaded"
    finally:
        for uploaded_path in uploaded_paths:
            uploaded_path.unlink(missing_ok=True)
        clear_overrides()


def test_source_upload_converts_docx_to_markdown(
    source_upload_ids: dict[str, UUID],
    tmp_path: Path,
) -> None:
    override_current_user(source_upload_ids["user_id"])
    override_settings(tmp_path)
    uploaded_paths: list[Path] = []
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/source/upload",
                data={
                    "loraId": str(source_upload_ids["lora_id"]),
                    "localPath": "/Users/eric/Desktop/founder-voice.docx",
                },
                files={
                    "file": (
                        "founder-voice.docx",
                        make_docx_bytes(),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    ),
                },
            )
            assert response.status_code == 200
            source = response.json()["data"]["files"][0]
            assert source["filename"] == "founder-voice.md"
            assert source["serverPath"].endswith("founder-voice.md")
            uploaded_path = Path(source["serverPath"])
            uploaded_paths.append(uploaded_path)
            assert uploaded_path.read_text() == "# Founder Voice\n\nWrite clearly.\n"
            assert source["sizeBytes"] == len(b"# Founder Voice\n\nWrite clearly.\n")

        source_row = async_run(
            fetchrow(
                """
                select sf.file_name, sf.file_path_server, sf.file_size
                from source_file_lists sfl
                join source_files sf on sf.file_list_id = sfl.id
                where sfl.lora_id = $1
                """,
                source_upload_ids["lora_id"],
            ),
        )
        assert source_row is not None
        assert source_row["file_name"] == "founder-voice.md"
        converted_content = Path(source_row["file_path_server"]).read_text()
        assert converted_content == "# Founder Voice\n\nWrite clearly.\n"
    finally:
        for uploaded_path in uploaded_paths:
            uploaded_path.unlink(missing_ok=True)
        clear_overrides()


def test_source_upload_rejects_unsupported_file_type(
    source_upload_ids: dict[str, UUID],
    tmp_path: Path,
) -> None:
    override_current_user(source_upload_ids["user_id"])
    override_settings(tmp_path)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/source/upload",
                data={"loraId": str(source_upload_ids["lora_id"])},
                files={"file": ("notes.txt", b"not allowed", "text/plain")},
            )
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "UNSUPPORTED_SOURCE_FILE_TYPE"

        file_list_count = async_run(
            fetchval(
                "select count(*) from source_file_lists where lora_id = $1",
                source_upload_ids["lora_id"],
            ),
        )
        assert file_list_count == 0
    finally:
        clear_overrides()
