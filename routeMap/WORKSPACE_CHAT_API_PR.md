# Workspace / Chat API PR

Date: 2026-07-01

## 1. Scope

This PR completes the backend API design for the `/app` workspace flow:

- project/workspace CRUD needed by the current frontend;
- chat creation and listing;
- message history read for an AI-agent style chat page;
- generation entrypoint that writes user and assistant turns to `messages`.

The schema source of truth is the final SQL design:

- [04_workspace_chat.sql](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/04_workspace_chat.sql)
- [03_lora_training.sql](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/03_lora_training.sql)
- [DATABASE_SCHEMA.md](/Users/eric/Documents/starUp/personal_lora/small_backend/routeMap/DATABASE_SCHEMA.md)

Public API can keep the frontend term `projects`, but persistence maps to SQL table `workspaces`.

## 2. Final Route Decision

Use resource routes instead of a generic `/getMessage`.

Recommended:

```text
GET  /api/v1/projects
POST /api/v1/projects
GET  /api/v1/chats
POST /api/v1/chats
GET  /api/v1/chats/{chatId}/messages
POST /api/v1/chats/{chatId}/generate
```

Compatibility aliases may be added only if the current frontend requires them:

```text
POST /api/v1/generate
```

Do not add a long-term public `GET /getMessage` route. It hides the resource boundary and becomes
awkward once the agent UI needs pagination, streaming, retries, or cursor-based sync. The stable
message read API should be `GET /chats/{chatId}/messages`.

## 3. SQL Mapping

### 3.1 Projects API -> `workspaces`

`/projects` is a frontend-facing name. It maps to SQL table `workspaces`.

```text
workspaces.id              -> project.id
workspaces.user_id         -> current user
workspaces.workspace_name  -> project.name
workspaces.description     -> project.description
workspaces.created_at      -> project.createdAt
workspaces.updated_at      -> project.updatedAt
```

### 3.2 Chats API -> `chats`

```text
chats.id            -> chat.id
chats.user_id       -> current user
chats.workspace_id  -> chat.projectId
chats.title         -> chat.title / chat.name
chats.model_id      -> chat.modelId
chats.lora_id       -> chat.loraId
chats.summary_text  -> internal memory summary
chats.created_at    -> chat.createdAt
chats.updated_at    -> chat.updatedAt
```

### 3.3 Messages API -> `messages`

```text
messages.id               -> message.id
messages.chat_id          -> message.chatId
messages.sequence_number  -> message.sequenceNumber
messages.role             -> message.role
messages.content          -> message.content
messages.token_count      -> message.tokenCount
messages.created_at       -> message.createdAt
```

Generated markdown lives in `messages.content`. There is no `outputs` table in the MVP schema.

## 4. API Contracts

All response fields are camelCase.

### 4.1 `GET /api/v1/projects`

Returns the current user's workspaces.

Response:

```json
{
  "data": [
    {
      "id": "workspace_uuid",
      "name": "Launch writing",
      "description": "Launch copy workspace",
      "createdAt": "2026-07-01T16:00:00Z",
      "updatedAt": "2026-07-01T16:00:00Z"
    }
  ]
}
```

### 4.2 `POST /api/v1/projects`

Request:

```json
{
  "name": "Launch writing",
  "description": "Launch copy workspace"
}
```

Behavior:

- Require authenticated user.
- Create `workspaces` row.
- Enforce unique `(user_id, workspace_name)`.
- Return created project object.

Response:

```json
{
  "data": {
    "id": "workspace_uuid",
    "name": "Launch writing",
    "description": "Launch copy workspace",
    "createdAt": "2026-07-01T16:00:00Z",
    "updatedAt": "2026-07-01T16:00:00Z"
  }
}
```

### 4.3 `GET /api/v1/chats`

Query params:

```text
projectId optional
limit optional, default 50
cursor optional
```

Response:

```json
{
  "data": [
    {
      "id": "chat_uuid",
      "projectId": "workspace_uuid",
      "title": "Newsletter draft",
      "modelId": "model_uuid",
      "loraId": "lora_uuid",
      "createdAt": "2026-07-01T16:00:00Z",
      "updatedAt": "2026-07-01T16:00:00Z"
    }
  ],
  "pageInfo": {
    "nextCursor": null
  }
}
```

Behavior:

- Filter by authenticated user.
- If `projectId` is present, verify the workspace belongs to the user.
- Sort by `updated_at desc` or `created_at desc`; implementation should choose one and keep it
  stable for pagination.

### 4.4 `POST /api/v1/chats`

Request:

```json
{
  "projectId": "workspace_uuid",
  "title": "Newsletter draft",
  "modelId": "model_uuid",
  "loraId": "lora_uuid"
}
```

Behavior:

- Verify workspace belongs to current user.
- Verify `models.id` exists and `model_status='active'`.
- Verify `loras.id` belongs to one of the user's `voice_lora_sets`.
- Verify `loras.lora_status='succeeded'` before allowing chat generation use.
- Verify `loras.base_model_id == modelId`.
- Create `chats` row.

Response:

```json
{
  "data": {
    "id": "chat_uuid",
    "projectId": "workspace_uuid",
    "title": "Newsletter draft",
    "modelId": "model_uuid",
    "loraId": "lora_uuid",
    "createdAt": "2026-07-01T16:00:00Z",
    "updatedAt": "2026-07-01T16:00:00Z"
  }
}
```

### 4.5 `GET /api/v1/chats/{chatId}/messages`

This is the corrected form of the requested `/getMessage` API.

Query params:

```text
afterSequence optional
limit optional, default 100
order optional, asc|desc, default asc
```

Response:

```json
{
  "data": [
    {
      "id": "1",
      "chatId": "chat_uuid",
      "sequenceNumber": 1,
      "role": "user",
      "content": "帮我写一版产品介绍",
      "tokenCount": 18,
      "createdAt": "2026-07-01T16:00:00Z"
    },
    {
      "id": "2",
      "chatId": "chat_uuid",
      "sequenceNumber": 2,
      "role": "assistant",
      "content": "# Draft\n\n这是第一版。",
      "tokenCount": 120,
      "createdAt": "2026-07-01T16:00:05Z"
    }
  ],
  "pageInfo": {
    "nextAfterSequence": 2
  }
}
```

Behavior:

- Verify chat belongs to current user.
- Read from `messages`.
- Return messages sorted by `sequence_number`.
- Use `afterSequence` for incremental sync in an agent UI.

Why this is better than `/getMessage`:

- It is scoped to the chat resource.
- It supports cursor/incremental loading.
- It works for initial page load, reconnect, and polling after generation.
- It can coexist with future streaming without changing history retrieval.

### 4.6 `POST /api/v1/chats/{chatId}/generate`

Request:

```json
{
  "prompt": "Write the launch email in my voice."
}
```

Behavior:

1. Verify chat belongs to current user.
2. Load `chats.model_id`, `chats.lora_id`, and `chats.summary_text`.
3. Verify `loras.base_model_id == chats.model_id`.
4. Insert user message into `messages` with next `sequence_number`.
5. Build model context:
   - system/developer prompt;
   - `chats.summary_text` if present;
   - recent N `messages`;
   - current user prompt.
6. Call self-hosted vLLM with selected LoRA adapter.
7. Insert assistant message into `messages` with next `sequence_number`.
8. Return assistant message.

Response:

```json
{
  "data": {
    "message": {
      "id": "2",
      "chatId": "chat_uuid",
      "sequenceNumber": 2,
      "role": "assistant",
      "content": "# Draft\n\n...",
      "tokenCount": 120,
      "createdAt": "2026-07-01T16:00:05Z"
    }
  }
}
```

Compatibility endpoint:

```text
POST /api/v1/generate
```

Compatibility request:

```json
{
  "prompt": "Write the launch email in my voice.",
  "chatId": "chat_uuid"
}
```

The compatibility route should delegate to the same service method as
`POST /api/v1/chats/{chatId}/generate`.

## 5. Agent Page Flow

Recommended frontend flow:

1. App loads projects:
   `GET /api/v1/projects`
2. User opens a project:
   `GET /api/v1/chats?projectId=...`
3. User opens a chat:
   `GET /api/v1/chats/{chatId}/messages`
4. User sends prompt:
   `POST /api/v1/chats/{chatId}/generate`
5. UI appends the returned assistant message.
6. On reconnect or refresh:
   `GET /api/v1/chats/{chatId}/messages?afterSequence=lastSeenSequence`

Streaming can be added later as:

```text
POST /api/v1/chats/{chatId}/stream
```

Even with streaming, persisted history should still be read through
`GET /api/v1/chats/{chatId}/messages`.

## 6. Implementation Plan

Expected files:

```text
app/api/v1/endpoints/projects.py
app/api/v1/endpoints/chats.py
app/schemas/workspace.py
app/repositories/workspaces.py
app/repositories/chats.py
app/repositories/messages.py
app/services/workspace_service.py
app/services/generation_service.py
```

Router responsibilities:

- validate request;
- load current user;
- call service;
- return response model.

Service responsibilities:

- ownership checks;
- model/LoRA compatibility checks;
- sequence number allocation;
- message persistence;
- generation orchestration;
- transaction boundary.

Repository responsibilities:

- CRUD for `workspaces`, `chats`, and `messages`;
- no business rules;
- no FastAPI imports.

## 7. Sequence Number Rule

`messages.sequence_number` is unique per chat.

Implementation rule:

- allocate the next sequence number inside the same DB transaction that inserts the message;
- for PostgreSQL, lock the current chat row or use a transaction-safe query strategy to avoid two
  concurrent sends getting the same sequence number;
- if a uniqueness conflict happens, retry once at the service layer.

## 8. Error Codes

Recommended stable errors:

```text
WORKSPACE_NOT_FOUND
CHAT_NOT_FOUND
MODEL_NOT_AVAILABLE
LORA_NOT_FOUND
LORA_NOT_READY
MODEL_LORA_MISMATCH
MESSAGE_SEQUENCE_CONFLICT
GENERATION_FAILED
```

## 9. Tests

Minimum tests for this PR:

- create workspace/project;
- reject duplicate workspace name for same user;
- create chat with ready LoRA and matching model;
- reject chat create when LoRA belongs to another user;
- reject chat create when LoRA base model does not match model;
- list chats by project;
- get empty chat messages;
- generate writes user and assistant messages;
- message history returns ordered `sequenceNumber`;
- compatibility `POST /generate` delegates to the same generation flow.

## 10. Acceptance Criteria

- `/api/v1/projects` and `/api/v1/chats` work against SQL final schema names.
- Message history endpoint is `GET /api/v1/chats/{chatId}/messages`, not `/getMessage`.
- Generation always persists both user and assistant turns into `messages`.
- No `outputs` table is introduced.
- No `chat_summaries` table is introduced; use `chats.summary_text` when summary memory is needed.
- Response fields are camelCase.
- Routers contain no business logic.
