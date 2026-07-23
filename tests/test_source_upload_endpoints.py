from __future__ import annotations

import asyncio
import os
import zipfile
from collections.abc import AsyncIterator, Coroutine, Iterator
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, TypeVar
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

import app.services.source_upload_service as source_upload_module
from app.api.deps import get_current_user, get_source_upload_service, get_training_service
from app.core.config import Settings
from app.db.models.core import Profile
from app.db.session import get_sessionmaker
from app.main import app
from app.schemas.source_upload import SourceUploadCompleteRequest
from app.services.aws_clients import S3ObjectInfo
from app.services.source_upload_service import (
    CompletedSourceUploadFile,
    SourceUploadCompletionDetails,
    SourceUploadService,
)
from app.services.training_service import TrainingService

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


def clear_overrides() -> None:
    app.dependency_overrides.clear()


class FakeSourceUploadService:
    def __init__(self) -> None:
        self.complete_payload: dict[str, object] | None = None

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


class FakeStorageClient:
    def __init__(self, *, fail_put: bool = False) -> None:
        self.fail_put = fail_put
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.deleted_objects: list[str] = []

    def put_object(
        self,
        *,
        object_key: str,
        content: bytes,
        content_type: str,
    ) -> None:
        if self.fail_put:
            raise RuntimeError("simulated S3 failure")
        self.objects[object_key] = (content, content_type)

    def get_object_info(self, *, object_key: str) -> S3ObjectInfo:
        content, _content_type = self.objects[object_key]
        return S3ObjectInfo(size_bytes=len(content))

    def delete_object(self, *, object_key: str) -> None:
        self.deleted_objects.append(object_key)
        self.objects.pop(object_key, None)


class FakeTrainingQueueClient:
    def __init__(self, *, fail_send: bool = False) -> None:
        self.fail_send = fail_send
        self.messages: list[dict[str, object]] = []

    def send_message(self, *, body: dict[str, object]) -> str:
        if self.fail_send:
            raise RuntimeError("simulated SQS failure")
        self.messages.append(body)
        return "message-id"


def override_source_upload_service(storage: FakeStorageClient) -> None:
    async def source_upload_service_override() -> AsyncIterator[SourceUploadService]:
        sessionmaker = get_sessionmaker()
        async with sessionmaker() as session:
            yield SourceUploadService(
                session,
                Settings(aws_s3_bucket="bucket"),
                storage=storage,
            )

    app.dependency_overrides[get_source_upload_service] = source_upload_service_override


def override_training_service(
    storage: FakeStorageClient,
    queue: FakeTrainingQueueClient,
) -> None:
    async def training_service_override() -> AsyncIterator[TrainingService]:
        sessionmaker = get_sessionmaker()
        async with sessionmaker() as session:
            yield TrainingService(
                session,
                Settings(
                    aws_s3_bucket="bucket",
                    training_queue_url="https://sqs.example.com/training",
                    training_callback_token="callback-secret",
                ),
                queue=queue,
                storage=storage,
            )

    app.dependency_overrides[get_training_service] = training_service_override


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


def test_source_presign_endpoint_is_removed() -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/source-files/presign", json={"files": []})
    assert response.status_code == 404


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
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    override_source_upload_service(storage)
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
            object_key = source["serverPath"]
            assert object_key.startswith(
                f"datasets/{source_upload_ids['user_id']}/{upload_payload['id']}/source/",
            )
            assert object_key.endswith("/founder-posts.md")
            assert storage.objects[object_key] == (
                b"# Founder posts\n\nTraining sample.",
                "text/markdown",
            )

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
        assert source_row["file_path_server"] == object_key
        assert source_row["file_size"] == len(b"# Founder posts\n\nTraining sample.")
        assert source_row["file_status"] == "uploaded"
    finally:
        clear_overrides()


def test_source_upload_converts_docx_to_markdown(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    override_source_upload_service(storage)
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
            assert storage.objects[source["serverPath"]] == (
                b"# Founder Voice\n\nWrite clearly.\n",
                "text/markdown",
            )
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
        assert storage.objects[source_row["file_path_server"]][0] == (
            b"# Founder Voice\n\nWrite clearly.\n"
        )
    finally:
        clear_overrides()


def test_source_upload_accepts_txt_and_normalizes_to_markdown(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    override_source_upload_service(storage)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/source/upload",
                data={"loraId": str(source_upload_ids["lora_id"])},
                files={"file": ("notes.txt", b"plain training text", "text/plain")},
            )
            assert response.status_code == 200
            source = response.json()["data"]["files"][0]
            assert source["filename"] == "notes.md"
            assert source["serverPath"].endswith("/notes.md")
            assert storage.objects[source["serverPath"]] == (
                b"plain training text",
                "text/markdown",
            )
    finally:
        clear_overrides()


def test_source_upload_rejects_file_over_five_megabytes(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    override_source_upload_service(storage)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/source/upload",
                data={"loraId": str(source_upload_ids["lora_id"])},
                files={
                    "file": (
                        "too-large.md",
                        b"x" * (5 * 1024 * 1024 + 1),
                        "text/markdown",
                    ),
                },
            )
            assert response.status_code == 413
            assert response.json()["error"]["code"] == "SOURCE_FILE_TOO_LARGE"
            assert storage.objects == {}
    finally:
        clear_overrides()


def test_source_upload_deduplicates_active_content(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    override_source_upload_service(storage)
    try:
        with TestClient(app) as client:
            for filename in ("first.md", "renamed.md"):
                response = client.post(
                    "/api/v1/source/upload",
                    data={"loraId": str(source_upload_ids["lora_id"])},
                    files={
                        "file": (filename, b"same normalized content", "text/markdown"),
                    },
                )
                assert response.status_code == 200
            payload = response.json()["data"]
            assert payload["fileCount"] == 1
            assert len(payload["files"]) == 1
            assert len(storage.objects) == 1

        source_count = async_run(
            fetchval(
                """
                select count(*)
                from source_files sf
                join source_file_lists sfl on sfl.id = sf.file_list_id
                where sfl.lora_id = $1 and sf.file_status = 'uploaded'
                """,
                source_upload_ids["lora_id"],
            ),
        )
        assert source_count == 1
    finally:
        clear_overrides()


def test_source_upload_enforces_total_training_size(
    source_upload_ids: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(source_upload_module, "MAX_TRAINING_SOURCE_BYTES", 10)
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    override_source_upload_service(storage)
    try:
        with TestClient(app) as client:
            first = client.post(
                "/api/v1/source/upload",
                data={"loraId": str(source_upload_ids["lora_id"])},
                files={"file": ("first.md", b"123456", "text/markdown")},
            )
            second = client.post(
                "/api/v1/source/upload",
                data={"loraId": str(source_upload_ids["lora_id"])},
                files={"file": ("second.md", b"abcdef", "text/markdown")},
            )
            assert first.status_code == 200
            assert second.status_code == 413
            assert second.json()["error"]["code"] == "SOURCE_DATASET_TOO_LARGE"
            assert len(storage.objects) == 1
    finally:
        clear_overrides()


def test_source_upload_rejects_unsupported_file_type(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    override_source_upload_service(storage)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/source/upload",
                data={"loraId": str(source_upload_ids["lora_id"])},
                files={"file": ("notes.pdf", b"not allowed", "application/pdf")},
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


def test_source_upload_reports_s3_failure_without_persisting_metadata(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient(fail_put=True)
    override_source_upload_service(storage)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/source/upload",
                data={"loraId": str(source_upload_ids["lora_id"])},
                files={"file": ("notes.md", b"training source", "text/markdown")},
            )
            assert response.status_code == 502
            assert response.json()["error"]["code"] == "SOURCE_UPLOAD_FAILED"

        file_list_count = async_run(
            fetchval(
                "select count(*) from source_file_lists where lora_id = $1",
                source_upload_ids["lora_id"],
            ),
        )
        assert file_list_count == 0
    finally:
        clear_overrides()


def test_uploaded_s3_source_can_be_submitted_to_sqs(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    queue = FakeTrainingQueueClient()
    override_source_upload_service(storage)
    override_training_service(storage, queue)
    try:
        with TestClient(app) as client:
            upload_data = None
            for index in range(3):
                upload_response = client.post(
                    "/api/v1/source/upload",
                    data={"loraId": str(source_upload_ids["lora_id"])},
                    files={
                        "file": (
                            f"notes-{index}.md",
                            f"training source {index}".encode(),
                            "text/markdown",
                        ),
                    },
                )
                assert upload_response.status_code == 200
                upload_data = upload_response.json()["data"]
            assert upload_data is not None
            object_keys = [source["serverPath"] for source in upload_data["files"]]

            training_response = client.post(
                (
                    f"/api/v1/styles/{source_upload_ids['set_id']}"
                    f"/versions/{source_upload_ids['lora_id']}/training-jobs"
                ),
                json={"sourceUploadBatchId": upload_data["id"]},
            )
            assert training_response.status_code == 200
            training_data = training_response.json()["data"]
            assert training_data["status"] == "queued"
            assert training_data["datasetS3Uri"] == (
                f"s3://bucket/datasets/{source_upload_ids['user_id']}"
                f"/{upload_data['id']}/processed.jsonl"
            )

        assert len(queue.messages) == 1
        assert queue.messages[0]["sourceObjectKeys"] == object_keys
        assert queue.messages[0]["datasetS3Uri"] == training_data["datasetS3Uri"]
    finally:
        clear_overrides()


def test_training_requires_at_least_three_uploaded_source_files(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    queue = FakeTrainingQueueClient()
    override_source_upload_service(storage)
    override_training_service(storage, queue)
    try:
        with TestClient(app) as client:
            upload_data = None
            for index in range(2):
                upload_response = client.post(
                    "/api/v1/source/upload",
                    data={"loraId": str(source_upload_ids["lora_id"])},
                    files={
                        "file": (
                            f"notes-{index}.md",
                            f"training source {index}".encode(),
                            "text/markdown",
                        ),
                    },
                )
                assert upload_response.status_code == 200
                upload_data = upload_response.json()["data"]
            assert upload_data is not None

            training_response = client.post(
                (
                    f"/api/v1/styles/{source_upload_ids['set_id']}"
                    f"/versions/{source_upload_ids['lora_id']}/training-jobs"
                ),
                json={"sourceUploadBatchId": upload_data["id"]},
            )
            assert training_response.status_code == 409
            assert training_response.json()["error"]["code"] == "SOURCE_FILES_REQUIRED"
            assert queue.messages == []
    finally:
        clear_overrides()


def test_queue_failure_keeps_job_and_outbox_for_idempotent_retry(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    queue = FakeTrainingQueueClient(fail_send=True)
    override_source_upload_service(storage)
    override_training_service(storage, queue)
    try:
        with TestClient(app) as client:
            upload_data = None
            for index in range(3):
                upload_response = client.post(
                    "/api/v1/source/upload",
                    data={"loraId": str(source_upload_ids["lora_id"])},
                    files={
                        "file": (
                            f"queue-{index}.md",
                            f"queue source {index}".encode(),
                            "text/markdown",
                        ),
                    },
                )
                assert upload_response.status_code == 200
                upload_data = upload_response.json()["data"]
            assert upload_data is not None

            submit_path = (
                f"/api/v1/styles/{source_upload_ids['set_id']}"
                f"/versions/{source_upload_ids['lora_id']}/training-jobs"
            )
            failed_submit = client.post(
                submit_path,
                json={"sourceUploadBatchId": upload_data["id"]},
            )
            assert failed_submit.status_code == 502
            assert failed_submit.json()["error"]["code"] == "TRAINING_QUEUE_SEND_FAILED"

            outbox_after_failure = async_run(
                fetchrow(
                    """
                    select tj.id as job_id, tj.status, o.published_at,
                           o.attempt_count, o.last_error
                    from training_jobs tj
                    join training_outbox o on o.job_id = tj.id
                    where tj.lora_id = $1
                    """,
                    source_upload_ids["lora_id"],
                ),
            )
            assert outbox_after_failure is not None
            assert outbox_after_failure["status"] == "queued"
            assert outbox_after_failure["published_at"] is None
            assert outbox_after_failure["attempt_count"] == 1
            assert "simulated SQS failure" in outbox_after_failure["last_error"]

            queue.fail_send = False
            retry_submit = client.post(
                submit_path,
                json={"sourceUploadBatchId": upload_data["id"]},
            )
            assert retry_submit.status_code == 200
            assert retry_submit.json()["data"]["jobId"] == str(
                outbox_after_failure["job_id"],
            )

        assert len(queue.messages) == 1
        published_at = async_run(
            fetchval(
                "select published_at from training_outbox where job_id = $1",
                outbox_after_failure["job_id"],
            ),
        )
        assert published_at is not None
    finally:
        clear_overrides()


def test_failed_training_deletes_s3_sources_keeps_metadata_and_reuses_job_on_retry(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    queue = FakeTrainingQueueClient()
    override_source_upload_service(storage)
    override_training_service(storage, queue)
    try:
        with TestClient(app) as client:
            upload_data = None
            for index in range(3):
                upload_response = client.post(
                    "/api/v1/source/upload",
                    data={"loraId": str(source_upload_ids["lora_id"])},
                    files={
                        "file": (
                            f"initial-{index}.md",
                            f"initial source {index}".encode(),
                            "text/markdown",
                        ),
                    },
                )
                assert upload_response.status_code == 200
                upload_data = upload_response.json()["data"]
            assert upload_data is not None
            initial_object_keys = set(storage.objects)

            first_submit = client.post(
                (
                    f"/api/v1/styles/{source_upload_ids['set_id']}"
                    f"/versions/{source_upload_ids['lora_id']}/training-jobs"
                ),
                json={"sourceUploadBatchId": upload_data["id"]},
            )
            assert first_submit.status_code == 200
            first_job = first_submit.json()["data"]

            failed_callback = client.post(
                f"/api/v1/internal/training-jobs/{first_job['jobId']}/status",
                headers={"X-Training-Callback-Token": "callback-secret"},
                json={
                    "status": "failed",
                    "errorMessage": "simulated worker failure",
                },
            )
            assert failed_callback.status_code == 200
            assert set(storage.deleted_objects) == initial_object_keys
            assert storage.objects == {}

            metadata_after_failure = client.get(
                f"/api/v1/source/metadata?loraId={source_upload_ids['lora_id']}",
            )
            assert metadata_after_failure.status_code == 200
            failed_files = metadata_after_failure.json()["data"]["files"]
            assert len(failed_files) == 3
            assert {source["status"] for source in failed_files} == {"deleted"}

            retry_upload_data = None
            for index in range(3):
                upload_response = client.post(
                    "/api/v1/source/upload",
                    data={"loraId": str(source_upload_ids["lora_id"])},
                    files={
                        "file": (
                            f"retry-{index}.txt",
                            f"replacement source {index}".encode(),
                            "text/plain",
                        ),
                    },
                )
                assert upload_response.status_code == 200
                retry_upload_data = upload_response.json()["data"]
            assert retry_upload_data is not None

            retry_submit = client.post(
                (
                    f"/api/v1/styles/{source_upload_ids['set_id']}"
                    f"/versions/{source_upload_ids['lora_id']}/training-jobs"
                ),
                json={"sourceUploadBatchId": retry_upload_data["id"]},
            )
            assert retry_submit.status_code == 200
            retry_job = retry_submit.json()["data"]
            assert retry_job["jobId"] == first_job["jobId"]
            assert retry_job["status"] == "queued"

        assert len(queue.messages) == 2
        assert queue.messages[0]["jobId"] == queue.messages[1]["jobId"]
        assert set(queue.messages[1]["sourceObjectKeys"]) == set(storage.objects)
        metadata_count = async_run(
            fetchval(
                """
                select count(*)
                from source_files sf
                join source_file_lists sfl on sfl.id = sf.file_list_id
                where sfl.lora_id = $1
                """,
                source_upload_ids["lora_id"],
            ),
        )
        assert metadata_count == 6
    finally:
        clear_overrides()


def test_canceled_worker_callback_cleans_sources_after_cooperative_cancel(
    source_upload_ids: dict[str, UUID],
) -> None:
    override_current_user(source_upload_ids["user_id"])
    storage = FakeStorageClient()
    queue = FakeTrainingQueueClient()
    override_source_upload_service(storage)
    override_training_service(storage, queue)
    try:
        with TestClient(app) as client:
            upload_data = None
            for index in range(3):
                upload_response = client.post(
                    "/api/v1/source/upload",
                    data={"loraId": str(source_upload_ids["lora_id"])},
                    files={
                        "file": (
                            f"cancel-{index}.md",
                            f"cancel source {index}".encode(),
                            "text/markdown",
                        ),
                    },
                )
                assert upload_response.status_code == 200
                upload_data = upload_response.json()["data"]
            assert upload_data is not None
            submitted = client.post(
                (
                    f"/api/v1/styles/{source_upload_ids['set_id']}"
                    f"/versions/{source_upload_ids['lora_id']}/training-jobs"
                ),
                json={"sourceUploadBatchId": upload_data["id"]},
            )
            assert submitted.status_code == 200
            job_id = submitted.json()["data"]["jobId"]
            initial_object_keys = set(storage.objects)

            canceled = client.post(f"/api/v1/training-jobs/{job_id}/cancel")
            assert canceled.status_code == 200
            assert canceled.json()["data"]["status"] == "canceled"
            worker_ack = client.post(
                f"/api/v1/internal/training-jobs/{job_id}/status",
                headers={"X-Training-Callback-Token": "callback-secret"},
                json={"status": "canceled", "instanceId": "i-cancel-test"},
            )
            assert worker_ack.status_code == 200
            assert worker_ack.json()["data"]["status"] == "canceled"

            metadata = client.get(
                f"/api/v1/source/metadata?loraId={source_upload_ids['lora_id']}",
            )
            assert metadata.status_code == 200
            assert {item["status"] for item in metadata.json()["data"]["files"]} == {
                "deleted",
            }

        assert storage.objects == {}
        assert set(storage.deleted_objects) == initial_object_keys
    finally:
        clear_overrides()
