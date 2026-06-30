# Backend Database Schema

Date: 2026-06-30

This document records the final MVP database design. The visual design reference is:

- [mvp_database_design.png](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/mvp_database_design.png)
- [DB SQL README](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/README.md)

This design has exactly 10 product tables:

```text
user_profile
work_space_sets
voice_lora_sets
models
loras
sourceFiles_list
sourceFiles
training
chats/session
messages
```

If ORM models, Alembic migrations, or API implementation disagree with this document, treat this
document and the PNG design as authoritative for the MVP.

## 1. Final MVP Design Decision

The backend schema should stay lightweight for the current startup phase. The goal is to support:

- account/profile settings;
- workspaces/projects;
- chat sessions and message history;
- base model catalog;
- user voice/LoRA sets;
- LoRA version records;
- temporary source file uploads for training;
- GPU training job status.

The current product decision is:

- uploaded source files are training inputs, not durable product assets;
- after a training flow completes, source file content may be deleted;
- the database may keep lightweight file-list records needed by the LoRA info UI;
- no `paired_dataset_items` table is required for MVP;
- no `outputs` table is required for MVP because markdown download is handled by the frontend from the current message/output view;
- base model changes or source updates create a new LoRA version, for example `LoRA A V1 -> LoRA A V2`.

This differs from the earlier heavier design, which assumed durable paired datasets and automatic retraining without requiring users to re-upload source files.

## 2. Core Tables

### 2.1 `user_profile`

App-level user profile.

Suggested fields:

```text
uuid
name
email
password_hash nullable
plan
create_time
update_time
```

Notes:

- If Supabase Auth is used, do not store passwords here.
- If backend owns auth, store only `password_hash`, never plaintext passwords.
- `user_profile 1:n work_space_sets`.
- `user_profile 1:n voice_lora_sets`.

### 2.2 `work_space_sets`

Workspace/project grouping for chats.

Suggested fields:

```text
uid_workspace
uuid FK
workspace_name
desc
create_time
```

Relationship:

```text
user_profile 1:n work_space_sets
work_space_sets 1:n chats/session
```

### 2.3 `voice_lora_sets`

User-visible voice/style container. One user can own multiple voice/style sets.

Suggested fields:

```text
uid_set
uuid FK
set_name
set_status
```

Relationship:

```text
user_profile 1:n voice_lora_sets
voice_lora_sets 1:n loras
```

### 2.4 `models`

Base model catalog used by generation and training.

Suggested fields:

```text
uid_model
model_name
max_content
max_output
```

Relationship:

```text
models 1:n loras
chats/session n:1 models
```

Notes:

- Business logic should use `uid_model` / `uid_base_model` as the durable reference.
- `base_model_name` in other tables should be treated as display-only duplication if kept.

### 2.5 `loras`

User-visible LoRA version record. A row can represent a LoRA version that is training, failed, or ready.

Suggested fields:

```text
uid_lora
uid_set FK
base_model_name
uid_base_model FK
version
lora_name
lora_status
desc
save_path
create_time
update_time
```

Relationship:

```text
voice_lora_sets 1:n loras
models 1:n loras
loras 1:1 sourceFiles_list
loras 1:0/1 training
chats/session n:1 loras
```

Notes:

- `lora_status` should cover at least `training`, `succeed`, and `error`.
- A failed or still-training LoRA row may exist so the frontend can show status and the associated file list in the LoRA info view.
- `save_path` points to the trained adapter artifact when training succeeds.
- The SQL implementation represents the LoRA/file-list 1:1 relation with `source_file_lists.lora_id`, not a duplicate `loras.uid_file_list`, to avoid circular foreign keys.

### 2.6 `sourceFiles_list`

A file batch attached to a LoRA version for frontend display and training traceability.

Suggested fields:

```text
uid_file_list
uid_lora FK
upload_time
counts
```

Relationship:

```text
loras 1:1 sourceFiles_list
sourceFiles_list 1:n sourceFiles
```

Notes:

- This is intentionally attached to `loras` because the frontend LoRA info page needs to show which files were used for that LoRA version.
- It should not be treated as a durable training dataset.

### 2.7 `sourceFiles`

Per-file records for a LoRA's uploaded training batch.

Suggested fields:

```text
uid_file
uid_file_list FK
file_name
file_path_local
file_path_server
file_size
upload_time
files
```

Notes:

- File contents are temporary and may be deleted after the training flow completes.
- The table exists to support upload/training flow and the LoRA info UI, not long-term retraining.
- If file paths are deleted after training, application code must not assume `file_path_local` or `file_path_server` remains downloadable.

### 2.8 `training`

GPU training job status record.

Suggested fields:

```text
uid_training
uid_lora FK
uid_model FK
gpu_job
training_log_path
create_time
end_time
training_cost
status
```

Status values:

```text
succeed
training
error
```

Relationship:

```text
loras 1:0/1 training
models 1:n training
```

Notes:

- Frontend only needs training status from this table.
- A training failure can leave the LoRA row in `lora_status=error`.
- Retry can reuse still-available temporary files during the same flow; after file deletion, a new training/version flow requires re-upload.

### 2.9 `chats/session`

Chat session configuration.

Suggested fields:

```text
uid_chat
uid_workspace FK
title
uid_model FK
uid_lora FK
summary_text
create_time
```

Relationship:

```text
work_space_sets 1:n chats/session
models 1:n chats/session
loras 1:n chats/session
chats/session 1:n messages
```

Notes:

- Generation should use the chat's selected `uid_model` and `uid_lora`.
- Backend should validate that the selected LoRA was trained for the selected base model.

### 2.10 `messages`

Chat history and generated markdown content.

Suggested fields:

```text
id_message PK auto-growth
uid_session FK
seq
role
content
token_count
create_time
```

Notes:

- The generated assistant content lives here.
- No separate `outputs` table is needed for MVP.
- Markdown download is a frontend behavior using the current markdown view content.

## 3. Explicitly Excluded / Deferred Tables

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

- `paired_dataset_items` is only needed if the product promises retraining after deleting source files without asking the user to upload again.
- `outputs` is unnecessary while generated markdown is stored as assistant messages and downloaded client-side.
- prompt artifacts, separate chat prompt history, summaries, and subscription plan normalization are later-stage scaling concerns.

## 4. Core Flows

### 4.1 Create / Train LoRA

1. User creates or selects a `voice_lora_sets` row.
2. Backend creates a `loras` row with the target `uid_base_model`, version, and `lora_status=training`.
3. Backend creates `sourceFiles_list` and `sourceFiles` records for the uploaded files.
4. Backend uploads temporary file content to the training process or temporary storage.
5. Backend creates a `training` row and sends the job to the GPU service.
6. On success, backend updates `loras.lora_status=succeed` and `loras.save_path`.
7. On failure, backend updates `loras.lora_status=error` and `training.status=error`.
8. Source file content may be deleted after the training flow completes.

### 4.2 Generate

1. Frontend sends prompt and `uid_chat`.
2. Backend loads `chats/session`.
3. Backend resolves selected `uid_model` and `uid_lora`.
4. Backend validates that the LoRA belongs to the same base model.
5. Backend calls self-hosted vLLM with the selected LoRA adapter.
6. Backend writes user and assistant entries to `messages`.
7. Frontend renders assistant markdown and can download it directly.

### 4.3 Update Source Files or Base Model

1. User uploads new files or selects a new base model.
2. Backend creates a new `loras.version`.
3. New source file batch and training job are attached to that LoRA version.
4. Previous LoRA versions remain visible as historical versions unless deleted by product policy.

## 5. Design Boundary

- Live inference path remains backend -> self-hosted vLLM + selected LoRA adapter.
- No closed-source API should enter runtime generation.
- No post-processing style rewriter model.
- LoRA is the runtime artifact; source files are temporary training inputs in MVP.
