# Structure AWS Update PR

Date: 2026-07-14

## 1. Scope

This PR document records the backend-facing AWS architecture update for training, inference,
source upload, and LoRA artifact storage.

It is based on:

- `routeMap/API_DESIGN_PR.md`
- `routeMap/BACKEND_FASTAPI_DEV_DOC.md`
- `routeMap/DATABASE_SCHEMA.md`
- `routeMap/app_dev4_4_style.md`
- `routeMap/dev4_5_todolist.md`
- AWS structure notes in the external project design docs

This file is a planning/spec document only. It does not imply backend code has already been
modified.

## 2. Executive Summary

The backend moves from a local MVP training placeholder toward an AWS production structure:

1. Source uploads use multipart FastAPI upload; FastAPI writes normalized Markdown to S3.
2. Backend submits training jobs to SQS.
3. Training capacity is managed by ASG, not by backend `RunInstances`.
4. Training workers report status back to backend through an internal POST endpoint.
5. RDS writes remain backend-only.
6. Inference remains backend to self-hosted vLLM with selected LoRA adapter.
7. Training and LoRA statuses migrate to `queued`, `running`, `succeeded`, `failed`, `canceled`.

The old callback candidate `GET /api/v1/GetTrainingStats` is rejected. The confirmed path is:

```text
POST /api/v1/internal/training-jobs/{jobId}/status
```

## 3. Final Decisions

### 3.1 Training Dispatch

Use AWS SQS + Auto Scaling Group.

Backend responsibilities:

- validate user owns style/version;
- validate source upload has completed;
- create or reuse one idempotent `training_jobs` row;
- send exactly one SQS message per backend job;
- update DB through status callback;
- perform zombie cleanup through tagged EC2 termination only.

Backend must not:

- call `ec2:RunInstances`;
- modify Launch Templates;
- hold `iam:PassRole`;
- connect directly to training instances;
- give training instances DB credentials.

### 3.2 Source Upload

Use `POST /api/v1/source/upload` for production. FastAPI receives multipart file bytes, converts
supported Word sources to Markdown, writes the normalized content to S3 using environment-scoped
AWS settings, and persists the object key. The browser never receives AWS credentials.

### 3.3 Status State Machine

`training_jobs.status` must use:

```text
queued, running, succeeded, failed, canceled
```

`loras.lora_status` should use:

```text
created, queued, running, succeeded, failed, canceled, deleted
```

Valid training transitions:

```text
queued -> running -> succeeded
queued -> running -> failed
queued -> canceled
queued -> running -> canceled
```

Do not use old production API names:

```text
training, succeed, error
```

### 3.4 Training Status Callback

Confirmed endpoint:

```text
POST /api/v1/internal/training-jobs/{jobId}/status
```

This is an internal mutation endpoint called by training workers.

Request body:

```json
{
  "status": "running",
  "instanceId": "i-0123456789abcdef0",
  "progressPct": 42.5,
  "adapterS3Uri": null,
  "artifactVersion": null,
  "artifactSha256": null,
  "trainingLogPath": "s3://bucket/training-logs/job_uuid/stdout.log",
  "metricsS3Uri": "s3://bucket/training-logs/job_uuid/metrics.json",
  "errorMessage": null
}
```

Rules:

- `adapterS3Uri`, `artifactVersion`, and `artifactSha256` are required when
  `status=succeeded`; the URI is the exact immutable version directory and the
  hash covers the exact published `artifact_manifest.json` bytes.
- `errorMessage` is required when `status=failed`.
- repeated terminal callbacks must be idempotent and return success after confirming stored state;
- callback must require internal auth, for example a shared token or equivalent private mechanism.

## 4. S3 Layout

The AWS object layout is fixed:

```text
s3://<bucket>/
├── datasets/{user_id}/{dataset_id}/raw.jsonl
├── datasets/{user_id}/{dataset_id}/processed.jsonl
├── adapters/{user_id}/{job_id}/{artifact_version}/adapter_config.json
├── adapters/{user_id}/{job_id}/{artifact_version}/adapter_model.safetensors
├── adapters/{user_id}/{job_id}/{artifact_version}/eval_metrics.json
├── adapters/{user_id}/{job_id}/{artifact_version}/artifact_manifest.json
├── adapters/{user_id}/{job_id}/{artifact_version}/READY
├── training-logs/{job_id}/stdout.log
├── training-logs/{job_id}/stderr.log
├── training-logs/{job_id}/metrics.json
└── checkpoints/{job_id}/checkpoint-*/
```

Important:

- `datasets/{user_id}/{dataset_id}/processed.jsonl` is the training input URI passed to SQS.
- `adapters/{user_id}/{job_id}/` is the queue's canonical parent output prefix; the successful
  Artifact URI is its immutable `{artifact_version}/` child.
- Adapter output is keyed by backend `job_id`, not `adapter_id`, so retries remain idempotent.
- Backend stores the final directory URI, Artifact version, and manifest SHA-256 rather than a
  separate DB path for each file.
- Checkpoints can have lifecycle expiration.

## 5. API Contract Updates

### 5.1 Upload Source File

```text
POST /api/v1/source/upload
```

Request shape is `multipart/form-data`:

```text
loraId    required UUID
file      required .md, .docx, or .doc
localPath optional metadata
```

The returned source metadata stores an object key under:

```text
datasets/{user_id}/{source_file_list_id}/source/{source_id}/{filename}.md
```

### 5.2 Legacy Upload Completion

`POST /api/v1/source-files/complete` remains temporarily available for historical staging batches.
The public presign route is removed and new frontend flows do not use this endpoint.

### 5.3 Submit Training Job

```text
POST /api/v1/styles/{styleId}/versions/{versionId}/training-jobs
```

Response shape:

```json
{
  "data": {
    "jobId": "job_uuid",
    "status": "queued",
    "datasetS3Uri": "s3://bucket/datasets/user_uuid/dataset_uuid/processed.jsonl",
    "adapterOutputPrefix": "s3://bucket/adapters/user_uuid/job_uuid/"
  }
}
```

### 5.4 Training Status Callback

```text
POST /api/v1/internal/training-jobs/{jobId}/status
```

Response shape:

```json
{
  "data": {
    "jobId": "job_uuid",
    "status": "running",
    "accepted": true
  }
}
```

## 6. SQS Message Contract

Backend sends one message containing:

```json
{
  "jobId": "job_uuid",
  "userId": "user_uuid",
  "loraId": "lora_uuid",
  "modelId": "model_uuid",
  "datasetS3Uri": "s3://bucket/datasets/user_uuid/dataset_uuid/processed.jsonl",
  "adapterOutputPrefix": "s3://bucket/adapters/user_uuid/job_uuid/",
  "trainingLogPrefix": "s3://bucket/training-logs/job_uuid/",
  "checkpointPrefix": "s3://bucket/checkpoints/job_uuid/",
  "callbackPath": "/api/v1/internal/training-jobs/job_uuid/status"
}
```

Idempotency rule:

- resubmitting the same backend `jobId` must not create a duplicate LoRA adapter;
- retries must write to the same adapter prefix;
- repeated success callbacks must not create duplicate DB side effects.

## 7. Database Updates Required

### 7.1 `loras`

Update `lora_status` check constraint to:

```text
created, queued, running, succeeded, failed, canceled, deleted
```

Only `succeeded` versions can be activated or used by chat generation.

### 7.2 `training_jobs`

Update `status` check constraint to:

```text
queued, running, succeeded, failed, canceled
```

Add or formalize these fields:

```text
queued_at timestamptz nullable
started_at timestamptz nullable
last_heartbeat_at timestamptz nullable
ended_at timestamptz nullable
instance_id text nullable
dataset_s3_uri text nullable
adapter_s3_uri text nullable
checkpoint_prefix text nullable
metrics_path text nullable
cancel_requested_at timestamptz nullable
```

Recommended indexes:

```text
training_jobs(status)
training_jobs(last_heartbeat_at)
training_jobs(model_id)
```

### 7.3 Source Upload Metadata

The existing `source_files.file_path_server` can temporarily hold S3 object keys, but a clearer
future migration may add an explicit `object_key` column.

If uploads happen before a LoRA row exists, add staging tables through Alembic:

```text
source_upload_batches
source_upload_files
```

Do not add tables without a migration.

Implementation update 2026-07-22:

- staging tables remain only for already-issued historical batches;
- `source_file_lists.id` is the dataset id for new multipart uploads;
- `source_files.file_path_server` stores the S3 object key after `/source/upload`;
- DB metadata is preserved after training, but temporary S3 source objects are deleted when a
  worker reports `succeeded`, `failed`, or `canceled` through the internal callback.

## 8. Backend Implementation Plan

1. Add settings:
   - `AWS_REGION`
   - `AWS_S3_BUCKET`
   - `TRAINING_QUEUE_URL`
   - `TRAINING_CALLBACK_TOKEN`
   - `VLLM_BASE_URL`
2. Add AWS service adapters:
   - S3 object upload, validation, and cleanup
   - SQS send message
   - EC2 tagged zombie termination
3. Add source upload endpoints:
   - `POST /api/v1/source/upload`
   - `GET /api/v1/source/metadata`
4. Add training service and endpoint:
   - `POST /api/v1/styles/{styleId}/versions/{versionId}/training-jobs`
5. Add internal callback endpoint:
   - `POST /api/v1/internal/training-jobs/{jobId}/status`
6. Add Alembic migration for status enums and job tracking fields.
7. Update chat generation checks to require `loras.lora_status='succeeded'`.
8. Add tests for status transitions and idempotent callbacks.

Implementation update 2026-07-14:

- `.env` / `.env.example` include `AWS_DEV_*` and `AWS_DEMO_*` placeholders.
- Runtime AWS settings should be read through effective settings:
  `effective_aws_region`, `effective_s3_bucket`, `effective_training_queue_url`,
  `effective_aws_access_key_id`, `effective_aws_secret_access_key`, and
  `effective_aws_session_token`.
- `APP_ENV=dev|development|local|test` prefers `AWS_DEV_*`;
  `APP_ENV=demo` prefers `AWS_DEMO_*`;
  other environments prefer production semantic keys such as `AWS_REGION`,
  `AWS_S3_BUCKET`, and `TRAINING_QUEUE_URL`.

## 9. Non-Goals

- Do not implement EC2 Launch Template management in backend.
- Do not add backend `RunInstances`.
- Do not let training workers access RDS.
- Do not use Redis / `arq` / `rq` / `celery` for AWS production training dispatch.
- Do not put closed-source LLM calls in live generation.
- Do not add an `outputs` table for generated markdown.

## 10. Acceptance Criteria

- Source files can be uploaded through FastAPI and stored in S3 without exposing AWS credentials.
- Training job submission creates or reuses one idempotent `training_jobs` row.
- Training submission sends one SQS message with the fixed S3 prefixes.
- `training_jobs.status` uses only `queued`, `running`, `succeeded`, `failed`, `canceled`.
- `loras.lora_status` uses only `created`, `queued`, `running`, `succeeded`, `failed`,
  `canceled`, `deleted`.
- Worker callbacks update DB only through backend.
- Repeated terminal callbacks are idempotent.
- Failed jobs always persist `error_message`.
- Chat generation rejects non-`succeeded` LoRA versions.
- Backend never exposes DB credentials to training or inference instances.

## 11. Open Questions

1. Resolved 2026-07-22: new uploads use `source_file_lists.id` as dataset id; staging tables remain
   only for migration compatibility.
2. Whether `source_files.file_path_server` should be renamed or supplemented with `object_key`.
3. Whether dataset conversion to `processed.jsonl` happens in backend, a separate offline worker,
   or the training worker before training starts.
4. Whether callback auth uses a shared token header, SigV4, or another internal mechanism.
5. Whether cancel should expose a worker-visible `GET /api/v1/internal/training-jobs/{jobId}` check
   endpoint, or piggyback cancellation state on status callback responses.
