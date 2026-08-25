"""Local-only FastAPI app with in-memory AWS adapters for browser smoke testing."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_source_upload_service, get_training_service
from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.main import create_app
from app.services.aws_clients import S3ObjectInfo
from app.services.source_upload_service import SourceUploadService
from app.services.training_service import TrainingService


class LocalObjectStorage:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.deleted_objects: list[str] = []

    def put_object(self, *, object_key: str, content: bytes, content_type: str) -> None:
        self.objects[object_key] = (content, content_type)

    def get_object_info(self, *, object_key: str) -> S3ObjectInfo:
        return S3ObjectInfo(size_bytes=len(self.objects[object_key][0]))

    def delete_object(self, *, object_key: str) -> None:
        self.deleted_objects.append(object_key)
        self.objects.pop(object_key, None)

    def delete_prefix(self, *, object_prefix: str) -> int:
        keys = [key for key in self.objects if key.startswith(object_prefix)]
        for key in keys:
            self.objects.pop(key, None)
        return len(keys)


class LocalTrainingQueue:
    def __init__(self) -> None:
        self.messages: list[dict[str, object]] = []

    def send_message(self, *, body: dict[str, object]) -> str:
        self.messages.append(body)
        return f"local-message-{len(self.messages)}"


settings = Settings(
    frontend_origin="http://127.0.0.1:13000",
    cors_allowed_origins="http://127.0.0.1:13000,http://localhost:13000",
    aws_dev_s3_bucket="local-e2e-bucket",
    aws_dev_training_queue_url="https://local.invalid/training",
    training_callback_token="local-e2e-callback",
    vllm_base_url="http://127.0.0.1:18081",
    session_cookie_secure=False,
)
storage = LocalObjectStorage()
queue = LocalTrainingQueue()
app = create_app(settings)
app.dependency_overrides[get_settings] = lambda: settings


async def source_service_override(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AsyncIterator[SourceUploadService]:
    yield SourceUploadService(db, settings, storage=storage)


async def training_service_override(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AsyncIterator[TrainingService]:
    yield TrainingService(db, settings, queue=queue, storage=storage)


app.dependency_overrides[get_source_upload_service] = source_service_override
app.dependency_overrides[get_training_service] = training_service_override


@app.get("/__test__/state")
async def get_local_e2e_state() -> dict[str, object]:
    return {
        "objectKeys": sorted(storage.objects),
        "deletedObjectKeys": list(storage.deleted_objects),
        "queueMessages": list(queue.messages),
    }
