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
    """Minimal S3 contract used by source upload, legacy completion, and cleanup."""

    def put_object(
        self,
        *,
        object_key: str,
        content: bytes,
        content_type: str,
    ) -> None: ...

    def get_object_info(self, *, object_key: str) -> S3ObjectInfo: ...

    def delete_object(self, *, object_key: str) -> None: ...

    def delete_prefix(self, *, object_prefix: str) -> int: ...


class TrainingQueueClient(Protocol):
    """Minimal queue contract for publishing one JSON training-job message."""

    def send_message(self, *, body: dict[str, object]) -> str | None: ...


class Boto3S3StorageClient:
    """Implement object storage with S3 PutObject, HeadObject, and DeleteObject.

    The client uses the environment-scoped region, bucket, and optional explicit
    credentials from ``Settings``.  If explicit keys are absent, boto3's normal
    IAM role/profile credential chain is used.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def put_object(
        self,
        *,
        object_key: str,
        content: bytes,
        content_type: str,
    ) -> None:
        self._client().put_object(
            Bucket=self._bucket_name(),
            Key=object_key,
            Body=content,
            ContentType=content_type,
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

    def delete_prefix(self, *, object_prefix: str) -> int:
        """Delete every object under one already-authorized canonical prefix."""
        if not object_prefix or not object_prefix.endswith("/") or object_prefix == "/":
            raise ValueError("S3 deletion prefix must be non-empty and end in /")
        client = self._client()
        deleted_count = 0
        while True:
            page = client.list_objects_v2(
                Bucket=self._bucket_name(),
                Prefix=object_prefix,
                MaxKeys=1000,
            )
            keys = [
                {"Key": str(item["Key"])}
                for item in page.get("Contents", [])
                if item.get("Key") is not None
            ]
            if not keys:
                break
            response = client.delete_objects(
                Bucket=self._bucket_name(),
                Delete={"Objects": keys, "Quiet": True},
            )
            errors = response.get("Errors") or []
            if errors:
                raise RuntimeError("S3 DeleteObjects reported one or more failures")
            deleted_count += len(keys)
        remaining = client.list_objects_v2(
            Bucket=self._bucket_name(),
            Prefix=object_prefix,
            MaxKeys=1,
        )
        if remaining.get("KeyCount") or remaining.get("Contents"):
            raise RuntimeError("S3 adapter prefix is not empty after deletion")
        return deleted_count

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
    """Publish the training contract with SQS SendMessage.

    Only the backend publishes.  ASG/GPU worker provisioning and message
    consumption belong to infrastructure/worker code outside this repository.
    """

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
