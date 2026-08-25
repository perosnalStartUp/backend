from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from starlette import status

from app.core.errors import AppError

ARTIFACT_VERSION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class AdapterArtifactLocation:
    uri: str
    bucket: str
    object_prefix: str
    artifact_version: str
    artifact_sha256: str


def validate_adapter_artifact_location(
    *,
    uri: str | None,
    artifact_version: str | None,
    artifact_sha256: str | None,
    expected_bucket: str,
    user_id: UUID,
    job_id: UUID,
) -> AdapterArtifactLocation:
    """Validate one immutable adapter-version prefix owned by a training job."""
    if uri is None or artifact_version is None or artifact_sha256 is None:
        raise AppError(
            "ADAPTER_ARTIFACT_IDENTITY_REQUIRED",
            "A succeeded adapter requires its S3 prefix, version, and manifest checksum.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if ARTIFACT_VERSION_PATTERN.fullmatch(artifact_version) is None:
        raise AppError(
            "ADAPTER_ARTIFACT_VERSION_INVALID",
            "Adapter artifactVersion is invalid.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if SHA256_PATTERN.fullmatch(artifact_sha256) is None:
        raise AppError(
            "ADAPTER_ARTIFACT_SHA256_INVALID",
            "Adapter artifactSha256 must be a lowercase SHA-256 value.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    object_prefix = f"adapters/{user_id}/{job_id}/{artifact_version}/"
    expected_uri = f"s3://{expected_bucket}/{object_prefix}"
    if uri != expected_uri:
        raise AppError(
            "ADAPTER_S3_URI_INVALID",
            "Adapter artifact URI is outside the canonical training-job prefix.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    return AdapterArtifactLocation(
        uri=uri,
        bucket=expected_bucket,
        object_prefix=object_prefix,
        artifact_version=artifact_version,
        artifact_sha256=artifact_sha256,
    )
