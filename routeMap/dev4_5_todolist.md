# dev4_5_todolist

Date: 2026-07-02
Last frontend/backend integration audit: 2026-07-22

## Goal

This document records the backend work still needed after checking the current implementation
against the `ai/` rules and `routeMap/` API design docs.

Current test status:

```bash
conda run -n appDev python -m pytest -q
```

Result:

```text
60 passed, 10 deprecation warnings (verified 2026-07-22)
```

`ruff check app alembic tests`, `mypy app`, the frontend lint/typecheck/build, and the localhost
browser flow also pass. Local PostgreSQL is at Alembic `20260722_0004 (head)`.

## Current Completed Scope

- FastAPI app foundation: health routes, CORS, request id middleware, error envelope.
- Final MVP SQLAlchemy models plus reliability tables:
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
  - `user_sessions`
  - `training_outbox`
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
  - `POST /api/v1/chats/{chat_id}/generate`
  - self-hosted vLLM LoRA load + OpenAI-compatible chat completion
  - transactional user/assistant message persistence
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
- Source upload and training dispatch:
  - `POST /api/v1/source/upload` receives multipart files and uploads Markdown to AWS S3
  - `GET /api/v1/source/metadata?loraId=...`
  - `POST /api/v1/styles/{style_id}/versions/{version_id}/training-jobs`
  - SQS messages include the uploaded `sourceObjectKeys`
  - DB-backed outbox preserves failed SQS publications for idempotent retry
  - `.txt`, `.md`, `.doc`, `.docx`; minimum 3 files; 5 MiB/file; 100 MiB/set
  - active-content SHA-256 deduplication and per-LoRA serialized uploads

## Frontend Integration Audit - 2026-07-22

The current frontend was checked from:

```text
/Users/eric/Documents/starUp/personal_lora/webPage/project
```

### Contract Ownership Decisions

- For equivalent functionality with different paths, the frontend follows the existing backend
  business-domain paths.
- Do not add compatibility aliases for:
  - `/api/v1/account/settings` or `/api/v1/account/profile`;
  - `/api/v1/me`;
  - `/api/v1/models`;
  - `/api/v1/generate`;
  - `/api/v1/outputs`.
- Canonical account routes remain `/api/v1/user/account/settings` and
  `/api/v1/user/account/profile`.
- Canonical model catalog remains `/api/v1/base-models`.
- Canonical generation route remains `/api/v1/chats/{chat_id}/generate` with `{ "content": ... }`.
- Generated assistant content is persisted as `messages`; there is no separate MVP `outputs`
  resource.
- Model and LoRA selection belongs to a chat. A project/workspace does not persist model/style
  defaults in the current backend schema.

### Frontend Adaptation Completed

- Auth uses `/api/v1/user/login`, `/api/v1/user/register`, and `/api/v1/user/logout` with the
  backend HttpOnly session cookie.
- Account settings/profile use the canonical `/api/v1/user/account/*` routes.
- Backend error envelopes (`error.code`, `error.message`, `details`, `requestId`) are parsed by one
  frontend request adapter.
- Project, chat, model, style, message, and generation `{ "data": ... }` responses are unwrapped at
  the frontend API boundary.
- New chats now send backend fields `projectId`, `title`, `modelId`, and the selected style's
  `activeVersionId` as `loraId`.
- Generation now calls `/api/v1/chats/{chat_id}/generate`, sends `{ "content": ... }`, and maps the
  returned assistant `MessageRead` to the doc-panel output type.
- Chat history reads `/api/v1/chats/{chat_id}/messages` and displays persisted assistant messages.
- The frontend no longer calls `/api/v1/outputs`.
- Style/base-model reads use `/api/v1/styles`, `/api/v1/styles/{style_id}/versions`, and
  `/api/v1/base-models`; backend lifecycle statuses are mapped to UI statuses in the frontend
  adapter.
- Style creation now creates the LoRA version first, uploads every selected `File` to FastAPI as
  multipart data, and submits the uploaded version to the training-job endpoint.
- The frontend no longer sends `sourcesMetadata`; source rows are created only after S3 upload
  succeeds.
- Failed training exposes an explicit re-upload dialog. It uploads a new source set and resubmits
  the same failed version/job; deleted S3 inputs are never assumed to remain available.
- Style activate, cancel, and soft-delete actions call the existing backend routes.
- `constraints`, `remarks`, and `basedOnVersionId` persist and round-trip from PostgreSQL.

### Remaining Real-Environment P0 Work

1. Verify the configured dev S3 bucket and SQS queue with a non-production AWS job.
2. Verify that the GPU host can resolve the configured adapter path used by vLLM dynamic LoRA load.
3. Confirm how the worker consumes DB-side cancel requests; backend state alone cannot stop a GPU.

### Remaining P1 Contract/UX Gaps

- `/api/v1/styles` is a summary endpoint, so the frontend currently makes one versions request per
  style to rebuild the existing nested UI model. This is acceptable for small MVP lists; revisit
  only if list size or latency makes the N+1 pattern material.
- Frontend planning docs previously assumed direct Supabase browser auth, while the implemented MVP
  backend owns email/password auth and sessions. Runtime integration now follows the backend. Keep
  the frontend architecture document aligned and do not run two independent auth/session paths.
- Base-model UI metadata is richer than the current backend response. The frontend can use `name`,
  `providerModelId`, `maxContext`, `maxOutput`, and `status`, but descriptions, display naming,
  family, and capability labels need a product decision before adding backend fields.

## Completed P0: Generation Flow

### Implemented

- `POST /api/v1/chats/{chat_id}/generate` validates chat ownership, model, LoRA readiness, save path,
  and model/LoRA match.
- Context is system prompt + optional `summary_text` + configured recent message window + prompt.
- `HttpVllmClient` loads the LoRA through `/v1/load_lora_adapter` and calls
  `/v1/chat/completions`; runtime inference never calls a closed-source API.
- Exactly one user message and one assistant message are committed under a locked chat sequence.
- Timeout, connection, upstream rejection, and invalid response errors have stable API codes.

### Acceptance Criteria

- Generation writes exactly one user message and one assistant message.
- Message sequence numbers remain unique and increasing per chat.
- The response returns the assistant message in camelCase fields.
- Runtime generation does not call closed-source APIs.
- The live path is backend -> self-hosted vLLM + selected LoRA only.
- Tests cover success, vLLM failure, model/LoRA mismatch, unauthorized chat, and blank prompt.

## P0: Source Upload API

### Current Status - Updated 2026-07-22

Implemented:

- `POST /api/v1/source/upload`
- `GET /api/v1/source/metadata?loraId=...`
- `.txt`, `.md`, `.doc`, and `.docx` upload validation.
- At least 3 active uploaded files are required before training submission.
- Each source is at most 5 MiB and the active source set is at most 100 MiB.
- Normalized-content SHA-256 deduplication prevents duplicate active source rows/S3 PUTs.
- FastAPI uploads the normalized Markdown bytes to AWS S3 using the environment-scoped bucket,
  region, and credential chain.
- `.md` files are saved as-is.
- `.docx` files are converted to Markdown before saving.
- legacy `.doc` files use the reserved `SOURCE_DOC_CONVERTER_COMMAND` hook; if no converter is
  configured, the API returns a clear conversion-not-configured error.
- S3 object layout:
  `datasets/{user_id}/{source_file_list_id}/source/{source_id}/{filename}.md`.
- DB insert/update for `source_file_lists` and `source_files`; `file_path_server` stores the S3
  object key.
- Source metadata read from `source_file_lists` / `source_files`.

The training-side saved file is always Markdown. For converted Word uploads, `source_files.file_name`,
`source_files.file_path_server`, and `source_files.file_size` refer to the generated `.md` file, while
`source_files.file_path_local` can preserve the user's original local path.

### Updated AWS Decision - 2026-07-22

The browser sends source files to FastAPI with multipart form data. FastAPI owns AWS credentials,
normalizes supported files to Markdown, and uploads them to S3. The public
`POST /api/v1/source-files/presign` route has been removed.

Target object layout follows the AWS architecture docs:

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

`adapters/{user_id}/{job_id}/` is the queue's canonical parent output prefix. Training publishes one
immutable `{artifact_version}/` child and callbacks the exact child URI, version, and manifest
SHA-256. Do not key adapter output by `adapter_id`; retried submissions for the same backend job
must reuse and verify the committed job outcome.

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

The old staging tables remain in the schema for migration compatibility, and
`POST /api/v1/source-files/complete` remains temporarily available for already-issued historical
batches. New frontend work must use `/source/upload`; no new presigned batch is created.

### Acceptance Criteria

- Frontend can upload actual training files through FastAPI without receiving AWS credentials.
- Backend can pass S3 dataset and adapter prefixes to the training queue.
- Source metadata remains available for version history.
- Source file content can be deleted after training success, failure, or cancel.

## P0: Training Job Submission

### Implemented Backend Scope

- `POST /api/v1/styles/{style_id}/versions/{version_id}/training-jobs`;
- SQS training producer and fixed message contract;
- idempotent reuse of the existing job for queued/running/succeeded submissions;
- internal callback `POST /api/v1/internal/training-jobs/{job_id}/status`;
- callback state updates for running/succeeded/failed/canceled;
- `loras.save_path` update from successful `adapterS3Uri`;
- temporary S3 source cleanup after terminal callbacks;
- a worker's matching `canceled` callback still performs cleanup after the cooperative cancel API
  has already marked the DB job terminal;
- `POST /api/v1/training-jobs/{job_id}/cancel` DB-side cooperative cancellation request.

Backend does not call training instances directly because training GPUs have no inbound route.

`training_jobs.status` must migrate to exactly:

```text
queued, running, succeeded, failed, canceled
```

`loras.lora_status` should use the same job-facing states plus `created` and `deleted` for version
lifecycle boundaries.

`POST /api/v1/internal/training-jobs/{jobId}/status` is the confirmed training-agent callback path.
It is internal, idempotent, and JSON-body based. Expected body fields include `status`,
`instanceId`, `progressPct`, `adapterS3Uri`, `trainingLogPath`, `errorMessage`, and `metricsS3Uri`.

### Remaining Integration Work

1. Verify the configured dev AWS queue and object storage with one non-production end-to-end job.
2. Confirm how a queued/running cancel request is consumed by the training agent; the backend DB
   state alone cannot stop work already running on a GPU instance.

### Acceptance Criteria

- Duplicate submission for the same version cannot create duplicate adapters.
- Failed jobs always record `error_message`.
- Canceled jobs use `canceled`, not generic `error`.
- Source file contents are cleaned up after terminal states while metadata remains.
- Tests cover created -> queued -> running -> succeeded/failed/canceled transitions.

## Resolved: Compatibility And Route Normalization

Decision confirmed during the 2026-07-22 integration audit:

- frontend follows the existing backend paths;
- account remains `/api/v1/user/account/settings` and `/api/v1/user/account/profile`;
- model catalog remains `/api/v1/base-models`;
- generation remains `/api/v1/chats/{chat_id}/generate`;
- generated results remain chat messages, with no `/api/v1/outputs` resource;
- `/api/v1/me`, `/api/v1/models`, `/api/v1/generate`, and legacy `/api/v1/account/*` aliases are
  not current backend work.

Do not re-add these aliases unless a separate external client creates a demonstrated compatibility
requirement.

## Resolved P1: Style Metadata Persistence

### Current State

Style schemas accept:

- `constraints`
- `remarks`
- `basedOnVersionId`

Alembic `20260722_0004` adds `loras.constraints`, `loras.remarks`, and
`loras.based_on_lora_id`. Create/list responses now round-trip all three fields.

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

## Resolved P2: Database-Backed Sessions

### Current State

Sessions use PostgreSQL `user_sessions`; opaque cookie tokens are SHA-256 hashed before storage.
They survive process restart and work across workers/instances sharing the database. Logout revokes
the current row. Logout-all-devices remains future work.

## P2: Summary Memory Maintenance

### Current State

- `chats.summary_text` exists.
- Generation reads `summary_text` when present and the configured recent-message window.
- No summary update trigger exists.

### Required Work

1. Add summary update logic only when long chat behavior needs it.
2. Read summary cadence/window from config, not hardcoded values.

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

1. Canonical account/model/workspace/style paths are now adapted in the frontend; do not solve new
   integration bugs by restoring the removed compatibility-route plan.
2. Real vLLM adapter loading still depends on the GPU host being able to resolve `loras.save_path`.
3. Style create/train reports `Pending` only after backend SQS acceptance. Partial file/SQS failures
   resume the same Style/Version, and terminal training failure requires explicit re-upload.
4. New chat creation requires an active succeeded LoRA. A user with no active style version can
   create a project but cannot create a usable chat; the UI must route that user through training
   and activation first.
5. Frontend source/style actions currently use an API base URL in the browser. CORS and cookie
   settings must remain environment-specific; production must use HTTPS with secure cookies.

## Recommended Development Order

1. Verify multipart upload -> S3 -> SQS against the configured non-production AWS environment.
2. Verify real GPU vLLM LoRA path resolution and runtime loading.
3. Confirm worker-side cancel consumption.
4. Add cursor pagination if the chat list grows beyond simple MVP usage.
5. Add password reset and WeChat OAuth when product priority requires.

## Localhost End-To-End Verification - 2026-07-22

- Environment: Conda `appDev`; PostgreSQL from `.env`; Alembic head `20260722_0004`.
- Fake only: S3 object operations, SQS publish, worker callbacks, and vLLM HTTP server.
- HTTP flow passed: register -> Style -> 3 uploads -> SQS -> failed callback -> S3 cleanup with DB
  metadata retained -> explicit 3-file re-upload -> same job resubmission -> running/succeeded ->
  activate -> Project/Chat -> LoRA load -> generation -> two persisted messages.
- Actual Next.js browser flow passed on localhost, including failed re-upload/retry and generation;
  browser console reported no errors.
- Real AWS/GPU resources were not contacted, as required for this phase.
