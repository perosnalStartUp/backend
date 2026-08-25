from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import Settings
from app.core.errors import AppError
from app.core.source_limits import MAX_TRAINING_SOURCE_BYTES, MIN_TRAINING_SOURCE_FILES
from app.db.models.core import TrainingJob
from app.repositories.training import TrainingRepository
from app.schemas.style import SubmitTrainingJobRequest, TrainingStatusCallbackRequest
from app.services.adapter_artifacts import (
    AdapterArtifactLocation,
    validate_adapter_artifact_location,
)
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
    """Coordinate training through PostgreSQL, AWS SQS, and AWS S3.

    Submission validates retained source metadata, creates or requeues one job,
    commits an outbox message, and publishes it to the configured SQS queue.
    GPU/ASG workers read the source object keys from that message and report
    state through the internal status callback; this API process never trains a
    model or starts an EC2 instance directly.

    Current integration seams:

    * cancellation is DB-cooperative until the worker control contract is added;
    * automatic outbox draining is not scheduled, so a failed publish is retried
      when the client resubmits the same training API;
    * the worker must publish a complete immutable adapter directory and return
      ``adapterS3Uri``, ``artifactVersion``, and the exact manifest-byte
      ``artifactSha256`` on success.
    """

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
        """Create/requeue a job, commit its outbox contract, and send it to SQS."""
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
            if existing_job.status == "queued":
                await self._dispatch_training_outbox(job_id=existing_job.id)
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
        if len(source_files) < MIN_TRAINING_SOURCE_FILES:
            raise AppError(
                "SOURCE_FILES_REQUIRED",
                "Training requires at least 3 uploaded source files.",
                status_code=status.HTTP_409_CONFLICT,
                details={"minimumFiles": MIN_TRAINING_SOURCE_FILES},
            )
        total_source_bytes = sum(source_file.file_size or 0 for source_file in source_files)
        if total_source_bytes > MAX_TRAINING_SOURCE_BYTES:
            raise AppError(
                "SOURCE_DATASET_TOO_LARGE",
                "Training source files must total 100 MB or less.",
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                details={"maxBytes": MAX_TRAINING_SOURCE_BYTES},
            )
        source_object_keys = [
            self._require_source_object_key(source_file.file_path_server)
            for source_file in source_files
        ]
        dataset_ids = {
            self._dataset_id_from_object_key(object_key) for object_key in source_object_keys
        }
        if len(dataset_ids) != 1:
            raise AppError(
                "SOURCE_UPLOAD_DATASET_MISMATCH",
                "Training source files must belong to the same dataset.",
                status_code=status.HTTP_409_CONFLICT,
            )
        dataset_id = dataset_ids.pop()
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

        message_body = self._training_message_body(
            job_id=job_id,
            user_id=user_id,
            lora_id=lora.id,
            model_id=lora.base_model_id,
            dataset_s3_uri=dataset_s3_uri,
            adapter_output_prefix=adapter_prefix,
            training_log_prefix=training_log_prefix,
            checkpoint_prefix=checkpoint_prefix,
            source_object_keys=source_object_keys,
        )
        await self.training.upsert_outbox(job_id=job_id, message_body=message_body)
        await self.db.commit()
        await self._dispatch_training_outbox(job_id=job_id)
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
        """Apply a token-authenticated worker status and terminal S3 cleanup."""
        self._verify_callback_token(callback_token)
        self._validate_callback_payload(payload)
        row = await self.training.get_training_job(job_id=job_id)
        if row is None:
            raise AppError(
                "TRAINING_JOB_NOT_FOUND",
                "Training job was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        job, lora, style = row
        artifact = self._validate_callback_artifact(
            job_id=job.id,
            user_id=style.user_id,
            payload=payload,
        )
        now = datetime.now(UTC)
        if job.status in TERMINAL_JOB_STATUSES:
            if job.status == payload.status:
                if payload.status == "succeeded":
                    self._validate_duplicate_success(job=job, artifact=artifact)
                # A cooperative cancel request marks the DB job canceled before
                # the worker acknowledges it. The matching worker callback is
                # still responsible for terminal source-object cleanup.
                await self._cleanup_training_source_objects(
                    lora_id=lora.id,
                    deleted_at=now,
                )
                await self.db.commit()
                return AcceptedTrainingStatus(job_id=job.id, status=job.status, accepted=True)
            raise AppError(
                "TRAINING_JOB_ALREADY_FINISHED",
                "Training job is already in a terminal state.",
                status_code=status.HTTP_409_CONFLICT,
            )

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
                artifact_version=payload.artifactVersion,
                artifact_sha256=payload.artifactSha256,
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
        # Original source documents are temporary training inputs.  Delete their
        # S3 bytes at any terminal state, but retain DB rows marked ``deleted``;
        # processed datasets and adapter artifacts use separate durable prefixes.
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
            await asyncio.to_thread(self.storage.delete_object, object_key=object_key)
        await self.training.mark_source_objects_deleted(
            lora_id=lora_id,
            object_keys=object_keys,
            deleted_at=deleted_at,
        )

    @staticmethod
    def _training_message_body(
        *,
        job_id: UUID,
        user_id: UUID,
        lora_id: UUID,
        model_id: UUID,
        dataset_s3_uri: str,
        adapter_output_prefix: str,
        training_log_prefix: str,
        checkpoint_prefix: str,
        source_object_keys: list[str],
    ) -> dict[str, object]:
        return {
            "jobId": str(job_id),
            "userId": str(user_id),
            "loraId": str(lora_id),
            "modelId": str(model_id),
            "datasetS3Uri": dataset_s3_uri,
            "adapterOutputPrefix": adapter_output_prefix,
            "trainingLogPrefix": training_log_prefix,
            "checkpointPrefix": checkpoint_prefix,
            "sourceObjectKeys": source_object_keys,
            "callbackPath": f"/api/v1/internal/training-jobs/{job_id}/status",
        }

    async def _dispatch_training_outbox(self, *, job_id: UUID) -> None:
        # The committed outbox prevents a lost job if SQS is temporarily down.
        # A future scheduler may scan unpublished rows; today, resubmission of the
        # same queued job calls this method and retries the publish idempotently.
        outbox = await self.training.get_outbox_for_job(job_id=job_id)
        if outbox is None:
            return
        if outbox.published_at is not None:
            return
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
        try:
            await asyncio.to_thread(self.queue.send_message, body=outbox.message_body)
        except Exception as exc:
            await self.training.mark_outbox_failed(
                outbox_id=outbox.id,
                error=str(exc)[:1000],
            )
            await self.db.commit()
            raise AppError(
                "TRAINING_QUEUE_SEND_FAILED",
                "Training job was saved but could not be sent to the queue. Retry submission.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc
        await self.training.mark_outbox_published(
            outbox_id=outbox.id,
            published_at=datetime.now(UTC),
        )
        await self.db.commit()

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
        if payload.status == "succeeded" and (
            not payload.adapterS3Uri or not payload.artifactVersion or not payload.artifactSha256
        ):
            raise AppError(
                "ADAPTER_ARTIFACT_IDENTITY_REQUIRED",
                "adapterS3Uri, artifactVersion, and artifactSha256 are required on success.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if payload.status == "failed" and not payload.errorMessage:
            raise AppError(
                "ERROR_MESSAGE_REQUIRED",
                "errorMessage is required when status is failed.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

    def _validate_callback_artifact(
        self,
        *,
        job_id: UUID,
        user_id: UUID,
        payload: TrainingStatusCallbackRequest,
    ) -> AdapterArtifactLocation | None:
        if payload.status != "succeeded":
            if (
                payload.adapterS3Uri is not None
                or payload.artifactVersion is not None
                or payload.artifactSha256 is not None
            ):
                raise AppError(
                    "ADAPTER_ARTIFACT_UNEXPECTED",
                    "Adapter artifact fields are allowed only on a succeeded callback.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            return None
        return validate_adapter_artifact_location(
            uri=payload.adapterS3Uri,
            artifact_version=payload.artifactVersion,
            artifact_sha256=payload.artifactSha256,
            expected_bucket=self._require_bucket(),
            user_id=user_id,
            job_id=job_id,
        )

    @staticmethod
    def _validate_duplicate_success(
        *,
        job: TrainingJob,
        artifact: AdapterArtifactLocation | None,
    ) -> None:
        if artifact is None or (
            job.adapter_s3_uri != artifact.uri
            or job.artifact_version != artifact.artifact_version
            or job.artifact_sha256 != artifact.artifact_sha256
        ):
            raise AppError(
                "TRAINING_ARTIFACT_CONFLICT",
                "Repeated success callback does not match the committed adapter artifact.",
                status_code=status.HTTP_409_CONFLICT,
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
    def _require_source_object_key(object_key: str | None) -> str:
        if object_key is None:
            raise AppError(
                "SOURCE_UPLOAD_OBJECT_KEY_MISSING",
                "Completed source metadata does not include an S3 object key.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return object_key

    @staticmethod
    def _dataset_id_from_object_key(object_key: str) -> str:
        parts = object_key.split("/")
        if len(parts) < 4 or parts[0] != "datasets" or parts[3] != "source":
            raise AppError(
                "SOURCE_UPLOAD_OBJECT_KEY_INVALID",
                "Completed source metadata does not use the expected S3 layout.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return parts[2]
