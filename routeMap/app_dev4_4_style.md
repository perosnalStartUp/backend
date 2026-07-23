# app_dev4_4_style

Date: 2026-07-01

## 1. Goal

This PR defines the backend implementation requirements for the `/style` workflow.

The goal is to move the Style page from mock/local-only behavior toward real backend-managed
style profiles, LoRA versions, source upload metadata, GPU training jobs, activation, cancel, and
delete behavior.

This is a program-management PR document. It records the agreed product and backend decisions so
implementation can proceed without re-litigating API semantics.

## 2. Scope

Implement backend design and API contracts for:

- base model catalog read API;
- style profile list/create/delete;
- style version list/create/delete;
- source upload staging/batch design;
- submitting an existing version to GPU training;
- canceling training jobs;
- activating a succeeded LoRA version;
- preserving historical chat references through soft delete.

Related source-of-truth documents:

- [API_DESIGN_PR.md](/Users/eric/Documents/starUp/personal_lora/small_backend/routeMap/API_DESIGN_PR.md)
- [BACKEND_FASTAPI_DEV_DOC.md](/Users/eric/Documents/starUp/personal_lora/small_backend/routeMap/BACKEND_FASTAPI_DEV_DOC.md)
- [DATABASE_SCHEMA.md](/Users/eric/Documents/starUp/personal_lora/small_backend/routeMap/DATABASE_SCHEMA.md)

## 3. Non-Goals

- No admin UI in this PR.
- No real GPU worker implementation inside this backend repo.
- Source files are uploaded through FastAPI multipart and stored by the backend in AWS S3.
- No physical delete of styles or versions in MVP.
- No closed-source model call in the live inference path.

## 4. Final Product Decisions

### 4.1 Version Visibility

Style versions in `created`, `queued`, `running`, `failed`, `canceled`, or `deleted` states are not usable
for generation.

Normal version history should show `created`, `queued`, `running`, `failed`, and `canceled` versions so the
user can see what happened. Normal selectors must hide `deleted` versions and must not allow any
non-`succeeded` version to be activated or used for chat.

### 4.2 Cancel Is a Real State

Cancel is not treated as generic error.

When a training job is canceled:

```text
training_jobs.status = 'canceled'
loras.lora_status = 'canceled'
```

The version remains visible in history but cannot be activated.

### 4.3 Active Version Pointer

Style profiles need an active version pointer.

DB naming should point to the concrete LoRA row:

```text
voice_lora_sets.active_lora_id -> loras.id
```

API response naming should remain product-facing:

```json
{
  "activeVersionId": "lora_uuid"
}
```

Only `succeeded` LoRA versions can become active.

### 4.4 Version Display Label

The user-visible version label is editable text.

Frontend may suggest labels such as `V1` or `V2`, but backend should not treat that label as a
trusted numeric version. Backend should keep an internal integer ordering field and expose the
user-facing text as:

```text
displayVersion
```

The existing DB `loras.version` remains useful as internal ordering.

### 4.5 Source Files Are Temporary

Source file contents are temporary training inputs.

After training reaches success, failure, or cancel:

- delete backend-controlled source file contents;
- keep DB metadata for UI/history;
- do not assume `file_path_local` or `file_path_server` remains downloadable.

### 4.6 Model Catalog

Model records are manually entered in DB for MVP.

A later admin surface can manage the model catalog. Until then, backend reads active rows from the
`models` table and returns them through the base-model catalog API.

Runtime generation must verify both:

- chat model matches LoRA base model;
- selected/active version is the expected LoRA version.

### 4.7 Delete Strategy

Style and version delete operations are soft deletes.

Reason:

- `chats.lora_id` references historical LoRA versions;
- physical delete would break historical chat context;
- soft delete lets ordinary lists hide deleted items without destroying references.

Rules:

- deleting a version sets `loras.lora_status = 'deleted'`;
- deleting a style sets `voice_lora_sets.set_status = 'deleted'`;
- active versions cannot be deleted until another succeeded version is activated or the active
  pointer is explicitly cleared by a product flow;
- deleted versions cannot be activated or used for generation.

## 5. Required Schema Changes

### 5.1 `voice_lora_sets`

Add active version pointer:

```text
active_lora_id uuid nullable FK loras.id on delete set null
```

Implementation note: this FK may require a separate migration step because `voice_lora_sets` and
`loras` reference each other.

### 5.2 `loras`

Update status enum/check constraint:

```text
lora_status IN ('created', 'queued', 'running', 'succeeded', 'failed', 'canceled', 'deleted')
```

Add or formalize user-editable display label:

```text
display_version text not null
```

Keep:

```text
version integer not null
```

for internal ordering and stable sorting.

### 5.3 Source Upload Staging

Add staging/upload batch tables before binding source files to a LoRA:

```text
source_upload_batches
- id uuid primary key
- user_id uuid not null
- status text not null
- created_at timestamptz not null
- completed_at timestamptz nullable

source_upload_files
- id uuid primary key
- batch_id uuid not null
- file_name text not null
- file_size bigint nullable
- content_type text nullable
- object_key text nullable
- file_status text not null
- uploaded_at timestamptz nullable
```

Production upload uses `POST /api/v1/source/upload`. FastAPI stores the normalized Markdown bytes
in S3 and persists an object key such as:

```text
datasets/{user_id}/{dataset_id}/source/{source_id}/founder-posts.md
```

After upload completion, backend must be able to reference:

```text
s3://<bucket>/datasets/{user_id}/{dataset_id}/raw.jsonl
s3://<bucket>/datasets/{user_id}/{dataset_id}/processed.jsonl
```

After a style/version is created, the completed batch is converted or attached to:

```text
source_file_lists
source_files
```

The final implementation may choose "copy metadata into final tables" or "bind batch id to final
file list", but the API must avoid requiring a `source_file_lists.lora_id` before the LoRA exists.

### 5.4 `training_jobs`

Keep `gpu_job_id` as the external GPU-side job identifier.

The backend job row is created/updated only after the GPU service accepts the submitted training
request and returns its job id.

## 6. API Requirements

All response fields are camelCase.

### 6.1 `GET /api/v1/base-models`

Return active manually-entered model catalog rows.

Response:

```json
{
  "data": [
    {
      "id": "model_uuid",
      "name": "qwen7b-v2",
      "providerModelId": "provider-model-id",
      "maxContext": 8192,
      "maxOutput": 2048,
      "status": "active"
    }
  ]
}
```

Optional compatibility alias:

```text
GET /api/v1/models
```

### 6.2 `GET /api/v1/styles`

Return sidebar-level summaries only.

Response:

```json
{
  "data": [
    {
      "id": "style_uuid",
      "name": "Founder LinkedIn",
      "activeVersionId": "lora_uuid",
      "sidebarStatus": "training",
      "lastActivityAt": "2026-07-01T16:00:00Z",
      "versionCount": 3
    }
  ]
}
```

Do not return full nested versions from this endpoint.

### 6.3 `POST /api/v1/styles`

Create style profile and first LoRA version in `created` state.

Request:

```json
{
  "name": "Founder LinkedIn",
  "initialVersion": {
    "baseModelId": "model_uuid",
    "displayVersion": "V1",
    "shortDescription": "Original voice",
    "sourceUploadBatchId": "upload_batch_uuid",
    "constraints": "Keep direct founder voice.",
    "remarks": "Initial training"
  }
}
```

Response:

```json
{
  "data": {
    "style": {
      "id": "style_uuid",
      "name": "Founder LinkedIn",
      "activeVersionId": null
    },
    "version": {
      "id": "lora_uuid",
      "displayVersion": "V1",
      "status": "created"
    }
  }
}
```

### 6.4 `GET /api/v1/styles/{styleId}/versions`

Return version history for one style.

Response item:

```json
{
  "id": "lora_uuid",
  "styleProfileId": "style_uuid",
  "displayVersion": "V1",
  "shortDescription": "Original voice",
  "baseModelId": "model_uuid",
  "basedOnVersionId": null,
  "status": "created",
  "sources": [
    {
      "id": "source_uuid",
      "filename": "founder-posts.md",
      "uploadedAt": "2026-07-01T16:00:00Z",
      "sizeBytes": 12345
    }
  ],
  "remarks": "Initial training",
  "constraints": "Keep direct founder voice.",
  "createdAt": "2026-07-01T16:00:00Z",
  "updatedAt": "2026-07-01T16:00:00Z",
  "trainingJobId": null
}
```

### 6.5 `POST /api/v1/styles/{styleId}/versions`

Create a new LoRA version in `created` state.

Request:

```json
{
  "baseModelId": "model_uuid",
  "basedOnVersionId": "lora_uuid",
  "displayVersion": "V2",
  "shortDescription": "Launch posts",
  "sourceUploadBatchId": "upload_batch_uuid",
  "constraints": "Maintain directness",
  "remarks": "Retry with launch corpus"
}
```

The new version is not usable until training succeeds.

### 6.6 `POST /api/v1/styles/{styleId}/versions/{versionId}/training-jobs`

Submit an existing version to GPU training.

Request:

```json
{
  "sourceUploadBatchId": "upload_batch_uuid"
}
```

Response:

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

Backend behavior:

- validate current user owns the style/version;
- validate version is `created` or a retry-allowed failed state;
- validate FastAPI S3 uploads exist in `source_files` with valid object keys;
- create or reuse one idempotent `training_jobs` row;
- send one SQS training message;
- set `training_jobs.status = 'queued'`;
- set `loras.lora_status = 'queued'`.

Training workers report progress and terminal state through:

```text
POST /api/v1/internal/training-jobs/{jobId}/status
```

### 6.7 `POST /api/v1/styles/{styleId}/versions/{versionId}/activate`

Activate a succeeded LoRA version.

Rules:

- only `succeeded` versions can be activated;
- version must belong to current user;
- version base model must match the model that will use it;
- response returns style id and active version id.

Response:

```json
{
  "data": {
    "styleId": "style_uuid",
    "activeVersionId": "lora_uuid"
  }
}
```

### 6.8 `POST /api/v1/training-jobs/{jobId}/cancel`

Cancel an active GPU training job.

Rules:

- only `training` jobs can be canceled;
- call provider cancel when `gpu_job_id` exists;
- set `training_jobs.status = 'canceled'`;
- set `loras.lora_status = 'canceled'`;
- delete backend-controlled source file contents;
- preserve DB source metadata.

### 6.9 `DELETE /api/v1/styles/{styleId}/versions/{versionId}`

Soft delete a version.

Rules:

- reject active version deletion unless active pointer is changed or explicitly cleared;
- set `loras.lora_status = 'deleted'`;
- hide from normal selectors;
- preserve row for chat history references.

### 6.10 `DELETE /api/v1/styles/{styleId}`

Soft delete a style profile.

Rules:

- set `voice_lora_sets.set_status = 'deleted'`;
- hide style and associated versions from normal lists;
- do not physically delete rows in MVP.

## 7. Implementation Plan

1. Add Alembic migration for active LoRA pointer, LoRA statuses, display version, and upload staging
   tables.
2. Update SQLAlchemy ORM models in `app/db/models/core.py`.
3. Add style schemas in `app/schemas/style.py`.
4. Add style repositories in `app/repositories/styles.py`.
5. Add `StyleService` with ownership checks, status transitions, source batch binding, activation,
   cancel, and soft delete logic.
6. Add style endpoints under `app/api/v1/endpoints/styles.py`.
7. Add base-model catalog endpoint under `app/api/v1/endpoints/models.py` or equivalent.
8. Register routers and dependencies.
9. Add focused endpoint tests using dependency overrides.
10. Add DB integration tests for status transitions and ownership boundaries.

## 8. Acceptance Criteria

- `GET /base-models` returns active manually-entered DB models.
- `GET /styles` returns summary rows, not nested versions.
- Creating style/version produces `created` LoRA rows and source metadata.
- Training submission sends one SQS message and moves version/job to `queued`.
- Cancel moves both job and LoRA to `canceled`.
- Activation rejects every status except `succeeded`.
- Delete is soft delete and does not break chats that reference historical LoRA versions.
- Source file contents are not assumed to exist after success, failure, or cancel.
- Runtime generation keeps enforcing model and version compatibility.
- API response fields remain camelCase.

## 9. Open Implementation Details

- Exact provider interface for GPU training submission and cancel.
- Whether `display_version` must be unique per style.
- Whether retrying failed versions creates a new `training_jobs` row or reuses the existing one.
- Exact storage provider for source upload staging.

## 10. Risks

- Adding `active_lora_id` creates a circular relationship between `voice_lora_sets` and `loras`; the
  migration needs to be ordered carefully.
- Source upload staging changes the current API shape and will require frontend changes.
- If frontend still uses mock style data on initial load, backend list endpoints will not be visible
  until frontend initialization is updated.
