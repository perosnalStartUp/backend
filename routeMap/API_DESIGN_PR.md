# Backend API Design PR

Date: 2026-06-18

## 1. Scope

This document is based on:

- `routeMap/login&Register.md`
- `routeMap/main-page.md`
- `routeMap/StylePageDesign.md`
- `routeMap/setting.md`
- `routeMap/DATABASE_SCHEMA.md` final 10-table MVP schema
- implementation under `project/`

Goal:

1. summarize the API needs of each page;
2. check whether the current frontend API boundary is reasonable;
3. provide a backend-ready API design proposal.

## 2. Executive Summary

The frontend has already separated API boundaries by domain:

- auth
- workspace
- style
- account

That direction is correct. The main problems are not "missing endpoints", but "contract quality":

1. workspace generation context is under-specified;
2. output persistence should not be a backend resource for MVP;
3. style training API must support real temporary file upload, not metadata-only training;
4. style list/detail boundaries are mixed together;
5. account endpoints are duplicated and not normalized;
6. model catalog is inconsistent between `/app` and `/style`.

## 3. Main Findings

### P1

1. `generate` input is too thin for real backend routing.
   Current frontend only sends `{ prompt, chatId? }`, but the actual generation depends on project/chat, base model, style profile, and likely a specific style version. If `chatId` is absent, the backend cannot know which model/style to use. This is visible in [project/types/workspace.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/workspace.ts:47) and [project/components/MainPage/MainWorkspace.tsx](/Users/eric/Documents/starUp/personal_lora/webPage/project/components/MainPage/MainWorkspace.tsx:72).

2. `outputs` should not be modeled as a backend persistence resource for MVP.
   The current product decision is that generated markdown lives in `messages`, and the frontend markdown view can download the visible content directly. Backend does not need an `outputs` table unless product later needs saved draft documents independent of chat history. Current contract is in [project/lib/api/workspace.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/workspace.ts:93).

3. style training API cannot work with metadata-only input.
   Current style create/version requests only send `filename`, `sizeBytes`, and optional `fingerprint`, while the UI collects actual `File[]`. Backend needs a temporary upload path so the GPU training service can consume the files. After training completes, file content can be deleted while lightweight file-list records remain for the LoRA info view. Current shape is in [project/lib/api/style.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/style.ts:87) and [project/lib/style/client.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/style/client.ts:67).

### P2

4. style list and style detail boundaries are mixed.
   `listStyleProfiles()` returns `StyleProfile[]`, and `StyleProfile` contains `versions[]`, but there is also a dedicated `listVersions(styleId)` endpoint. These two ideas conflict. Sidebar only needs summary data, while detail page needs versions. Current mismatch is in [project/types/style.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/style.ts:49) and [project/lib/api/style.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/style.ts:83).

5. account settings and subscription data are duplicated.
   `getAccountSettings()` already returns subscription info, while `getSubscriptionStatus()` exists separately but is not needed by the current UI. That will create redundant backend reads and duplicate schemas. Current shapes are in [project/types/account.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/account.ts:19) and [project/lib/api/account.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/account.ts:28).

6. user route naming is inconsistent.
   `lib/api/config.ts` defines `/logout`, but `lib/api/account.ts` comments reserve `POST /auth/logout`. Login/register also use top-level `/login` and `/register`, while WeChat uses `/auth/wechat`. Backend should group account lifecycle endpoints under `/user/*`; `auth` is a mechanism, not the business domain. See [project/lib/api/config.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/config.ts:30) and [project/lib/api/account.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/account.ts:11).

### P3

7. `/style` page still boots from mock data and only uses API for create actions.
   That means backend can expose list endpoints, but the current page will not consume them on first load. See [project/components/StylePage/StyleShell.tsx](/Users/eric/Documents/starUp/personal_lora/webPage/project/components/StylePage/StyleShell.tsx:23).

8. base model semantics are inconsistent across pages.
   `/app` uses `Standard / Creative / Precise`, while `/style` uses `Qwen7B V1 / V2 / Qwen8B V1`. The backend should expose one model catalog with capabilities and intended usage. Current mismatch is in [project/lib/workspace/mockData.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/workspace/mockData.ts:10) and [project/lib/style/mockData.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/style/mockData.ts:11).

9. register success redirect is currently inconsistent with product flow.
   Register sends users to `/`, but `/` is still a baseline placeholder page. This is not purely an API issue, but backend onboarding/session design should assume the real landing page is `/app` or onboarding. See [project/components/auth/RegisterForm.tsx](/Users/eric/Documents/starUp/personal_lora/webPage/project/components/auth/RegisterForm.tsx:21) and [project/app/page.tsx](/Users/eric/Documents/starUp/personal_lora/webPage/project/app/page.tsx:1).

## 4. Page-by-Page API Summary

### 4.1 `/login`

Frontend usage:

- `POST /login`
- `GET /user/oauth/wechat/start` or redirect endpoint

Current input:

```ts
type LoginPayload = {
  email: string;
  password: string;
  remember: boolean;
};
```

Current output:

```ts
type AuthResult = {
  user: { id: string; email: string } | null;
  requiresEmailVerification?: boolean;
};
```

Assessment:

- `email/password/remember` is reasonable.
- `remember` should control cookie TTL server-side.
- response is too thin if the frontend later needs onboarding state, session freshness, or profile completeness.

Recommended:

- keep login simple for MVP;
- normalize path to `/user/login`;
- return `user` plus optional `session` summary or `next_step`.

### 4.2 `/register`

Frontend usage:

- `POST /register`
- same WeChat entry as login

Current input:

```ts
type RegisterPayload = {
  email: string;
  password: string;
};
```

Current output:

```ts
type AuthResult = {
  user: { id: string; email: string } | null;
  requiresEmailVerification?: boolean;
};
```

Assessment:

- reasonable for MVP;
- frontend handles confirm password locally, so backend does not need it;
- backend should still enforce password policy;
- if email verification exists, the current `requiresEmailVerification` flag is useful and should stay.

Recommended:

- normalize path to `/user/register`;
- add stable error codes like `EMAIL_ALREADY_EXISTS`, `WEAK_PASSWORD`.

### 4.3 `/app`

Frontend usage today:

- `GET /projects`
- `POST /projects`
- `GET /chats`
- `POST /chats`
- `POST /generate`
- `POST /outputs` currently exists in the frontend, but should become a frontend-only markdown download flow or be treated as a no-op compatibility endpoint
- `GET /account/settings`
- `PATCH /account/profile`
- `POST /logout`

Current create project/chat input:

```ts
type CreateWorkspaceInput = {
  name: string;
  baseModelId: string;
  styleProfileId: string;
};
```

Chat create adds:

```ts
{ projectId?: string }
```

Current generate input:

```ts
type GenerateOutputInput = {
  prompt: string;
  chatId?: string;
};
```

Current generate output:

```ts
type WorkspaceOutput = {
  id: string;
  chatId?: string;
  content: string;
  createdAt: string;
};
```

Assessment:

- project/chat create shape is acceptable for MVP;
- `GET /chats` should support `projectId` filtering or a dedicated nested route;
- `generate` is not sufficient for real model/style resolution;
- `outputs` should not be treated as a persisted backend resource for MVP.

Recommended:

- generation should append user/assistant entries to `messages`;
- markdown download should use the frontend md view content;
- remove or no-op the legacy `POST /outputs` contract unless product later adds saved documents.

### 4.4 `/style`

Frontend usage intended:

- `GET /base-models`
- `GET /styles`
- `POST /styles`
- `DELETE /styles/:styleId`
- `GET /styles/:styleId/versions`
- `POST /styles/:styleId/versions`
- `POST /styles/:styleId/versions/:versionId/activate`
- `DELETE /styles/:styleId/versions/:versionId`
- `POST /training-jobs/:jobId/cancel`

Current create style input:

```ts
type CreateStyleInput = {
  name: string;
  baseModelId: string;
  shortDescription?: string;
  sources: File[];
  constraints?: string;
  remarks?: string;
};
```

Current API payload actually sent:

```ts
{
  name: string;
  baseModelId: string;
  shortDescription?: string;
  sourcesMetadata: Array<{
    filename: string;
    sizeBytes: number;
    fingerprint?: string;
  }>;
  constraints?: string;
  remarks?: string;
}
```

Current create version input:

```ts
type CreateVersionInput = {
  styleProfileId: string;
  baseModelId: string;
  basedOnVersionId?: string;
  generatedVersion: string;
  shortDescription?: string;
  sources: File[];
  constraints?: string;
  remarks?: string;
};
```

Assessment:

- create style and create version product shapes are good;
- `basedOnVersionId`, `constraints`, `remarks` are all useful;
- sending only source metadata is not enough;
- `generatedVersion` should not be trusted as backend source of truth;
- backend should compute final version number and title collision suffix.

Recommended:

- split upload from training creation;
- backend owns `generatedVersion`;
- sidebar should use lightweight style summaries, not full nested versions.

### 4.5 Settings / Account Menu

Frontend usage:

- `GET /me`
- `PATCH /me`
- `POST /logout`

Current frontend boundary:

```ts
type AccountSettings = {
  email: string;
  name: string;
  subscription: {
    currentPlan: "free" | "light" | "heavy";
    plans: SubscriptionPlan[];
  };
};
```

Assessment:

- the UI only needs one read endpoint and one update endpoint;
- separate subscription endpoint is currently unnecessary;
- `PATCH` should return the updated full account object, not only `{ name }`.

Recommended:

- `GET /me`
- `PATCH /me`
- `POST /api/v1/user/logout`

## 5. Recommended API Design

## 5.1 Conventions

Base path:

```text
/api/v1
```

Response conventions:

- success: return resource object or list directly under `data`
- failure: use a stable error envelope

Suggested error shape:

```json
{
  "error": {
    "code": "EMAIL_ALREADY_EXISTS",
    "message": "An account with this email already exists.",
    "details": null
  },
  "requestId": "req_123"
}
```

Suggested success shape:

```json
{
  "data": {},
  "requestId": "req_123"
}
```

This is slightly more verbose than the current frontend direct-object shape, but it is much safer for observability and backend debugging.

## 5.2 User Account

### `POST /api/v1/user/login`

Request:

```json
{
  "email": "name@example.com",
  "password": "secret",
  "remember": true
}
```

Response:

```json
{
  "data": {
    "user": {
      "id": "usr_123",
      "email": "name@example.com",
      "name": "Eric"
    },
    "nextStep": "app"
  }
}
```

### `POST /api/v1/user/register`

Request:

```json
{
  "email": "name@example.com",
  "password": "secret"
}
```

Response:

```json
{
  "data": {
    "user": {
      "id": "usr_123",
      "email": "name@example.com"
    },
    "requiresEmailVerification": true,
    "nextStep": "verify_email"
  }
}
```

### `POST /api/v1/user/logout`

Response:

```json
{
  "data": {
    "success": true
  }
}
```

### `POST /api/v1/user/password/forgot`

Request:

```json
{
  "email": "name@example.com"
}
```

### `GET /api/v1/user/oauth/wechat/start`

Behavior:

- backend 302 to WeChat auth page
- after callback, backend sets session and redirects to frontend `/app` or onboarding

## 5.3 Account

### `GET /api/v1/me`

Response:

```json
{
  "data": {
    "id": "usr_123",
    "email": "eric@example.com",
    "name": "Eric",
    "subscription": {
      "currentPlan": "free",
      "plans": [
        { "id": "free", "name": "Free beta", "status": "current" },
        { "id": "light", "name": "Light", "status": "disabled", "disabledReason": "Coming soon" },
        { "id": "heavy", "name": "Heavy", "status": "disabled", "disabledReason": "Coming soon" }
      ]
    }
  }
}
```

### `PATCH /api/v1/me`

Request:

```json
{
  "name": "Eric Li"
}
```

Response:

```json
{
  "data": {
    "id": "usr_123",
    "email": "eric@example.com",
    "name": "Eric Li",
    "subscription": {
      "currentPlan": "free",
      "plans": []
    }
  }
}
```

## 5.4 Model Catalog

### `GET /api/v1/models`

Purpose:

- one unified catalog for workspace generation and style training

Request query:

- `capability=generation`
- `capability=style_training`

Response:

```json
{
  "data": [
    {
      "id": "qwen7b-v2",
      "name": "Qwen7B V2",
      "displayName": "Qwen 7B V2",
      "modelFamily": "Qwen7B",
      "version": "v2.0",
      "capabilities": ["generation", "style_training"],
      "isAvailable": true,
      "maxTokens": 8192
    }
  ]
}
```

## 5.5 Workspace

### `GET /api/v1/projects`

Response:

```json
{
  "data": [
    {
      "id": "prj_123",
      "name": "Launch writing",
      "defaultModelId": "qwen7b-v2",
      "defaultStyleProfileId": "style_123",
      "defaultStyleVersionId": "ver_456",
      "createdAt": "2026-06-18T10:00:00Z",
      "updatedAt": "2026-06-18T10:00:00Z"
    }
  ]
}
```

### `POST /api/v1/projects`

Request:

```json
{
  "name": "Launch writing",
  "defaultModelId": "qwen7b-v2",
  "defaultStyleProfileId": "style_123",
  "defaultStyleVersionId": "ver_456"
}
```

### `GET /api/v1/chats`

Query:

- `projectId` optional
- `limit` optional
- `cursor` optional

Response:

```json
{
  "data": [
    {
      "id": "chat_123",
      "name": "Newsletter draft",
      "projectId": "prj_123",
      "modelId": "qwen7b-v2",
      "styleProfileId": "style_123",
      "styleVersionId": "ver_456",
      "createdAt": "2026-06-18T10:00:00Z",
      "updatedAt": "2026-06-18T10:00:00Z"
    }
  ],
  "pageInfo": {
    "nextCursor": null
  }
}
```

### `POST /api/v1/chats`

Request:

```json
{
  "name": "Newsletter draft",
  "projectId": "prj_123",
  "modelId": "qwen7b-v2",
  "styleProfileId": "style_123",
  "styleVersionId": "ver_456"
}
```

Notes:

- if `projectId` exists, backend may allow omitted `modelId/style*` and inherit project defaults;
- if frontend always sends explicit values, backend behavior is simpler and more deterministic.

### `POST /api/v1/generations`

This should replace the current `POST /generate`.

Request:

```json
{
  "prompt": "user input",
  "chatId": "chat_123",
  "context": {
    "projectId": "prj_123",
    "modelId": "qwen7b-v2",
    "styleProfileId": "style_123",
    "styleVersionId": "ver_456"
  }
}
```

Rules:

- if `chatId` is present, backend may infer model/style from the chat;
- if `chatId` is absent, `context.modelId` and `context.styleVersionId` should be required;
- backend writes the user prompt and assistant response to `messages`;
- backend does not create an `outputs` row in the MVP schema.

Response:

```json
{
  "data": {
    "message": {
      "id": "msg_456",
      "chatId": "chat_123",
      "status": "completed",
      "content": "# Draft\n\n...",
      "createdAt": "2026-06-18T10:00:00Z"
    }
  }
}
```

### Markdown Download

Purpose:

- frontend downloads the current markdown view content as a file;
- backend persistence is not required beyond the `messages` row.

Optional future backend endpoints, only if product adds saved document management:

- `GET /api/v1/chats/{chatId}/outputs`
- `GET /api/v1/outputs/{outputId}`
- `PATCH /api/v1/outputs/{outputId}`

## 5.6 Style Management

### `GET /api/v1/styles`

Return sidebar-level summaries, not full nested version payloads.

Response:

```json
{
  "data": [
    {
      "id": "style_123",
      "name": "Founder LinkedIn",
      "activeVersionId": "ver_456",
      "sidebarStatus": "training",
      "lastActivityAt": "2026-06-18T10:00:00Z",
      "versionCount": 3
    }
  ]
}
```

### `POST /api/v1/styles`

Create voice/LoRA set and first LoRA version together.

Request:

```json
{
  "name": "Founder LinkedIn",
  "initialVersion": {
    "baseModelId": "qwen7b-v2",
    "shortDescription": "Original voice",
    "sourceFileListId": "file_list_123",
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
      "id": "style_123",
      "name": "Founder LinkedIn",
      "activeVersionId": null,
      "createdAt": "2026-06-18T10:00:00Z",
      "updatedAt": "2026-06-18T10:00:00Z"
    },
    "version": {
      "id": "lora_456",
      "generatedVersion": "V1",
      "status": "training"
    },
    "trainingJob": {
      "id": "job_789",
      "status": "training"
    }
  }
}
```

### `GET /api/v1/styles/{styleId}`

Purpose:

- style header level information

### `GET /api/v1/styles/{styleId}/versions`

Response:

```json
{
  "data": [
    {
      "id": "lora_456",
      "styleProfileId": "style_123",
      "generatedVersion": "V2",
      "shortDescription": "Launch posts",
      "baseModelId": "qwen7b-v2",
      "basedOnVersionId": "ver_123",
      "status": "training",
      "sources": [
        {
          "id": "src_1",
          "filename": "founder-posts.md",
          "uploadedAt": "2026-06-18T10:00:00Z",
          "sizeBytes": 12345
        }
      ],
      "remarks": "Added product launch content",
      "constraints": "Maintain directness",
      "createdAt": "2026-06-18T10:00:00Z",
      "updatedAt": "2026-06-18T10:00:00Z",
      "trainingJobId": "job_789"
    }
  ]
}
```

### `POST /api/v1/styles/{styleId}/versions`

Request:

```json
{
  "baseModelId": "qwen7b-v2",
  "basedOnVersionId": "ver_123",
  "shortDescription": "Launch posts",
  "sourceFileListId": "file_list_123",
  "constraints": "Maintain directness",
  "remarks": "Retry with launch corpus"
}
```

Important:

- version display text is user-editable text, not a trusted numeric identifier;
- frontend may suggest a default label such as `V1` / `V2`, but backend stores the final
  display label and a separate internal ordering value;
- creating a version makes it visible immediately in a non-usable pre-training state
  such as `created` / `draft`;
- the version cannot be activated or used for chat until training reaches `succeeded`.

### `POST /api/v1/styles/{styleId}/versions/{versionId}/training-jobs`

Submit an existing style version to the AWS SQS training queue. Backend does not start EC2
instances directly.

Request:

```json
{
  "sourceUploadBatchId": "upload_batch_123"
}
```

Response:

```json
{
  "data": {
    "jobId": "job_789",
    "status": "queued",
    "datasetS3Uri": "s3://bucket/datasets/user_123/dataset_456/processed.jsonl",
    "adapterOutputPrefix": "s3://bucket/adapters/user_123/job_789/"
  }
}
```

Important:

- creating the style/version and submitting GPU training are separate operations;
- backend creates or reuses one idempotent `training_jobs` row for the version;
- backend sends one SQS message with `jobId`, `userId`, `loraId`, `modelId`, `datasetS3Uri`,
  `adapterOutputPrefix`, `trainingLogPrefix`, `checkpointPrefix`, and `callbackPath`;
- `training_jobs.status` becomes `queued`;
- the linked `loras.lora_status` becomes `queued`;
- source file contents are deleted after training reaches `succeeded`, `failed`, or `canceled`;
  source metadata and durable dataset metadata remain in DB.

Training job states are:

```text
queued -> running -> succeeded
queued -> running -> failed
queued -> canceled
queued -> running -> canceled
```

Do not use the old `training` / `succeed` / `error` status names in new API responses.

### `POST /api/v1/internal/training-jobs/{jobId}/status`

Internal training-agent callback. This route mutates backend job state, so it uses POST and keeps the
backend job id in the path.

Request:

```json
{
  "status": "running",
  "instanceId": "i-0123456789abcdef0",
  "progressPct": 42.5,
  "adapterS3Uri": null,
  "artifactVersion": null,
  "artifactSha256": null,
  "trainingLogPath": "s3://bucket/training-logs/job_789/stdout.log",
  "metricsS3Uri": "s3://bucket/training-logs/job_789/metrics.json",
  "errorMessage": null
}
```

`adapterS3Uri`, `artifactVersion`, and `artifactSha256` are all required when
`status=succeeded` and all forbidden for other states. The successful URI must be exactly
`s3://<configured-bucket>/adapters/{userId}/{jobId}/{artifactVersion}/`;
`artifactSha256` is the lowercase SHA-256 of the exact `artifact_manifest.json` bytes.
`errorMessage` is required when `status=failed`.

Response:

```json
{
  "data": {
    "jobId": "job_789",
    "status": "running",
    "accepted": true
  }
}
```

Important:

- this is not a public user route;
- require callback authentication, for example a shared token or equivalent internal auth;
- repeated terminal callbacks must return 200 after confirming the stored terminal state;
- training instances must not connect to RDS or receive DB credentials.

### `POST /api/v1/styles/{styleId}/versions/{versionId}/activate`

Response:

```json
{
  "data": {
    "styleId": "style_123",
    "activeVersionId": "ver_456"
  }
}
```

### `POST /api/v1/training-jobs/{jobId}/cancel`

Response:

```json
{
  "data": {
    "jobId": "job_789",
    "status": "canceled"
  }
}
```

Important:

- only active training jobs can be canceled;
- `training_jobs.status` becomes `canceled`;
- linked `loras.lora_status` becomes `canceled`;
- canceled versions remain visible in version history but cannot be activated or used for chat.

### `DELETE /api/v1/styles/{styleId}/versions/{versionId}`

Rule:

- delete is a soft delete: set the LoRA/version status to `deleted`;
- reject deleting the active version until another succeeded version is activated or the active
  pointer is cleared by an explicit product flow;
- if any chat references the version, do not physically delete the row because historical chats
  still need a stable model/style reference;
- soft-deleted versions are hidden from normal selectors and cannot be activated or used for chat.
- if the version has a committed artifact, backend durably enqueues deletion of its exact validated
  immutable version prefix and attempts the S3 cleanup immediately; failure remains retryable and
  does not change the logical-delete result.

### `DELETE /api/v1/styles/{styleId}`

Rule:

- delete is a soft delete: set `voice_lora_sets.set_status = 'deleted'`;
- associated versions should be hidden from normal style/version lists;
- physical deletion is not part of the MVP API because chats may reference historical LoRA
  versions through `chats.lora_id`.
- each committed version artifact is cleaned through the same exact-prefix cleanup outbox. Dataset
  prefixes and source metadata are not part of adapter cleanup.

## 5.7 Source Upload

Current contract, updated 2026-07-22:

### `POST /api/v1/source/upload`

Use `multipart/form-data`:

```text
loraId    required UUID
file      required .md, .docx, or .doc file
localPath optional source metadata
```

FastAPI receives the file bytes, converts supported Word files to Markdown, uploads the normalized
content to AWS S3 using backend environment credentials, and persists the S3 object key. The
`source_file_lists.id` is the dataset id used in the object layout:

```text
datasets/{user_id}/{source_file_list_id}/source/{source_id}/{filename}.md
```

The public `/api/v1/source-files/presign` route is removed. The historical
`/api/v1/source-files/complete` route remains temporarily available only for already-issued staging
batches and is not part of the current frontend flow.

After the training flow completes, temporary uploaded source content can be deleted. Durable dataset
metadata and lightweight source rows remain for status and LoRA info display.

AWS S3 layout is fixed:

```text
s3://<bucket>/datasets/{user_id}/{dataset_id}/raw.jsonl
s3://<bucket>/datasets/{user_id}/{dataset_id}/processed.jsonl
s3://<bucket>/adapters/{user_id}/{job_id}/{artifact_version}/adapter_config.json
s3://<bucket>/adapters/{user_id}/{job_id}/{artifact_version}/adapter_model.safetensors
s3://<bucket>/adapters/{user_id}/{job_id}/{artifact_version}/eval_metrics.json
s3://<bucket>/adapters/{user_id}/{job_id}/{artifact_version}/artifact_manifest.json
s3://<bucket>/adapters/{user_id}/{job_id}/{artifact_version}/READY
s3://<bucket>/training-logs/{job_id}/stdout.log
s3://<bucket>/training-logs/{job_id}/stderr.log
s3://<bucket>/training-logs/{job_id}/metrics.json
s3://<bucket>/checkpoints/{job_id}/checkpoint-*/
```

`adapterOutputPrefix` is the job parent ending at `{job_id}/`. Training publishes an immutable
child directory, uploads the payload and manifest first, and writes `READY` last. Backend stores one
final directory URI plus its version and manifest hash; it does not add per-file DB path columns.

## 6. Mapping: Frontend Current Contract vs Recommended Backend Contract

| Area | Current frontend | Recommended backend |
| --- | --- | --- |
| User account | `/login`, `/register`, `/logout`, `/auth/wechat` | `/user/*` normalized |
| Account | `getAccountSettings()` + `getSubscriptionStatus()` | `GET /me` only for read |
| Models | workspace mock vs style mock split | one `/models` catalog |
| Projects | good MVP shape | keep, but add timestamps/default version |
| Chats | global list only | add `projectId`, pagination |
| Generate | `{ prompt, chatId? }` | add explicit context or infer from persisted chat |
| Save output | `POST /outputs { id }` | no backend persistence for MVP; frontend downloads md view |
| Styles list | returns nested versions implicitly | summary list only |
| Style create/version | metadata only | upload temporary files, then use `sourceFileListId` |
| Version display label | frontend-generated label | user-editable text with backend storage and internal ordering |
| Style/version delete | unspecified | soft delete to preserve chat references |

## 7. Backend Implementation Priority

Recommended order:

1. auth normalization: login/register/logout/wechat
2. account read/update: `GET /me`, `PATCH /me`
3. unified model catalog: `GET /models`
4. workspace persistence: projects/chats/generations/messages
5. source upload pipeline
6. style training orchestration
7. style activation/cancel/delete actions

## 8. Suggested Frontend Follow-Up

After backend aligns to this design, frontend should be adjusted in four places:

1. `/style` initial load should call real `listStyleProfiles()` and `listVersions()`;
2. `/app` should stop using mock `BASE_MODELS` and `STYLE_PROFILES`;
3. generation should send explicit style version context;
4. style create/version flow should upload source files first, then submit a `sourceFileListId`.
