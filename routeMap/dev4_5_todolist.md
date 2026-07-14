# dev4_5_todolist

Date: 2026-07-02

## Goal

This document records the backend work still needed after checking the current implementation
against the `ai/` rules and `routeMap/` API design docs.

Current test status:

```bash
conda run -n appDev python -m pytest -q
```

Result:

```text
41 passed, 8 warnings
```

The existing tests pass, but several tests intentionally assert that generation is not implemented
yet.

## Current Completed Scope

- FastAPI app foundation: health routes, CORS, request id middleware, error envelope.
- Final MVP SQLAlchemy models for the 10 product tables:
  - `user_profiles`
  - `workspaces`
  - `voice_lora_sets`
  - `models`
  - `loras`
  - `source_file_lists`
  - `source_files`
  - `training_jobs`
  - `chats`
  - `messages`
- Auth:
  - `POST /api/v1/user/register`
  - `POST /api/v1/user/login`
  - `POST /api/v1/user/logout`
  - legacy aliases: `POST /api/v1/register`, `POST /api/v1/login`, `POST /api/v1/logout`
- Account:
  - `GET /api/v1/user/account/settings`
  - `PATCH /api/v1/user/account/profile`
- Workspace:
  - `GET /api/v1/projects`
  - `POST /api/v1/projects`
- Chat:
  - `GET /api/v1/chats`
  - `POST /api/v1/chats`
  - ownership checks
  - active model validation
  - owned LoRA validation
  - LoRA status validation
  - model/LoRA base-model match validation
- Messages:
  - `GET /api/v1/chats/{chat_id}/messages`
  - `afterSequence` and `limit` support
- Style metadata:
  - `GET /api/v1/base-models`
  - `GET /api/v1/styles`
  - `POST /api/v1/styles`
  - `DELETE /api/v1/styles/{style_id}`
  - `GET /api/v1/styles/{style_id}/versions`
  - `POST /api/v1/styles/{style_id}/versions`
  - `POST /api/v1/styles/{style_id}/versions/{version_id}/activate`
  - `DELETE /api/v1/styles/{style_id}/versions/{version_id}`
  - `POST /api/v1/training-jobs/{job_id}/cancel`

## P0: Generation Flow

### Missing

- `POST /api/v1/chats/{chat_id}/generate` currently returns
  `501 GENERATION_NOT_IMPLEMENTED`.
- No user message is inserted.
- No assistant message is inserted.
- No vLLM client exists.
- No `summary_text + recent N messages` memory assembly exists.
- No legacy compatibility route exists for `POST /api/v1/generate`.

### Required Work

1. Add an inference/vLLM client service.
2. Add config validation for:
   - `VLLM_BASE_URL`
   - `VLLM_API_KEY`
   - generation timeout
   - recent message window size
3. Implement `WorkspaceService.generate_chat_response`.
4. Load and validate the owned chat.
5. Re-check `chats.model_id == loras.base_model_id`.
6. Insert the user message with the next `sequence_number`.
7. Build context using:
   - system/developer prompt
   - `chats.summary_text`, if present
   - recent messages
   - current user prompt
8. Call self-hosted vLLM with the selected LoRA adapter.
9. Insert the assistant message into `messages.content`.
10. Return the assistant message.
11. Add `POST /api/v1/generate` compatibility route that accepts:

```json
{
  "prompt": "Write the launch email.",
  "chatId": "chat_uuid"
}
```

and delegates to the same service method.

### Acceptance Criteria

- Generation writes exactly one user message and one assistant message.
- Message sequence numbers remain unique and increasing per chat.
- The response returns the assistant message in camelCase fields.
- Runtime generation does not call closed-source APIs.
- The live path is backend -> self-hosted vLLM + selected LoRA only.
- Tests cover success, vLLM failure, model/LoRA mismatch, unauthorized chat, and blank prompt.

## P0: Source Upload API

### Status

Implemented in dev4.5:

- `POST /api/v1/source/upload`
- `GET /api/v1/source/metadata?loraId=...`
- `.doc`, `.docx`, and `.md` upload validation.
- Local file persistence under `SOURCE_UPLOAD_LOCAL_DIR`.
- `.md` files are saved as-is.
- `.docx` files are converted to Markdown before saving.
- legacy `.doc` files use the reserved `SOURCE_DOC_CONVERTER_COMMAND` hook; if no converter is
  configured, the API returns a clear conversion-not-configured error.
- DB insert/update for `source_file_lists` and `source_files`.
- Source metadata read from `source_file_lists` / `source_files`.

S3 config is reserved through env fields, but the current implementation writes to the local path
from `SOURCE_UPLOAD_LOCAL_DIR`.

The training-side saved file is always Markdown. For converted Word uploads, `source_files.file_name`,
`source_files.file_path_server`, and `source_files.file_size` refer to the generated `.md` file, while
`source_files.file_path_local` can preserve the user's original local path.

### Updated AWS Decision - 2026-07-14

Production source upload must move to presigned S3 direct upload. FastAPI should no longer proxy
training file bytes in the production path.

Target object layout follows the AWS architecture docs:

```text
s3://<bucket>/
├── datasets/{user_id}/{dataset_id}/raw.jsonl
├── datasets/{user_id}/{dataset_id}/processed.jsonl
├── adapters/{user_id}/{job_id}/adapter_config.json
├── adapters/{user_id}/{job_id}/adapter_model.safetensors
├── adapters/{user_id}/{job_id}/metadata.json
├── training-logs/{job_id}/stdout.log
├── training-logs/{job_id}/stderr.log
├── training-logs/{job_id}/metrics.json
└── checkpoints/{job_id}/checkpoint-*/
```

`adapters/{user_id}/{job_id}/` is the canonical adapter output prefix. Do not key adapter output by
`adapter_id`; retried submissions for the same backend job must target the same prefix.

### Implemented Request Shape

`POST /api/v1/source/upload` uses `multipart/form-data`:

```text
loraId    required UUID, form field
file      required upload file
localPath optional original user-machine path, form field
```

`GET /api/v1/source/metadata` uses:

```text
loraId required UUID query param
```

### Remaining Work

1. Replace local file write with presigned S3 direct upload.
2. Add `POST /api/v1/source-files/presign`.
3. Add `POST /api/v1/source-files/complete`.
4. Persist S3 object metadata in `source_files.file_path_server` or a future explicit object-key
   column.
5. Bind completed uploads to a dataset id and pass `datasets/{user_id}/{dataset_id}/processed.jsonl`
   to training jobs.
6. Add cleanup for temporary source objects after training terminal states while keeping dataset
   metadata durable.

### Design Note

The final 10-table MVP schema has `source_file_lists` attached to a `lora_id`. It does not have
`source_upload_batches` staging tables. The dev4.5 implementation therefore requires `loraId`
when uploading source files. If source uploads must happen before the LoRA row exists later, one of
these must be decided before implementation:

- add staging tables through Alembic, or
- create the LoRA version before presign, then bind uploads directly to that LoRA, or
- use temporary object keys and only persist metadata during `complete`.

Decision update: production uses presigned S3. If uploads must happen before the LoRA row exists,
prefer a staging upload batch through Alembic; otherwise create the LoRA version first and bind
presigned uploads directly to that LoRA.

Do not add tables without an Alembic migration and an explicit schema decision.

### Implemented AWS Source Upload Update - 2026-07-14

Implemented in the `structure_aws_update` work:

- `POST /api/v1/source-files/presign`;
- `POST /api/v1/source-files/complete`;
- `source_upload_batches` and `source_upload_files` staging tables;
- S3 object keys persisted into `source_files.file_path_server` for LoRA version history;
- existing local multipart `POST /api/v1/source/upload` retained as a compatibility path.

Business decision recorded:

- presign can happen before a LoRA version exists, so staging tables are required;
- `complete` binds uploaded source objects to an existing LoRA version;
- training terminal callbacks delete temporary S3 source objects and mark source metadata
  `deleted`, while preserving the DB rows for UI/history.

### Acceptance Criteria

- Frontend can upload actual training files without proxying file bytes through FastAPI.
- Backend can pass S3 dataset and adapter prefixes to the training queue.
- Source metadata remains available for version history.
- Source file content can be deleted after training success, failure, or cancel.

## P0: Training Job Submission

### Missing

- `POST /api/v1/styles/{style_id}/versions/{version_id}/training-jobs`
- SQS training producer.
- Idempotent training submission.
- Training job success/failure update flow.
- Internal training status callback: `POST /api/v1/internal/training-jobs/{jobId}/status`.

Current `POST /api/v1/training-jobs/{job_id}/cancel` only updates DB state. In the AWS design,
backend does not call training instances directly because training GPUs have no inbound route.

### Required Work

1. Add `TrainingService`.
2. Add AWS clients for:
   - SQS `SendMessage`
   - S3 presign / object metadata validation
   - EC2 tagged terminate for zombie cleanup
3. Add SQS message builder for the training agent.
4. Implement submission endpoint.
5. Validate current user owns style/version.
6. Validate version state is `created` or retry-allowed `failed`.
7. Validate source files are uploaded and usable.
8. Create or reuse an idempotent `training_jobs` row.
9. Send one SQS message that includes `jobId`, `userId`, `loraId`, `modelId`, `datasetS3Uri`,
   `adapterOutputPrefix`, `trainingLogPrefix`, and callback path.
10. Set:
    - `training_jobs.status = 'queued'`
    - `loras.lora_status = 'queued'`
11. On worker heartbeat/start through `POST /api/v1/internal/training-jobs/{jobId}/status`, set:
    - `training_jobs.status = 'running'`
    - `loras.lora_status = 'running'`
12. On success callback, set:
    - `training_jobs.status = 'succeeded'`
    - `loras.lora_status = 'succeeded'`
    - `loras.save_path`
13. On failure callback, set:
    - `training_jobs.status = 'failed'`
    - `training_jobs.error_message`
    - `loras.lora_status = 'failed'`
14. On cancel, use cooperative cancellation:
    - `training_jobs.status = 'canceled'`
    - `loras.lora_status = 'canceled'`

`training_jobs.status` must migrate to exactly:

```text
queued, running, succeeded, failed, canceled
```

`loras.lora_status` should use the same job-facing states plus `created` and `deleted` for version
lifecycle boundaries.

`POST /api/v1/internal/training-jobs/{jobId}/status` is the confirmed training-agent callback path.
It is internal, idempotent, and JSON-body based. Expected body fields include `status`,
`instanceId`, `progressPct`, `adapterS3Uri`, `trainingLogPath`, `errorMessage`, and `metricsS3Uri`.

Implemented in the `structure_aws_update` work:

- `POST /api/v1/styles/{style_id}/versions/{version_id}/training-jobs`;
- `POST /api/v1/internal/training-jobs/{job_id}/status`;
- status migration from `training/succeed/error` to `running/succeeded/failed`;
- idempotent reuse of one `training_jobs` row for queued/running/succeeded submissions;
- SQS message contract with fixed dataset, adapter, log, checkpoint, and callback fields;
- internal callback token header `X-Training-Callback-Token`;
- terminal callback cleanup for temporary S3 source objects.

### Acceptance Criteria

- Duplicate submission for the same version cannot create duplicate adapters.
- Failed jobs always record `error_message`.
- Canceled jobs use `canceled`, not generic `error`.
- Source file contents are cleaned up after terminal states while metadata remains.
- Tests cover created -> queued -> running -> succeeded/failed/canceled transitions.

## P1: Compatibility Routes

### Missing

- `GET /api/v1/account/settings`
- `PATCH /api/v1/account/profile`
- `GET /api/v1/me`
- `PATCH /api/v1/me`
- `GET /api/v1/models`
- `POST /api/v1/generate`
- legacy `POST /api/v1/outputs` no-op, if frontend still calls it.

### Required Work

1. Decide which compatibility routes are still needed by the frontend.
2. Add aliases that delegate to the existing services.
3. Do not add `/auth/*` aliases for login/register/logout.
4. Keep response fields camelCase.

### Acceptance Criteria

- Current frontend can call account settings/profile routes without 404.
- Long-term account route `/api/v1/me` exists.
- `/api/v1/models` returns the same active model catalog as `/api/v1/base-models`, or replaces it.
- `POST /api/v1/outputs` either does not exist because frontend removed it, or returns a documented
  no-op response without creating an `outputs` table.

## P1: Account Route Normalization

### Current State

Implemented:

- `GET /api/v1/user/account/settings`
- `PATCH /api/v1/user/account/profile`

Docs recommend:

- `GET /api/v1/me`
- `PATCH /api/v1/me`

Older frontend compatibility may require:

- `GET /api/v1/account/settings`
- `PATCH /api/v1/account/profile`

### Required Work

1. Keep current routes if tests or frontend depend on them.
2. Add `/api/v1/me` and `PATCH /api/v1/me`.
3. Decide whether legacy `/api/v1/account/*` should be restored for frontend compatibility.
4. Include `id` in the `/me` response if following the recommended contract.

## P1: Model Catalog Normalization

### Current State

Implemented:

- `GET /api/v1/base-models`

Docs also recommend:

- `GET /api/v1/models`

### Required Work

1. Add `/api/v1/models` as the normalized unified catalog.
2. Decide whether `/api/v1/base-models` remains as compatibility alias.
3. Optionally support capability filtering later:
   - `capability=generation`
   - `capability=style_training`

## P1: Style Metadata Persistence Gaps

### Current State

Style schemas accept:

- `constraints`
- `remarks`
- `basedOnVersionId`

But the final 10-table schema has no explicit columns for these fields. Current responses return
`constraints`, `remarks`, and `basedOnVersionId` mostly as `null`.

### Required Work

1. Decide whether these fields are MVP requirements.
2. If yes, add schema fields through Alembic and ORM updates.
3. If no, remove or clearly mark them as not persisted in the API contract.

### Acceptance Criteria

- API request fields are not silently discarded.
- Version detail responses reflect persisted data or omit unsupported fields.

## P1: Chat Pagination

### Current State

- `GET /api/v1/chats` accepts `cursor`.
- The service ignores `cursor`.
- Response `pageInfo.nextCursor` is always `null`.

### Required Work

1. Implement cursor pagination or remove the query parameter until needed.
2. Keep sorting stable, currently `updated_at desc, created_at desc`.
3. Add tests for pagination if implemented.

## P2: Password And OAuth Flows

### Missing

- `POST /api/v1/user/password/forgot`
- reset password completion route
- `GET /api/v1/user/oauth/wechat/start`
- OAuth callback handling

### Required Work

1. Confirm whether email/password reset is MVP.
2. Confirm WeChat OAuth product priority.
3. Add routes only after the session and redirect behavior is clear.

## P2: Session Store Upgrade

### Current State

Sessions are in memory.

Known limitations:

- process restart logs users out
- multiple workers cannot share sessions
- multiple machines cannot share sessions

### Required Work

1. Add Redis-backed or DB-backed session store before multi-worker deployment.
2. Keep opaque cookie token behavior.
3. Continue storing only hashed session tokens server-side.

## P2: Summary Memory Maintenance

### Current State

- `chats.summary_text` exists.
- Generation is not implemented.
- No summary update trigger exists.

### Required Work

1. First implement recent-message generation.
2. Add summary update logic only when long chat behavior needs it.
3. Read summary cadence/window from config, not hardcoded values.

## P2: Observability And Operational Controls

### Missing

- structured request logs
- generation/training latency logs
- provider error classification
- rate limits
- deployment health checks beyond basic `/health`

### Required Work

1. Log request id, user id, route, status, latency, and error code.
2. Log provider request id or GPU job id where available.
3. Add rate limits before public beta traffic.

## Frontend Integration Risks

1. If frontend calls `/api/v1/account/settings` or `/api/v1/account/profile`, current backend
   returns 404.
2. If frontend calls `/api/v1/generate` or sends `{ "prompt": "..." }`, current backend has no
   compatible route.
3. If frontend calls `POST /outputs`, current backend has no route and should not add an
   `outputs` table for MVP.
4. Style create/version currently accepts metadata only; real training requires upload content.
5. Style training cannot start because training submission endpoint and provider integration are
   missing.
6. `/style` frontend may still boot from mock data, so backend style list APIs may not be used on
   initial page load until frontend is updated.

## Recommended Development Order

1. Add compatibility aliases needed by the current frontend.
2. Implement generation against vLLM and message persistence.
3. Add source upload flow.
4. Add training submission and worker/provider integration.
5. Normalize `/me` and `/models`.
6. Decide and implement persistence for style `constraints`, `remarks`, and `basedOnVersionId`.
7. Add cursor pagination if the chat list grows beyond simple MVP usage.
8. Add password reset, WeChat OAuth, and persistent session store when product priority requires.
