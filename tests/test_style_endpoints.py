from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_style_service, get_training_service
from app.db.models.core import Lora, Model, Profile, SourceFile, TrainingJob, VoiceLoraSet
from app.main import app
from app.repositories.styles import StyleSummaryRow
from app.schemas.style import (
    CreateStyleRequest,
    CreateStyleVersionRequest,
    SubmitTrainingJobRequest,
    TrainingStatusCallbackRequest,
)
from app.services.style_service import CreatedStyle, StyleVersionDetails
from app.services.training_service import AcceptedTrainingStatus, SubmittedTrainingJob

USER_ID = uuid4()
MODEL_ID = uuid4()
STYLE_ID = uuid4()
VERSION_ID = uuid4()
SOURCE_ID = uuid4()
FILE_LIST_ID = uuid4()
JOB_ID = uuid4()
NOW = datetime(2026, 7, 1, 18, 0, tzinfo=UTC)


@dataclass
class FakeStyleService:
    create_style_payload: dict[str, object] | None = None
    create_version_payload: dict[str, object] | None = None
    activate_payload: dict[str, object] | None = None
    delete_style_payload: dict[str, object] | None = None
    delete_version_payload: dict[str, object] | None = None
    cancel_payload: dict[str, object] | None = None
    models: list[Model] = field(default_factory=list)
    style_summaries: list[StyleSummaryRow] = field(default_factory=list)
    versions: list[StyleVersionDetails] = field(default_factory=list)

    async def list_base_models(self) -> list[Model]:
        return self.models

    async def list_styles(self, *, user_id: UUID) -> list[StyleSummaryRow]:
        assert user_id == USER_ID
        return self.style_summaries

    async def create_style(self, *, user_id: UUID, payload: CreateStyleRequest) -> CreatedStyle:
        self.create_style_payload = {"user_id": user_id, "payload": payload}
        return CreatedStyle(style=make_style(), version=make_version_details())

    async def list_versions(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
    ) -> list[StyleVersionDetails]:
        assert user_id == USER_ID
        assert style_id == STYLE_ID
        return self.versions

    async def create_version(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        payload: CreateStyleVersionRequest,
    ) -> StyleVersionDetails:
        self.create_version_payload = {
            "user_id": user_id,
            "style_id": style_id,
            "payload": payload,
        }
        return make_version_details(display_version=payload.displayVersion or "V2")

    async def activate_version(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        version_id: UUID,
    ) -> tuple[UUID, UUID]:
        self.activate_payload = {
            "user_id": user_id,
            "style_id": style_id,
            "version_id": version_id,
        }
        return style_id, version_id

    async def delete_style(self, *, user_id: UUID, style_id: UUID) -> None:
        self.delete_style_payload = {"user_id": user_id, "style_id": style_id}

    async def delete_version(self, *, user_id: UUID, style_id: UUID, version_id: UUID) -> None:
        self.delete_version_payload = {
            "user_id": user_id,
            "style_id": style_id,
            "version_id": version_id,
        }

    async def cancel_training_job(self, *, user_id: UUID, job_id: UUID) -> TrainingJob:
        self.cancel_payload = {"user_id": user_id, "job_id": job_id}
        return make_training_job(status="canceled")


@dataclass
class FakeTrainingService:
    submit_payload: dict[str, object] | None = None
    callback_payload: dict[str, object] | None = None

    async def submit_training_job(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        version_id: UUID,
        payload: SubmitTrainingJobRequest,
    ) -> SubmittedTrainingJob:
        self.submit_payload = {
            "user_id": user_id,
            "style_id": style_id,
            "version_id": version_id,
            "payload": payload,
        }
        return SubmittedTrainingJob(
            job=make_training_job(status="queued"),
            dataset_s3_uri=f"s3://bucket/datasets/{USER_ID}/dataset/processed.jsonl",
            adapter_output_prefix=f"s3://bucket/adapters/{USER_ID}/{JOB_ID}/",
        )

    async def accept_status_callback(
        self,
        *,
        job_id: UUID,
        callback_token: str | None,
        payload: TrainingStatusCallbackRequest,
    ) -> AcceptedTrainingStatus:
        self.callback_payload = {
            "job_id": job_id,
            "callback_token": callback_token,
            "payload": payload,
        }
        return AcceptedTrainingStatus(job_id=job_id, status=payload.status, accepted=True)


def make_model() -> Model:
    return Model(
        id=MODEL_ID,
        model_name="qwen7b-v2",
        provider_model_id="provider-qwen7b-v2",
        max_content=8192,
        max_output=2048,
        model_status="active",
        created_at=NOW,
        updated_at=NOW,
    )


def make_style(*, active_lora_id: UUID | None = None) -> VoiceLoraSet:
    return VoiceLoraSet(
        id=STYLE_ID,
        user_id=USER_ID,
        active_lora_id=active_lora_id,
        set_name="Founder LinkedIn",
        set_status="active",
        created_at=NOW,
        updated_at=NOW,
    )


def make_lora(*, display_version: str = "V1", status: str = "created") -> Lora:
    return Lora(
        id=VERSION_ID,
        set_id=STYLE_ID,
        base_model_id=MODEL_ID,
        base_model_name="qwen7b-v2",
        version=1,
        lora_name=display_version,
        display_version=display_version,
        lora_status=status,
        description="Original voice",
        save_path=None,
        created_at=NOW,
        updated_at=NOW,
    )


def make_source() -> SourceFile:
    return SourceFile(
        id=SOURCE_ID,
        file_list_id=FILE_LIST_ID,
        file_name="founder-posts.md",
        file_size=12345,
        file_status="uploaded",
        upload_time=NOW,
    )


def make_training_job(*, status: str = "running") -> TrainingJob:
    return TrainingJob(
        id=JOB_ID,
        lora_id=VERSION_ID,
        model_id=MODEL_ID,
        gpu_job_id="gpu-job-1",
        status=status,
        created_at=NOW,
    )


def make_version_details(
    *,
    display_version: str = "V1",
    status: str = "created",
) -> StyleVersionDetails:
    return StyleVersionDetails(
        lora=make_lora(display_version=display_version, status=status),
        sources=[make_source()],
        training_job=None,
    )


async def fake_current_user() -> Profile:
    return Profile(id=USER_ID, email="user@example.com")


def override_dependencies(fake_service: FakeStyleService) -> None:
    app.dependency_overrides[get_current_user] = fake_current_user
    app.dependency_overrides[get_style_service] = lambda: fake_service


def clear_overrides() -> None:
    app.dependency_overrides.clear()


def test_list_base_models_returns_active_catalog() -> None:
    fake_service = FakeStyleService(models=[make_model()])
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.get("/api/v1/base-models")

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"] == [
        {
            "id": str(MODEL_ID),
            "name": "qwen7b-v2",
            "providerModelId": "provider-qwen7b-v2",
            "maxContext": 8192,
            "maxOutput": 2048,
            "status": "active",
        },
    ]


def test_list_styles_returns_sidebar_summaries() -> None:
    style = make_style(active_lora_id=VERSION_ID)
    fake_service = FakeStyleService(
        style_summaries=[
            StyleSummaryRow(
                style=style,
                version_count=3,
                sidebar_status="training",
                last_activity_at=NOW,
            ),
        ],
    )
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.get("/api/v1/styles")

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"][0] == {
        "id": str(STYLE_ID),
        "name": "Founder LinkedIn",
        "activeVersionId": str(VERSION_ID),
        "sidebarStatus": "training",
        "lastActivityAt": "2026-07-01T18:00:00Z",
        "versionCount": 3,
    }


def test_create_style_delegates_to_style_service() -> None:
    fake_service = FakeStyleService()
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/styles",
        json={
            "name": "Founder LinkedIn",
            "initialVersion": {
                "baseModelId": str(MODEL_ID),
                "displayVersion": "V1",
                "shortDescription": "Original voice",
            },
        },
    )

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"]["version"]["status"] == "created"
    assert fake_service.create_style_payload is not None
    payload = fake_service.create_style_payload["payload"]
    assert isinstance(payload, CreateStyleRequest)
    assert payload.name == "Founder LinkedIn"


def test_version_routes_use_style_service() -> None:
    fake_service = FakeStyleService(versions=[make_version_details()])
    override_dependencies(fake_service)
    client = TestClient(app)

    list_response = client.get(f"/api/v1/styles/{STYLE_ID}/versions")
    create_response = client.post(
        f"/api/v1/styles/{STYLE_ID}/versions",
        json={
            "baseModelId": str(MODEL_ID),
            "displayVersion": "V2",
        },
    )
    activate_response = client.post(
        f"/api/v1/styles/{STYLE_ID}/versions/{VERSION_ID}/activate",
    )
    delete_response = client.delete(f"/api/v1/styles/{STYLE_ID}/versions/{VERSION_ID}")

    clear_overrides()
    assert list_response.status_code == 200
    assert list_response.json()["data"][0]["displayVersion"] == "V1"
    assert create_response.status_code == 200
    assert create_response.json()["data"]["displayVersion"] == "V2"
    assert activate_response.status_code == 200
    assert activate_response.json()["data"] == {
        "styleId": str(STYLE_ID),
        "activeVersionId": str(VERSION_ID),
    }
    assert delete_response.status_code == 200
    assert delete_response.json() == {"ok": True}
    assert fake_service.create_version_payload is not None
    assert fake_service.activate_payload is not None
    assert fake_service.delete_version_payload is not None


def test_delete_style_and_cancel_training_job_routes() -> None:
    fake_service = FakeStyleService()
    override_dependencies(fake_service)
    client = TestClient(app)

    delete_response = client.delete(f"/api/v1/styles/{STYLE_ID}")
    cancel_response = client.post(f"/api/v1/training-jobs/{JOB_ID}/cancel")

    clear_overrides()
    assert delete_response.status_code == 200
    assert delete_response.json() == {"ok": True}
    assert cancel_response.status_code == 200
    assert cancel_response.json()["data"] == {
        "jobId": str(JOB_ID),
        "status": "canceled",
    }
    assert fake_service.delete_style_payload == {"user_id": USER_ID, "style_id": STYLE_ID}
    assert fake_service.cancel_payload == {"user_id": USER_ID, "job_id": JOB_ID}


def test_submit_training_job_route_delegates_to_training_service() -> None:
    fake_style_service = FakeStyleService()
    fake_training_service = FakeTrainingService()
    override_dependencies(fake_style_service)
    app.dependency_overrides[get_training_service] = lambda: fake_training_service
    client = TestClient(app)

    response = client.post(
        f"/api/v1/styles/{STYLE_ID}/versions/{VERSION_ID}/training-jobs",
        json={"sourceUploadBatchId": str(FILE_LIST_ID)},
    )

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"] == {
        "jobId": str(JOB_ID),
        "status": "queued",
        "datasetS3Uri": f"s3://bucket/datasets/{USER_ID}/dataset/processed.jsonl",
        "adapterOutputPrefix": f"s3://bucket/adapters/{USER_ID}/{JOB_ID}/",
    }
    assert fake_training_service.submit_payload is not None
    assert fake_training_service.submit_payload["user_id"] == USER_ID
    assert fake_training_service.submit_payload["style_id"] == STYLE_ID
    assert fake_training_service.submit_payload["version_id"] == VERSION_ID


def test_training_status_callback_route_uses_internal_token_header() -> None:
    fake_training_service = FakeTrainingService()
    app.dependency_overrides[get_training_service] = lambda: fake_training_service
    client = TestClient(app)

    response = client.post(
        f"/api/v1/internal/training-jobs/{JOB_ID}/status",
        headers={"X-Training-Callback-Token": "callback-secret"},
        json={
            "status": "running",
            "instanceId": "i-123",
            "progressPct": 42.5,
            "trainingLogPath": f"s3://bucket/training-logs/{JOB_ID}/stdout.log",
        },
    )

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"] == {
        "jobId": str(JOB_ID),
        "status": "running",
        "accepted": True,
    }
    assert fake_training_service.callback_payload is not None
    assert fake_training_service.callback_payload["job_id"] == JOB_ID
    assert fake_training_service.callback_payload["callback_token"] == "callback-secret"


def test_success_callback_rejects_invalid_artifact_hash_shape() -> None:
    fake_training_service = FakeTrainingService()
    app.dependency_overrides[get_training_service] = lambda: fake_training_service
    client = TestClient(app)

    response = client.post(
        f"/api/v1/internal/training-jobs/{JOB_ID}/status",
        headers={"X-Training-Callback-Token": "callback-secret"},
        json={
            "status": "succeeded",
            "adapterS3Uri": f"s3://bucket/adapters/{USER_ID}/{JOB_ID}/v1/",
            "artifactVersion": "v1",
            "artifactSha256": "not-a-sha256",
        },
    )

    clear_overrides()
    assert response.status_code == 422
    assert fake_training_service.callback_payload is None
