# API Contract

- Response fields: camelCase, everywhere.
- API paths are organized by business domain. Do not introduce public paths
  grouped only by technical mechanism, such as `/auth/*`, when the feature is
  actually part of a business domain. User account lifecycle endpoints use
  `/user/*`, for example `/user/login`, `/user/register`, and `/user/logout`.
- Training source upload uses `multipart/form-data` through
  `POST /api/v1/source/upload`. FastAPI converts supported Word files to
  Markdown, writes the bytes to AWS S3 using environment-scoped AWS settings,
  and persists the S3 object key. The browser must not receive AWS credentials.
- Training sources accept only `.txt`, `.md`, `.doc`, and `.docx`; require at
  least 3 active uploaded files; allow at most 5 MiB per source and 100 MiB per
  active training source set. The backend is authoritative for these limits.
- A terminal training callback deletes temporary S3 source objects and marks
  their database metadata `deleted`. It does not delete metadata rows or the
  durable paired dataset. Retrying a failed version requires explicit re-upload.
- `adapterOutputPrefix` in a training message is the job parent
  `s3://<bucket>/adapters/{userId}/{jobId}/`. A successful worker callback must
  provide `adapterS3Uri`, `artifactVersion`, and `artifactSha256`, where
  `adapterS3Uri` is exactly
  `s3://<bucket>/adapters/{userId}/{jobId}/{artifactVersion}/` and
  `artifactSha256` hashes the exact published `artifact_manifest.json` bytes.
- The adapter URI represents the complete immutable PEFT directory, not either
  `adapter_config.json` or `adapter_model.safetensors` separately. Training writes
  `READY` last; Working materializes and verifies the whole directory before
  passing its local absolute path to vLLM.
- Deleting a style/version remains a database soft delete and enqueues retryable
  cleanup of only its validated exact adapter version prefix. Adapter cleanup
  must never reuse the temporary-source cleanup path or delete a dataset prefix.
- In a versioned S3 bucket, prefix cleanup removes the current objects by
  creating delete markers. Infrastructure must define the reviewed noncurrent
  version/delete-marker lifecycle; Backend must not broaden a request-time
  deletion beyond the exact adapter prefix.
- Generation memory strategy is fixed as `summary + last N messages`.
  Do not switch to full history or another strategy unless the task
  explicitly asks to change this strategy itself.
- Any change to a field or path already defined in API.md must be called
  out explicitly in the PR description.
