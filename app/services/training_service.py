from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models.core import TrainingJob
from app.repositories.training import TrainingRepository
from app.schemas.style import SubmitTrainingJobRequest, TrainingStatusCallbackRequest
from app.services.aws_clients import ObjectStorageClient, TrainingQueueClient

TERMINAL_JOB_STATUSES = {"succeeded", "failed", "canceled"}


@dataclass(frozen=True)
class SubmittedTrainingJob:
    job: TrainingJob
    dataset_s3_uri: str
    adapter_output_prefix: str


@dataclass(frozen=True)
class AcceptedTrainingStatus:
    job_id: UUID
    status: str
    accepted: bool


class TrainingService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        queue: TrainingQueueClient | None = None,
        storage: ObjectStorageClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.queue = queue
        self.storage = storage
        self.training = TrainingRepository(db)

    async def submit_training_job(
        self,
        *,
        user_id: UUID,
        style_id: UUID,
        version_id: UUID,
        payload: SubmitTrainingJobRequest,
    ) -> SubmittedTrainingJob:
        row = await self.training.get_owned_version(
            user_id=user_id,
            style_id=style_id,
            version_id=version_id,
        )
        if row is None:
            raise AppError(
                "STYLE_VERSION_NOT_FOUND",
                "Style version was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        lora, _style = row
        existing_job = await self.training.get_training_job_for_lora(lora_id=lora.id)
        if existing_job is not None and existing_job.status in {
            "queued",
            "running",
            "succeeded",
        }:
            return SubmittedTrainingJob(
                job=existing_job,
                dataset_s3_uri=self._require_job_uri(
                    existing_job.dataset_s3_uri,
                    field_name="dataset_s3_uri",
                ),
                adapter_output_prefix=self._require_job_uri(
                    existing_job.adapter_s3_uri,
                    field_name="adapter_s3_uri",
                ),
            )
        if existing_job is not None and existing_job.status == "canceled":
            raise AppError(
                "TRAINING_JOB_ALREADY_CANCELED",
                "Canceled training jobs cannot be resubmitted.",
                status_code=status.HTTP_409_CONFLICT,
            )
        if lora.lora_status not in {"created", "failed"}:
            raise AppError(
                "STYLE_VERSION_NOT_TRAINABLE",
                "Only created or failed style versions can be submitted for training.",
                status_code=status.HTTP_409_CONFLICT,
            )

        source_files = await self.training.list_source_files_for_lora(lora_id=lora.id)
        if not source_files:
            raise AppError(
                "SOURCE_FILES_REQUIRED",
                "Training requires completed source uploads.",
                status_code=status.HTTP_409_CONFLICT,
            )
        dataset_id = self._dataset_id_from_object_key(source_files[0].file_path_server)
        batch_id = payload.sourceUploadBatchId
        if batch_id is not None and str(batch_id) != dataset_id:
            raise AppError(
                "SOURCE_UPLOAD_BATCH_MISMATCH",
                "Training source upload batch does not match the completed source metadata.",
                status_code=status.HTTP_409_CONFLICT,
            )

        bucket = self._require_bucket()
        dataset_s3_uri = f"s3://{bucket}/datasets/{user_id}/{dataset_id}/processed.jsonl"
        now = datetime.now(UTC)
        job_id = existing_job.id if existing_job is not None else uuid4()
        adapter_prefix = f"s3://{bucket}/adapters/{user_id}/{job_id}/"
        training_log_prefix = f"s3://{bucket}/training-logs/{job_id}/"
        checkpoint_prefix = f"s3://{bucket}/checkpoints/{job_id}/"
        if existing_job is None:
            job = await self.training.create_training_job(
                job_id=job_id,
                lora_id=lora.id,
                model_id=lora.base_model_id,
                status="queued",
                queued_at=now,
                dataset_s3_uri=dataset_s3_uri,
                adapter_s3_uri=adapter_prefix,
                checkpoint_prefix=checkpoint_prefix,
                training_log_path=training_log_prefix,
            )
            await self.training.set_lora_status(lora_id=lora.id, status="queued", save_path=None)
        else:
            job = existing_job
            await self.training.set_job_queued(
                job_id=job.id,
                lora_id=lora.id,
                queued_at=now,
                dataset_s3_uri=dataset_s3_uri,
                adapter_s3_uri=adapter_prefix,
                checkpoint_prefix=checkpoint_prefix,
                training_log_path=training_log_prefix,
            )
            job.status = "queued"
            job.dataset_s3_uri = dataset_s3_uri
            job.adapter_s3_uri = adapter_prefix

        self._send_training_message(
            job_id=job_id,
            user_id=user_id,
            lora_id=lora.id,
            model_id=lora.base_model_id,
            dataset_s3_uri=dataset_s3_uri,
            adapter_output_prefix=adapter_prefix,
            training_log_prefix=training_log_prefix,
            checkpoint_prefix=checkpoint_prefix,
        )
        await self.db.commit()
        return SubmittedTrainingJob(
            job=job,
            dataset_s3_uri=dataset_s3_uri,
            adapter_output_prefix=adapter_prefix,
        )

    async def accept_status_callback(
        self,
        *,
        job_id: UUID,
        callback_token: str | None,
        payload: TrainingStatusCallbackRequest,
    ) -> AcceptedTrainingStatus:
        self._verify_callback_token(callback_token)
        self._validate_callback_payload(payload)
        row = await self.training.get_training_job(job_id=job_id)
        if row is None:
            raise AppError(
                "TRAINING_JOB_NOT_FOUND",
                "Training job was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        job, lora = row
        if job.status in TERMINAL_JOB_STATUSES:
            if job.status == payload.status:
                return AcceptedTrainingStatus(job_id=job.id, status=job.status, accepted=True)
            raise AppError(
                "TRAINING_JOB_ALREADY_FINISHED",
                "Training job is already in a terminal state.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = datetime.now(UTC)
        if payload.status == "running":
            await self.training.apply_running_status(
                job_id=job.id,
                lora_id=lora.id,
                now=now,
                instance_id=payload.instanceId,
                training_log_path=payload.trainingLogPath,
                metrics_path=payload.metricsS3Uri,
            )
        else:
            await self._cleanup_training_source_objects(lora_id=lora.id, deleted_at=now)
            await self.training.apply_terminal_status(
                job_id=job.id,
                lora_id=lora.id,
                status=payload.status,
                now=now,
                instance_id=payload.instanceId,
                adapter_s3_uri=payload.adapterS3Uri,
                training_log_path=payload.trainingLogPath,
                metrics_path=payload.metricsS3Uri,
                error_message=payload.errorMessage,
            )
        await self.db.commit()
        return AcceptedTrainingStatus(job_id=job.id, status=payload.status, accepted=True)

    async def _cleanup_training_source_objects(
        self,
        *,
        lora_id: UUID,
        deleted_at: datetime,
    ) -> None:
        object_keys = await self.training.list_uploaded_source_object_keys_for_lora(
            lora_id=lora_id,
        )
        if not object_keys:
            return
        if self.storage is None:
            raise AppError(
                "AWS_STORAGE_NOT_CONFIGURED",
                "AWS object storage client is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        for object_key in object_keys:
            self.storage.delete_object(object_key=object_key)
        await self.training.mark_source_objects_deleted(
            lora_id=lora_id,
            object_keys=object_keys,
            deleted_at=deleted_at,
        )

    def _send_training_message(
        self,
        *,
        job_id: UUID,
        user_id: UUID,
        lora_id: UUID,
        model_id: UUID,
        dataset_s3_uri: str,
        adapter_output_prefix: str,
        training_log_prefix: str,
        checkpoint_prefix: str,
    ) -> None:
        if self.queue is None:
            raise AppError(
                "TRAINING_QUEUE_NOT_CONFIGURED",
                "Training queue client is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        if self.settings.effective_training_queue_url is None:
            raise AppError(
                "TRAINING_QUEUE_URL_NOT_CONFIGURED",
                "Training SQS queue URL is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        self.queue.send_message(
            body={
                "jobId": str(job_id),
                "userId": str(user_id),
                "loraId": str(lora_id),
                "modelId": str(model_id),
                "datasetS3Uri": dataset_s3_uri,
                "adapterOutputPrefix": adapter_output_prefix,
                "trainingLogPrefix": training_log_prefix,
                "checkpointPrefix": checkpoint_prefix,
                "callbackPath": f"/api/v1/internal/training-jobs/{job_id}/status",
            },
        )

    def _verify_callback_token(self, callback_token: str | None) -> None:
        expected = self.settings.training_callback_token
        if expected is None or not expected.strip():
            raise AppError(
                "TRAINING_CALLBACK_TOKEN_NOT_CONFIGURED",
                "Training callback token is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        if callback_token != expected:
            raise AppError(
                "UNAUTHORIZED",
                "Invalid training callback token.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

    @staticmethod
    def _validate_callback_payload(payload: TrainingStatusCallbackRequest) -> None:
        if payload.status == "succeeded" and not payload.adapterS3Uri:
            raise AppError(
                "ADAPTER_S3_URI_REQUIRED",
                "adapterS3Uri is required when status is succeeded.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if payload.status == "failed" and not payload.errorMessage:
            raise AppError(
                "ERROR_MESSAGE_REQUIRED",
                "errorMessage is required when status is failed.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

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
    def _require_job_uri(value: str | None, *, field_name: str) -> str:
        if value is None:
            raise AppError(
                "TRAINING_JOB_URI_MISSING",
                f"Training job {field_name} is missing.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return value

    @staticmethod
    def _dataset_id_from_object_key(object_key: str | None) -> str:
        if object_key is None:
            raise AppError(
                "SOURCE_UPLOAD_OBJECT_KEY_MISSING",
                "Completed source metadata does not include an S3 object key.",
                status_code=status.HTTP_409_CONFLICT,
            )
        parts = object_key.split("/")
        if len(parts) < 4 or parts[0] != "datasets" or parts[3] != "source":
            raise AppError(
                "SOURCE_UPLOAD_OBJECT_KEY_INVALID",
                "Completed source metadata does not use the expected S3 layout.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return parts[2]
