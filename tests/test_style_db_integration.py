from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Coroutine, Iterator
from pathlib import Path
from typing import Any, TypeVar
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_style_service, get_training_service
from app.core.config import Settings
from app.db.models.core import Profile
from app.db.session import get_sessionmaker
from app.main import app
from app.services.aws_clients import S3ObjectInfo
from app.services.style_service import StyleService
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
def style_user() -> Iterator[dict[str, UUID]]:
    ids = {
        "user_id": uuid4(),
        "model_id": uuid4(),
    }
    unique = ids["user_id"].hex
    async_run(
        execute(
            """
            insert into user_profiles (id, email, name)
            values ($1, $2, $3)
            """,
            ids["user_id"],
            f"style-{unique}@example.com",
            "Style DB Test",
        ),
    )
    async_run(
        execute(
            """
            insert into models (id, model_name, provider_model_id, max_content, max_output)
            values ($1, $2, $3, 8192, 2048)
            """,
            ids["model_id"],
            f"style-model-{unique}",
            f"provider-style-model-{unique}",
        ),
    )
    try:
        yield ids
    finally:
        async_run(
            execute(
                """
                update voice_lora_sets
                set active_lora_id = null
                where user_id = $1
                """,
                ids["user_id"],
            ),
        )
        async_run(execute("delete from voice_lora_sets where user_id = $1", ids["user_id"]))
        async_run(execute("delete from models where id = $1", ids["model_id"]))
        async_run(execute("delete from user_profiles where id = $1", ids["user_id"]))


def override_current_user(user_id: UUID) -> None:
    async def fake_current_user() -> Profile:
        return Profile(id=user_id, email=f"{user_id.hex}@example.com")

    app.dependency_overrides[get_current_user] = fake_current_user


def clear_overrides() -> None:
    app.dependency_overrides.clear()


class FakeStorageClient:
    def __init__(self) -> None:
        self.deleted_objects: list[str] = []
        self.deleted_prefixes: list[str] = []
        self.fail_prefix_delete = False

    def put_object(
        self,
        *,
        object_key: str,
        content: bytes,
        content_type: str,
    ) -> None:
        _ = object_key, content, content_type

    def get_object_info(self, *, object_key: str) -> S3ObjectInfo:
        _ = object_key
        return S3ObjectInfo(size_bytes=123)

    def delete_object(self, *, object_key: str) -> None:
        self.deleted_objects.append(object_key)

    def delete_prefix(self, *, object_prefix: str) -> int:
        self.deleted_prefixes.append(object_prefix)
        if self.fail_prefix_delete:
            raise RuntimeError("simulated prefix deletion failure")
        return 5


def create_style(client: TestClient, *, model_id: UUID, name: str = "Founder LinkedIn") -> dict:
    response = client.post(
        "/api/v1/styles",
        json={
            "name": name,
            "initialVersion": {
                "baseModelId": str(model_id),
                "displayVersion": "V1",
                "shortDescription": "Original voice",
                "constraints": "Keep paragraphs concise.",
                "remarks": "Initial founder corpus.",
            },
        },
    )
    assert response.status_code == 200
    return response.json()["data"]


def test_create_style_and_version_persist_to_local_database(
    style_user: dict[str, UUID],
) -> None:
    override_current_user(style_user["user_id"])
    try:
        with TestClient(app) as client:
            created = create_style(client, model_id=style_user["model_id"])
            style = created["style"]
            first_version = created["version"]

            assert first_version["status"] == "created"
            assert first_version["displayVersion"] == "V1"
            assert first_version["sources"] == []
            assert first_version["constraints"] == "Keep paragraphs concise."
            assert first_version["remarks"] == "Initial founder corpus."

            style_row = async_run(
                fetchrow(
                    """
                    select id, user_id, set_name, set_status, active_lora_id
                    from voice_lora_sets
                    where id = $1
                    """,
                    UUID(style["id"]),
                ),
            )
            assert style_row is not None
            assert style_row["user_id"] == style_user["user_id"]
            assert style_row["set_name"] == "Founder LinkedIn"
            assert style_row["set_status"] == "active"
            assert style_row["active_lora_id"] is None

            lora_row = async_run(
                fetchrow(
                    """
                    select id, version, display_version, lora_status, constraints, remarks
                    from loras
                    where id = $1
                    """,
                    UUID(first_version["id"]),
                ),
            )
            assert lora_row is not None
            assert lora_row["version"] == 1
            assert lora_row["display_version"] == "V1"
            assert lora_row["lora_status"] == "created"
            assert lora_row["constraints"] == "Keep paragraphs concise."
            assert lora_row["remarks"] == "Initial founder corpus."

            source_count = async_run(
                fetchval(
                    """
                    select count(*)
                    from source_file_lists sfl
                    join source_files sf on sf.file_list_id = sfl.id
                    where sfl.lora_id = $1
                    """,
                    UUID(first_version["id"]),
                ),
            )
            assert source_count == 0

            create_version = client.post(
                f"/api/v1/styles/{style['id']}/versions",
                json={
                    "baseModelId": str(style_user["model_id"]),
                    "basedOnVersionId": first_version["id"],
                    "displayVersion": "V2",
                    "shortDescription": "Launch posts",
                    "constraints": "Use one clear call to action.",
                    "remarks": "Manual V2 notes.",
                },
            )
            assert create_version.status_code == 200
            second_version = create_version.json()["data"]
            assert second_version["displayVersion"] == "V2"
            assert second_version["status"] == "created"
            assert second_version["basedOnVersionId"] == first_version["id"]
            assert second_version["constraints"] == "Use one clear call to action."
            assert second_version["remarks"] == "Manual V2 notes."

            version_rows = async_run(
                fetchval("select count(*) from loras where set_id = $1", UUID(style["id"])),
            )
            max_version = async_run(
                fetchval("select max(version) from loras where set_id = $1", UUID(style["id"])),
            )
            assert version_rows == 2
            assert max_version == 2

            list_versions = client.get(f"/api/v1/styles/{style['id']}/versions")
            assert list_versions.status_code == 200
            assert {item["displayVersion"] for item in list_versions.json()["data"]} == {"V1", "V2"}
            listed_second = next(
                item for item in list_versions.json()["data"] if item["displayVersion"] == "V2"
            )
            assert listed_second["basedOnVersionId"] == first_version["id"]
            assert listed_second["constraints"] == "Use one clear call to action."
            assert listed_second["remarks"] == "Manual V2 notes."
    finally:
        clear_overrides()


def test_activate_requires_succeeded_and_writes_active_lora_id(
    style_user: dict[str, UUID],
) -> None:
    override_current_user(style_user["user_id"])
    try:
        with TestClient(app) as client:
            created = create_style(client, model_id=style_user["model_id"], name="Activation")
            style_id = UUID(created["style"]["id"])
            version_id = UUID(created["version"]["id"])

            not_ready = client.post(f"/api/v1/styles/{style_id}/versions/{version_id}/activate")
            assert not_ready.status_code == 409
            assert not_ready.json()["error"]["code"] == "STYLE_VERSION_NOT_READY"

            async_run(
                execute("update loras set lora_status = 'succeeded' where id = $1", version_id),
            )
            activated = client.post(f"/api/v1/styles/{style_id}/versions/{version_id}/activate")
            assert activated.status_code == 200
            assert activated.json()["data"] == {
                "styleId": str(style_id),
                "activeVersionId": str(version_id),
            }

            active_lora_id = async_run(
                fetchval("select active_lora_id from voice_lora_sets where id = $1", style_id),
            )
            assert active_lora_id == version_id
    finally:
        clear_overrides()


def test_cancel_training_job_updates_job_and_lora_status(
    style_user: dict[str, UUID],
) -> None:
    override_current_user(style_user["user_id"])
    try:
        with TestClient(app) as client:
            created = create_style(client, model_id=style_user["model_id"], name="Cancelable")
            version_id = UUID(created["version"]["id"])
            job_id = uuid4()
            async_run(
                execute(
                    """
                    update loras
                    set lora_status = 'running'
                    where id = $1
                    """,
                    version_id,
                ),
            )
            async_run(
                execute(
                    """
                    insert into training_jobs (id, lora_id, model_id, gpu_job_id, status)
                    values ($1, $2, $3, $4, 'running')
                    """,
                    job_id,
                    version_id,
                    style_user["model_id"],
                    "gpu-job-style-test",
                ),
            )

            response = client.post(f"/api/v1/training-jobs/{job_id}/cancel")
            assert response.status_code == 200
            assert response.json()["data"] == {
                "jobId": str(job_id),
                "status": "canceled",
            }

            stored = async_run(
                fetchrow(
                    """
                    select tj.status as job_status, l.lora_status, tj.ended_at
                    from training_jobs tj
                    join loras l on l.id = tj.lora_id
                    where tj.id = $1
                    """,
                    job_id,
                ),
            )
            assert stored is not None
            assert stored["job_status"] == "canceled"
            assert stored["lora_status"] == "canceled"
            assert stored["ended_at"] is not None
    finally:
        clear_overrides()


def test_training_success_callback_deletes_s3_source_objects_but_keeps_metadata(
    style_user: dict[str, UUID],
) -> None:
    override_current_user(style_user["user_id"])
    fake_storage = FakeStorageClient()

    async def training_service_override() -> AsyncIterator[TrainingService]:
        sessionmaker = get_sessionmaker()
        async with sessionmaker() as session:
            yield TrainingService(
                session,
                Settings(
                    aws_s3_bucket="bucket",
                    training_callback_token="callback-secret",
                ),
                storage=fake_storage,
            )

    app.dependency_overrides[get_training_service] = training_service_override
    try:
        with TestClient(app) as client:
            created = create_style(client, model_id=style_user["model_id"], name="Callback")
            version_id = UUID(created["version"]["id"])
            source_id = uuid4()
            job_id = uuid4()
            file_list_id = uuid4()
            async_run(
                execute(
                    """
                    insert into source_file_lists (id, lora_id, file_count)
                    values ($1, $2, 1)
                    """,
                    file_list_id,
                    version_id,
                ),
            )
            object_key = f"datasets/{style_user['user_id']}/{uuid4()}/source/{source_id}/founder.md"
            artifact_sha256 = "a" * 64
            adapter_uri = f"s3://bucket/adapters/{style_user['user_id']}/{job_id}/v1/"
            adapter_output_prefix = f"s3://bucket/adapters/{style_user['user_id']}/{job_id}/"
            async_run(
                execute(
                    """
                    insert into source_files (
                        id,
                        file_list_id,
                        file_name,
                        file_path_server,
                        file_size,
                        file_status
                    )
                    values ($1, $2, 'founder.md', $3, 123, 'uploaded')
                    """,
                    source_id,
                    file_list_id,
                    object_key,
                ),
            )
            async_run(
                execute(
                    """
                    update loras
                    set lora_status = 'running'
                    where id = $1
                    """,
                    version_id,
                ),
            )
            async_run(
                execute(
                    """
                    insert into training_jobs (
                        id,
                        lora_id,
                        model_id,
                        status,
                        dataset_s3_uri,
                        adapter_s3_uri,
                        checkpoint_prefix,
                        training_log_path
                    )
                    values ($1, $2, $3, 'running', $4, $5, $6, $7)
                    """,
                    job_id,
                    version_id,
                    style_user["model_id"],
                    f"s3://bucket/datasets/{style_user['user_id']}/dataset/processed.jsonl",
                    adapter_output_prefix,
                    f"s3://bucket/checkpoints/{job_id}/",
                    f"s3://bucket/training-logs/{job_id}/",
                ),
            )

            success_payload = {
                "status": "succeeded",
                "adapterS3Uri": adapter_uri,
                "artifactVersion": "v1",
                "artifactSha256": artifact_sha256,
                "trainingLogPath": f"s3://bucket/training-logs/{job_id}/stdout.log",
                "metricsS3Uri": f"s3://bucket/training-logs/{job_id}/metrics.json",
            }
            callback_url = f"/api/v1/internal/training-jobs/{job_id}/status"
            callback_headers = {"X-Training-Callback-Token": "callback-secret"}
            response = client.post(
                callback_url,
                headers=callback_headers,
                json=success_payload,
            )
            assert response.status_code == 200
            assert response.json()["data"] == {
                "jobId": str(job_id),
                "status": "succeeded",
                "accepted": True,
            }
            repeated = client.post(
                callback_url,
                headers=callback_headers,
                json=success_payload,
            )
            assert repeated.status_code == 200
            conflicting = client.post(
                callback_url,
                headers=callback_headers,
                json={**success_payload, "artifactSha256": "d" * 64},
            )
            assert conflicting.status_code == 409
            assert conflicting.json()["error"]["code"] == "TRAINING_ARTIFACT_CONFLICT"

            stored = async_run(
                fetchrow(
                    """
                    select
                        tj.status as job_status,
                        tj.adapter_s3_uri,
                        tj.artifact_version as job_artifact_version,
                        tj.artifact_sha256 as job_artifact_sha256,
                        l.lora_status,
                        l.save_path,
                        l.artifact_version as lora_artifact_version,
                        l.artifact_sha256 as lora_artifact_sha256,
                        sf.file_status,
                        sf.deleted_at
                    from training_jobs tj
                    join loras l on l.id = tj.lora_id
                    join source_file_lists sfl on sfl.lora_id = l.id
                    join source_files sf on sf.file_list_id = sfl.id
                    where tj.id = $1 and sf.id = $2
                    """,
                    job_id,
                    source_id,
                ),
            )
            assert stored is not None
            assert stored["job_status"] == "succeeded"
            assert stored["adapter_s3_uri"] == adapter_uri
            assert stored["job_artifact_version"] == "v1"
            assert stored["job_artifact_sha256"] == artifact_sha256
            assert stored["lora_status"] == "succeeded"
            assert stored["save_path"] == adapter_uri
            assert stored["lora_artifact_version"] == "v1"
            assert stored["lora_artifact_sha256"] == artifact_sha256
            assert stored["file_status"] == "deleted"
            assert stored["deleted_at"] is not None
            assert fake_storage.deleted_objects == [object_key]
    finally:
        clear_overrides()


def test_delete_version_enqueues_and_completes_exact_artifact_prefix_cleanup(
    style_user: dict[str, UUID],
) -> None:
    override_current_user(style_user["user_id"])
    fake_storage = FakeStorageClient()

    async def style_service_override() -> AsyncIterator[StyleService]:
        sessionmaker = get_sessionmaker()
        async with sessionmaker() as session:
            yield StyleService(
                session,
                Settings(aws_s3_bucket="bucket"),
                storage=fake_storage,
            )

    app.dependency_overrides[get_style_service] = style_service_override
    try:
        with TestClient(app) as client:
            created = create_style(
                client,
                model_id=style_user["model_id"],
                name="Artifact Cleanup",
            )
            style_id = UUID(created["style"]["id"])
            version_id = UUID(created["version"]["id"])
            job_id = uuid4()
            artifact_prefix = f"adapters/{style_user['user_id']}/{job_id}/v1/"
            artifact_uri = f"s3://bucket/{artifact_prefix}"
            async_run(
                execute(
                    """
                    update loras
                    set lora_status = 'succeeded',
                        save_path = $2,
                        artifact_version = 'v1',
                        artifact_sha256 = $3
                    where id = $1
                    """,
                    version_id,
                    artifact_uri,
                    "b" * 64,
                ),
            )
            async_run(
                execute(
                    """
                    insert into training_jobs (
                        id,
                        lora_id,
                        model_id,
                        status,
                        adapter_s3_uri,
                        artifact_version,
                        artifact_sha256
                    )
                    values ($1, $2, $3, 'succeeded', $4, 'v1', $5)
                    """,
                    job_id,
                    version_id,
                    style_user["model_id"],
                    artifact_uri,
                    "b" * 64,
                ),
            )

            response = client.delete(
                f"/api/v1/styles/{style_id}/versions/{version_id}",
            )
            assert response.status_code == 200
            assert fake_storage.deleted_prefixes == [artifact_prefix]

            cleanup = async_run(
                fetchrow(
                    """
                    select completed_at, attempt_count, last_error
                    from artifact_cleanup_outbox
                    where lora_id = $1
                    """,
                    version_id,
                ),
            )
            assert cleanup is not None
            assert cleanup["completed_at"] is not None
            assert cleanup["attempt_count"] == 1
            assert cleanup["last_error"] is None
    finally:
        clear_overrides()


def test_failed_artifact_cleanup_remains_pending_and_can_be_retried(
    style_user: dict[str, UUID],
) -> None:
    override_current_user(style_user["user_id"])
    fake_storage = FakeStorageClient()
    fake_storage.fail_prefix_delete = True

    async def style_service_override() -> AsyncIterator[StyleService]:
        sessionmaker = get_sessionmaker()
        async with sessionmaker() as session:
            yield StyleService(
                session,
                Settings(aws_s3_bucket="bucket"),
                storage=fake_storage,
            )

    app.dependency_overrides[get_style_service] = style_service_override
    try:
        with TestClient(app) as client:
            created = create_style(
                client,
                model_id=style_user["model_id"],
                name="Artifact Cleanup Retry",
            )
            style_id = UUID(created["style"]["id"])
            version_id = UUID(created["version"]["id"])
            job_id = uuid4()
            artifact_prefix = f"adapters/{style_user['user_id']}/{job_id}/v2/"
            artifact_uri = f"s3://bucket/{artifact_prefix}"
            async_run(
                execute(
                    """
                    update loras
                    set lora_status = 'succeeded',
                        save_path = $2,
                        artifact_version = 'v2',
                        artifact_sha256 = $3
                    where id = $1
                    """,
                    version_id,
                    artifact_uri,
                    "c" * 64,
                ),
            )
            async_run(
                execute(
                    """
                    insert into training_jobs (
                        id,
                        lora_id,
                        model_id,
                        status,
                        adapter_s3_uri,
                        artifact_version,
                        artifact_sha256
                    )
                    values ($1, $2, $3, 'succeeded', $4, 'v2', $5)
                    """,
                    job_id,
                    version_id,
                    style_user["model_id"],
                    artifact_uri,
                    "c" * 64,
                ),
            )

            response = client.delete(
                f"/api/v1/styles/{style_id}/versions/{version_id}",
            )
            assert response.status_code == 200

            pending = async_run(
                fetchrow(
                    """
                    select completed_at, attempt_count, last_error
                    from artifact_cleanup_outbox
                    where lora_id = $1
                    """,
                    version_id,
                ),
            )
            assert pending is not None
            assert pending["completed_at"] is None
            assert pending["attempt_count"] == 1
            assert "simulated prefix deletion failure" in pending["last_error"]

            fake_storage.fail_prefix_delete = False
            retry_trigger = create_style(
                client,
                model_id=style_user["model_id"],
                name="Artifact Cleanup Retry Trigger",
            )
            retry_style_id = UUID(retry_trigger["style"]["id"])
            retry_response = client.delete(f"/api/v1/styles/{retry_style_id}")
            assert retry_response.status_code == 200

            completed = async_run(
                fetchrow(
                    """
                    select completed_at, attempt_count, last_error
                    from artifact_cleanup_outbox
                    where lora_id = $1
                    """,
                    version_id,
                ),
            )
            assert completed is not None
            assert completed["completed_at"] is not None
            assert completed["attempt_count"] == 2
            assert completed["last_error"] is None
    finally:
        clear_overrides()


def test_delete_style_and_version_are_soft_deletes(
    style_user: dict[str, UUID],
) -> None:
    override_current_user(style_user["user_id"])
    try:
        with TestClient(app) as client:
            created = create_style(client, model_id=style_user["model_id"], name="Soft Delete")
            style_id = UUID(created["style"]["id"])
            version_id = UUID(created["version"]["id"])

            delete_version = client.delete(f"/api/v1/styles/{style_id}/versions/{version_id}")
            assert delete_version.status_code == 200
            assert delete_version.json() == {"ok": True}

            deleted_version_status = async_run(
                fetchval("select lora_status from loras where id = $1", version_id),
            )
            row_still_exists = async_run(
                fetchval("select count(*) from loras where id = $1", version_id),
            )
            assert deleted_version_status == "deleted"
            assert row_still_exists == 1

            created_style = create_style(
                client,
                model_id=style_user["model_id"],
                name="Soft Delete Whole Style",
            )
            delete_style_id = UUID(created_style["style"]["id"])
            delete_style_version_id = UUID(created_style["version"]["id"])

            delete_style = client.delete(f"/api/v1/styles/{delete_style_id}")
            assert delete_style.status_code == 200
            assert delete_style.json() == {"ok": True}

            style_status = async_run(
                fetchval("select set_status from voice_lora_sets where id = $1", delete_style_id),
            )
            version_status = async_run(
                fetchval("select lora_status from loras where id = $1", delete_style_version_id),
            )
            style_row_count = async_run(
                fetchval("select count(*) from voice_lora_sets where id = $1", delete_style_id),
            )
            version_row_count = async_run(
                fetchval("select count(*) from loras where id = $1", delete_style_version_id),
            )
            assert style_status == "deleted"
            assert version_status == "deleted"
            assert style_row_count == 1
            assert version_row_count == 1
    finally:
        clear_overrides()
