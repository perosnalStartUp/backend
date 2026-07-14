from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

import boto3  # type: ignore[import-untyped]

from app.core.config import Settings


@dataclass(frozen=True)
class S3ObjectInfo:
    size_bytes: int
    etag: str | None = None


class ObjectStorageClient(Protocol):
    def generate_presigned_upload_url(
        self,
        *,
        object_key: str,
        content_type: str | None,
        expires_in_seconds: int,
    ) -> str: ...

    def get_object_info(self, *, object_key: str) -> S3ObjectInfo: ...

    def delete_object(self, *, object_key: str) -> None: ...


class TrainingQueueClient(Protocol):
    def send_message(self, *, body: dict[str, object]) -> str | None: ...


class Boto3S3StorageClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate_presigned_upload_url(
        self,
        *,
        object_key: str,
        content_type: str | None,
        expires_in_seconds: int,
    ) -> str:
        params: dict[str, object] = {
            "Bucket": self._bucket_name(),
            "Key": object_key,
        }
        if content_type:
            params["ContentType"] = content_type
        return str(
            self._client().generate_presigned_url(
                "put_object",
                Params=params,
                ExpiresIn=expires_in_seconds,
            ),
        )

    def get_object_info(self, *, object_key: str) -> S3ObjectInfo:
        response = self._client().head_object(
            Bucket=self._bucket_name(),
            Key=object_key,
        )
        return S3ObjectInfo(
            size_bytes=int(response.get("ContentLength") or 0),
            etag=response.get("ETag"),
        )

    def delete_object(self, *, object_key: str) -> None:
        self._client().delete_object(
            Bucket=self._bucket_name(),
            Key=object_key,
        )

    def _bucket_name(self) -> str:
        bucket = self.settings.effective_s3_bucket
        if bucket is None:
            raise RuntimeError("AWS S3 bucket is not configured.")
        return bucket

    def _client(self) -> Any:
        kwargs: dict[str, object] = {"region_name": self.settings.effective_aws_region}
        access_key_id = self.settings.effective_aws_access_key_id
        secret_access_key = self.settings.effective_aws_secret_access_key
        session_token = self.settings.effective_aws_session_token
        if access_key_id and secret_access_key:
            kwargs["aws_access_key_id"] = access_key_id
            kwargs["aws_secret_access_key"] = secret_access_key
        if session_token:
            kwargs["aws_session_token"] = session_token
        return boto3.client("s3", **kwargs)


class Boto3SqsTrainingQueueClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send_message(self, *, body: dict[str, object]) -> str | None:
        response = self._client().send_message(
            QueueUrl=self._queue_url(),
            MessageBody=json.dumps(body, sort_keys=True),
        )
        message_id = response.get("MessageId")
        return str(message_id) if message_id is not None else None

    def _queue_url(self) -> str:
        queue_url = self.settings.effective_training_queue_url
        if queue_url is None:
            raise RuntimeError("Training SQS queue URL is not configured.")
        return queue_url

    def _client(self) -> Any:
        kwargs: dict[str, object] = {"region_name": self.settings.effective_aws_region}
        access_key_id = self.settings.effective_aws_access_key_id
        secret_access_key = self.settings.effective_aws_secret_access_key
        session_token = self.settings.effective_aws_session_token
        if access_key_id and secret_access_key:
            kwargs["aws_access_key_id"] = access_key_id
            kwargs["aws_secret_access_key"] = secret_access_key
        if session_token:
            kwargs["aws_session_token"] = session_token
        return boto3.client("sqs", **kwargs)
