from __future__ import annotations

from uuid import UUID

import pytest

from app.core.errors import AppError
from app.services.adapter_artifacts import validate_adapter_artifact_location

USER_ID = UUID("00000000-0000-4000-8000-000000000002")
JOB_ID = UUID("00000000-0000-4000-8000-000000000001")


def test_adapter_artifact_location_requires_exact_version_prefix() -> None:
    location = validate_adapter_artifact_location(
        uri=(
            "s3://bucket/adapters/00000000-0000-4000-8000-000000000002/"
            "00000000-0000-4000-8000-000000000001/v1/"
        ),
        artifact_version="v1",
        artifact_sha256="a" * 64,
        expected_bucket="bucket",
        user_id=USER_ID,
        job_id=JOB_ID,
    )

    assert location.object_prefix.endswith(f"{JOB_ID}/v1/")


@pytest.mark.parametrize(
    "uri",
    [
        "s3://other/adapters/00000000-0000-4000-8000-000000000002/"
        "00000000-0000-4000-8000-000000000001/v1/",
        "s3://bucket/adapters/00000000-0000-4000-8000-000000000002/"
        "00000000-0000-4000-8000-000000000001/",
        "s3://bucket/datasets/00000000-0000-4000-8000-000000000002/"
        "00000000-0000-4000-8000-000000000001/v1/",
    ],
)
def test_adapter_artifact_location_rejects_noncanonical_uri(uri: str) -> None:
    with pytest.raises(AppError) as error:
        validate_adapter_artifact_location(
            uri=uri,
            artifact_version="v1",
            artifact_sha256="a" * 64,
            expected_bucket="bucket",
            user_id=USER_ID,
            job_id=JOB_ID,
        )

    assert error.value.code == "ADAPTER_S3_URI_INVALID"
