# Backend Database Schema

Date: 2026-07-01

This document records the final MVP database design. The authoritative source is the SQL schema in:

- [SQL README](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/README.md)
- [00_extensions.sql](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/00_extensions.sql)
- [01_identity.sql](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/01_identity.sql)
- [02_model_catalog.sql](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/02_model_catalog.sql)
- [03_lora_training.sql](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/03_lora_training.sql)
- [04_workspace_chat.sql](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/04_workspace_chat.sql)
- [mvp_database_design.png](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/mvp_database_design.png)

If generated ORM models, Alembic migrations, route docs, or API implementation disagree with these
SQL files, fix the code/docs to match the SQL 10-table MVP schema.

## 1. Final MVP Tables

The final MVP schema has 10 core product tables:

```text
user_profiles
workspaces
voice_lora_sets
models
loras
source_file_lists
source_files
training_jobs
chats
messages
```

Two staging tables remain from the superseded presigned-upload flow for migration compatibility:

```text
source_upload_batches
source_upload_files
```

Naming is normalized from whiteboard terms to PostgreSQL snake_case plurals:

```text
user_profile      -> user_profiles
work_space sets   -> workspaces
voice/lora sets   -> voice_lora_sets
sourceFiles list  -> source_file_lists
sourceFiles       -> source_files
training          -> training_jobs
chats/session     -> chats
```

Shared SQL helpers:

- `pgcrypto` extension for `gen_random_uuid()`.
- `set_updated_at()` trigger function for tables with `updated_at`.

## 2. Core Tables

### 2.1 `user_profiles`

Identity and account profile.

SQL fields:

```text
id uuid PK default gen_random_uuid()
email text not null unique
name text nullable
password_hash text nullable
plan text not null default 'free'
created_at timestamptz not null default now()
updated_at timestamptz not null default now()
```

Constraints and triggers:

- `email` must not be blank.
- `plan` must not be blank.
- `trg_user_profiles_updated_at` maintains `updated_at`.

Notes:

- If Supabase Auth owns authentication, `password_hash` should stay `NULL`.
- If backend owns auth, store only a password hash, never plaintext.

### 2.2 `models`

Base model catalog used by generation and LoRA training.

SQL fields:

```text
id uuid PK default gen_random_uuid()
model_name text not null unique
provider_model_id text nullable
max_content integer nullable
max_output integer nullable
model_status text not null default 'active'
created_at timestamptz not null default now()
updated_at timestamptz not null default now()
```

Constraints and triggers:

- `model_name` must not be blank.
- `model_status` must be `active` or `inactive`.
- `max_content` and `max_output` must be positive when present.
- `trg_models_updated_at` maintains `updated_at`.

Relationships:

```text
models 1:n loras
models 1:n training_jobs
models 1:n chats
```

### 2.3 `voice_lora_sets`

User-visible voice/style container.

SQL fields:

```text
id uuid PK default gen_random_uuid()
user_id uuid not null FK user_profiles.id on delete cascade
active_lora_id uuid nullable FK loras.id on delete set null
set_name text not null
set_status text not null default 'active'
created_at timestamptz not null default now()
updated_at timestamptz not null default now()
```

Constraints and triggers:

- `set_name` must not be blank.
- `set_status` must be `active`, `inactive`, or `deleted`.
- `(user_id, set_name)` is unique.
- `trg_voice_lora_sets_updated_at` maintains `updated_at`.

Relationships:

```text
user_profiles 1:n voice_lora_sets
voice_lora_sets 1:n loras
voice_lora_sets n:0/1 loras through active_lora_id
```

### 2.4 `loras`

LoRA version record. A row can represent a version that is created, queued, running, succeeded, failed,
canceled, or deleted.

SQL fields:

```text
id uuid PK default gen_random_uuid()
set_id uuid not null FK voice_lora_sets.id on delete cascade
base_model_id uuid not null FK models.id on delete restrict
base_model_name text nullable
version integer not null
lora_name text not null
display_version text not null
lora_status text not null default 'created'
description text nullable
save_path text nullable
artifact_version text nullable
artifact_sha256 text nullable
created_at timestamptz not null default now()
updated_at timestamptz not null default now()
```

Constraints, indexes, and triggers:

- `version` must be positive.
- `lora_name` must not be blank.
- `display_version` must not be blank.
- `lora_status` must be `created`, `queued`, `running`, `succeeded`, `failed`, `canceled`, or
  `deleted`.
- `artifact_version` and `artifact_sha256` are either both null or both present.
- `artifact_sha256`, when present, is a lowercase 64-character SHA-256 hex value.
- `(set_id, version)` is unique.
- Indexes exist on `set_id`, `base_model_id`, and `lora_status`.
- `trg_loras_updated_at` maintains `updated_at`.

Relationships:

```text
voice_lora_sets 1:n loras
models 1:n loras
loras 1:0/1 source_file_lists
loras 1:0/1 training_jobs
chats n:1 loras
```

Notes:

- `save_path` stores one canonical immutable adapter **directory prefix**, never an individual
  JSON or safetensors object:
  `s3://<bucket>/adapters/{user_id}/{training_job_id}/{artifact_version}/`.
- `artifact_sha256` is the SHA-256 of the exact published `artifact_manifest.json` bytes. Together,
  `save_path`, `artifact_version`, and `artifact_sha256` are the stable identity passed to Working.
- `display_version` is user-editable UI text such as `V1` / `V2`; `version` remains internal
  ordering.
- A created, queued, running, failed, or canceled row may exist so frontend can show status and
  file-list history.

### 2.5 `source_file_lists`

A file batch attached to a LoRA version. A LoRA has at most one file batch.

SQL fields:

```text
id uuid PK default gen_random_uuid()
lora_id uuid not null unique FK loras.id on delete cascade
upload_time timestamptz not null default now()
file_count integer not null default 0
```

Constraints:

- `file_count` must be nonnegative.

Relationships:

```text
loras 1:0/1 source_file_lists
source_file_lists 1:n source_files
```

### 2.6 `source_files`

Per-file metadata for a LoRA training batch.

SQL fields:

```text
id uuid PK default gen_random_uuid()
file_list_id uuid not null FK source_file_lists.id on delete cascade
file_name text not null
file_path_local text nullable
file_path_server text nullable
file_size bigint nullable
file_status text not null default 'uploaded'
upload_time timestamptz not null default now()
deleted_at timestamptz nullable
```

Constraints and indexes:

- `file_name` must not be blank.
- `file_size` must be nonnegative when present.
- `file_status` must be `uploaded`, `deleted`, or `error`.
- Index exists on `file_list_id`.

Notes:

- Uploaded source files are training inputs, not durable product assets.
- File contents may be deleted after training while metadata remains for LoRA info UI.

### 2.7 `training_jobs`

GPU training job status record.

SQL fields:

```text
id uuid PK default gen_random_uuid()
lora_id uuid not null unique FK loras.id on delete cascade
model_id uuid not null FK models.id on delete restrict
gpu_job_id text nullable
training_log_path text nullable
training_cost numeric(12, 4) nullable
status text not null default 'queued'
error_message text nullable
created_at timestamptz not null default now()
queued_at timestamptz nullable
started_at timestamptz nullable
last_heartbeat_at timestamptz nullable
ended_at timestamptz nullable
instance_id text nullable
dataset_s3_uri text nullable
adapter_s3_uri text nullable
artifact_version text nullable
artifact_sha256 text nullable
checkpoint_prefix text nullable
metrics_path text nullable
cancel_requested_at timestamptz nullable
```

Constraints and indexes:

- `status` must be `queued`, `running`, `succeeded`, `failed`, or `canceled`.
- `training_cost` must be nonnegative when present.
- `artifact_version` and `artifact_sha256` are either both null or both present.
- `artifact_sha256`, when present, is a lowercase 64-character SHA-256 hex value.
- Indexes exist on `model_id`, `status`, and `last_heartbeat_at`.

Relationships:

```text
loras 1:0/1 training_jobs
models 1:n training_jobs
```

Notes:

- Failed jobs should record `error_message`.
- API/job code should keep submissions idempotent at the service layer.
- `adapter_s3_uri` points at the exact completed immutable version prefix:
  `s3://<bucket>/adapters/{user_id}/{job_id}/{artifact_version}/`.
- `adapterOutputPrefix` in the SQS request remains the parent
  `s3://<bucket>/adapters/{user_id}/{job_id}/`; Training selects `artifact_version`, publishes
  below that parent, and returns the exact final prefix in the successful callback.
- `dataset_s3_uri` should point at `s3://<bucket>/datasets/{user_id}/{dataset_id}/processed.jsonl`.
- `gpu_job_id` is optional in the SQS + ASG design. The backend canonical job id is
  `training_jobs.id`; the SQS message and S3 adapter prefix are keyed from this id.

### 2.7a `artifact_cleanup_outbox`

Durable cleanup work for a soft-deleted LoRA artifact. Database history remains, while the exact
published S3 version prefix is removed asynchronously/retryably.

SQL fields:

```text
id uuid PK
lora_id uuid not null unique FK loras.id on delete cascade
bucket_name text not null
object_prefix text not null unique
completed_at timestamptz nullable
attempt_count integer not null default 0
last_error text nullable
created_at timestamptz not null default now()
```

Constraints and indexes:

- `bucket_name` must not be blank.
- `object_prefix` must match the scoped `adapters/.../` prefix shape and end with `/`.
- Index exists on `completed_at` so pending work can be drained.

Notes:

- A delete request first validates the canonical bucket/user/job/version identity, records cleanup
  work in the same database transaction as the logical delete, then attempts S3 cleanup.
- Cleanup lists and deletes every object under that one exact immutable version prefix, including
  `adapter_config.json`, `adapter_model.safetensors`, metrics, manifest, and `READY`.
- A storage failure does not restore a deleted style/version. The outbox retains the error and is
  retried by later delete traffic or the cleanup drain command.
- For a versioned S3 bucket, request-time cleanup removes the current namespace. Terraform must
  define the approved lifecycle for noncurrent versions and expired delete markers.
- This table is only for trained adapter artifacts. Temporary source-object cleanup uses exact
  object keys and must never delete the durable dataset prefix.

### 2.7b `source_upload_batches`

Presigned S3 upload staging batch. Its `id` is also the public `datasetId`.

SQL fields:

```text
id uuid PK default gen_random_uuid()
user_id uuid not null FK user_profiles.id on delete cascade
status text not null default 'presigned'
dataset_s3_uri text nullable
created_at timestamptz not null default now()
completed_at timestamptz nullable
```

Constraints and indexes:

- `status` must be `presigned`, `completed`, or `error`.
- Index exists on `user_id`.

### 2.7c `source_upload_files`

Historical per-object staging metadata created by the superseded presigned-upload flow. New
multipart uploads write directly to `source_files` instead.

SQL fields:

```text
id uuid PK default gen_random_uuid()
batch_id uuid not null FK source_upload_batches.id on delete cascade
file_name text not null
file_size bigint nullable
content_type text nullable
sha256 text nullable
object_key text not null unique
file_status text not null default 'presigned'
created_at timestamptz not null default now()
uploaded_at timestamptz nullable
```

Constraints and indexes:

- `file_name` must not be blank.
- `file_size` must be nonnegative when present.
- `file_status` must be `presigned`, `uploaded`, `deleted`, or `error`.
- Index exists on `batch_id`.

### 2.8 `workspaces`

Workspace/project grouping for chats.

SQL fields:

```text
id uuid PK default gen_random_uuid()
user_id uuid not null FK user_profiles.id on delete cascade
workspace_name text not null
description text nullable
created_at timestamptz not null default now()
updated_at timestamptz not null default now()
```

Constraints and triggers:

- `workspace_name` must not be blank.
- `(user_id, workspace_name)` is unique.
- `trg_workspaces_updated_at` maintains `updated_at`.

Relationships:

```text
user_profiles 1:n workspaces
workspaces 1:n chats
```

### 2.9 `chats`

Chat session configuration.

SQL fields:

```text
id uuid PK default gen_random_uuid()
user_id uuid not null FK user_profiles.id on delete cascade
workspace_id uuid not null FK workspaces.id on delete cascade
title text not null
model_id uuid not null FK models.id on delete restrict
lora_id uuid not null FK loras.id on delete restrict
summary_text text nullable
created_at timestamptz not null default now()
updated_at timestamptz not null default now()
```

Constraints, indexes, and triggers:

- `title` must not be blank.
- Indexes exist on `user_id`, `workspace_id`, `model_id`, and `lora_id`.
- `trg_chats_updated_at` maintains `updated_at`.

Relationships:

```text
user_profiles 1:n chats
workspaces 1:n chats
models 1:n chats
loras 1:n chats
chats 1:n messages
```

Notes:

- Generation resolves `model_id` and `lora_id` from `chats`.
- Backend must validate the selected LoRA belongs to the selected base model.
- `summary_text` is the MVP summary memory field. There is no separate `chat_summaries` table.

### 2.10 `messages`

Chat history and generated markdown content.

SQL fields:

```text
id bigserial PK
chat_id uuid not null FK chats.id on delete cascade
sequence_number integer not null
role text not null
content text not null
token_count integer nullable
created_at timestamptz not null default now()
```

Constraints and indexes:

- `sequence_number` must be positive.
- `role` must be `system`, `user`, or `assistant`.
- `token_count` must be nonnegative when present.
- `(chat_id, sequence_number)` is unique.
- Index exists on `(chat_id, created_at)`.

Notes:

- Generated markdown lives in `messages.content`.
- Markdown download is a frontend behavior using the current message content.
- There is no `outputs` table in the MVP schema.

## 3. Explicitly Excluded Tables

Do not implement these in the MVP schema:

```text
paired_dataset_items
outputs
training_prompt_artifacts
chat_agent_prompts
chat_summaries
subscription_plans
user_subscriptions
```

Rationale:

- `paired_dataset_items` is deferred; uploaded source files are temporary training inputs.
- `outputs` is unnecessary while generated markdown is stored in `messages.content`.
- `training_prompt_artifacts`, `chat_agent_prompts`, and separate `chat_summaries` are later-stage
  scaling concerns.
- Subscription state is represented by `user_profiles.plan` in MVP.

## 4. Core Flows

### 4.1 Create / Train LoRA

1. User creates or selects a `voice_lora_sets` row.
2. Backend creates a `loras` row with target `base_model_id`, `version`, and
   `lora_status='created'`.
3. Frontend uploads each source to `POST /api/v1/source/upload` as multipart data.
4. Backend converts supported files to Markdown, uploads them to S3, and creates one
   `source_file_lists` row for the LoRA plus one or more `source_files` rows. The file-list ID is
   the dataset ID used in the S3 object layout.
5. Backend ensures a dataset object exists at
   `s3://<bucket>/datasets/{user_id}/{dataset_id}/processed.jsonl`.
6. Backend creates or reuses a `training_jobs` row with `status='queued'`.
7. Backend sends an SQS message containing `sourceObjectKeys`; ASG, not backend, launches training
   capacity.
8. On worker heartbeat through `POST /api/v1/internal/training-jobs/{jobId}/status`, backend updates
   `loras.lora_status='running'` and `training_jobs.status='running'`.
9. On success, Training has already published a complete immutable directory under
   `adapterOutputPrefix/{artifactVersion}/` and written `READY` last. Backend validates the exact
   canonical prefix, then atomically stores `loras.save_path`, `artifact_version`, and
   `artifact_sha256` on both `loras` and `training_jobs` while marking them `succeeded`.
10. On failure, backend updates `loras.lora_status='failed'`, `training_jobs.status='failed'`, and
   `training_jobs.error_message`.
11. On cancel, backend updates `loras.lora_status='canceled'` and
   `training_jobs.status='canceled'`.
12. Source file content is deleted after success, failure, or cancel while metadata rows remain.
13. Deleting a style/version remains a DB soft delete, but it also enqueues and attempts removal of
    each exact final adapter version prefix. Cleanup is retryable through
    `artifact_cleanup_outbox`; dataset prefixes are out of scope.

### 4.2 Create Workspace / Chat

1. User creates a `workspaces` row.
2. User creates a `chats` row under a workspace.
3. The chat stores `model_id`, `lora_id`, and optional `summary_text`.
4. Backend validates the selected LoRA matches the selected model before generation.

### 4.3 Generate

1. Frontend sends prompt and `chatId`.
2. Backend loads `chats`.
3. Backend resolves selected `models` and `loras`.
4. Backend validates that the LoRA belongs to the same base model.
5. Backend builds memory from `chats.summary_text` plus recent `messages`.
6. Backend calls self-hosted vLLM with the selected LoRA adapter.
7. Backend writes user and assistant entries to `messages`.
8. Frontend renders assistant markdown from `messages.content` and can download it directly.

### 4.4 Update Source Files or Base Model

1. User uploads new files or selects a new base model.
2. Backend creates a new `loras.version`.
3. A new `source_file_lists` batch and `training_jobs` row are attached to that LoRA version.
4. Previous LoRA versions remain visible as historical versions unless deleted by product policy.

## 5. Design Boundary

- Live inference path remains backend -> self-hosted vLLM + selected LoRA adapter.
- No closed-source API should enter runtime generation.
- No post-processing style rewriter model.
- LoRA is the runtime artifact; uploaded source files are temporary training inputs in MVP.
- A LoRA artifact is one immutable directory containing at minimum
  `adapter_config.json`, `adapter_model.safetensors`, `eval_metrics.json`,
  `artifact_manifest.json`, and `READY`. One DB URI identifies that directory; it is not one URI
  per file.
