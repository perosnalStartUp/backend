from __future__ import annotations

from typing import Any

import pytest

from app.core.config import Settings
from app.services.aws_clients import Boto3S3StorageClient


class FakeS3Client:
    def __init__(self) -> None:
        self.deleted_batches: list[list[dict[str, str]]] = []
        self.list_calls = 0

    def delete_objects(self, **kwargs: Any) -> dict[str, object]:
        assert kwargs["Bucket"] == "bucket"
        self.deleted_batches.append(kwargs["Delete"]["Objects"])
        return {}

    def list_objects_v2(self, **kwargs: object) -> dict[str, object]:
        assert kwargs == {
            "Bucket": "bucket",
            "Prefix": "adapters/user/job/v1/",
            "MaxKeys": 1000 if self.list_calls < 2 else 1,
        }
        self.list_calls += 1
        if self.list_calls == 1:
            return {
                "Contents": [
                    {"Key": "adapters/user/job/v1/adapter_config.json"},
                    {"Key": "adapters/user/job/v1/adapter_model.safetensors"},
                ],
            }
        if self.list_calls == 2:
            return {}
        return {"KeyCount": 0}


def test_s3_client_deletes_all_objects_under_exact_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = Boto3S3StorageClient(Settings(aws_s3_bucket="bucket"))
    fake_s3 = FakeS3Client()
    monkeypatch.setattr(client, "_client", lambda: fake_s3)

    deleted = client.delete_prefix(object_prefix="adapters/user/job/v1/")

    assert deleted == 2
    assert fake_s3.deleted_batches == [
        [
            {"Key": "adapters/user/job/v1/adapter_config.json"},
            {"Key": "adapters/user/job/v1/adapter_model.safetensors"},
        ],
    ]


@pytest.mark.parametrize("prefix", ["", "/", "adapters/user/job/v1"])
def test_s3_client_rejects_unsafe_delete_prefix(prefix: str) -> None:
    client = Boto3S3StorageClient(Settings(aws_s3_bucket="bucket"))

    with pytest.raises(ValueError, match="prefix"):
        client.delete_prefix(object_prefix=prefix)
