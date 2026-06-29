# Backend 开发文档（FastAPI）

Date: 2026-06-18

## 1. 文档目标

这份文档基于当前 `project` 前端实现，给 backend 团队提供一份可以直接开工的 FastAPI 开发说明。

目标分两层：

1. 让 backend 能先和当前前端跑通；
2. 给出一个适合长期维护的 FastAPI v1 实现方案。

相关前端类型来源：

- [types/auth.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/auth.ts:7)
- [types/workspace.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/workspace.ts:21)
- [types/style.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/style.ts:19)
- [types/account.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/account.ts:8)

相关 API 分析见：

- [API_DESIGN_PR.md](/Users/eric/Documents/starUp/personal_lora/webPage/project/API_DESIGN_PR.md)
- [DATABASE_SCHEMA.md](/Users/eric/Documents/starUp/personal_lora/small_backend/routeMap/DATABASE_SCHEMA.md)

---

## 2. 当前前端实际依赖

### 2.1 已经真实调用的接口

当前前端真实会调用这些接口：

- `POST /login`
- `POST /register`
- `GET /projects`
- `POST /projects`
- `GET /chats`
- `POST /chats`
- `POST /generate`
- `POST /outputs`
- `GET /account/settings`
- `PATCH /account/profile`
- `POST /auth/logout`

这些调用分别来自：

- auth: [lib/api/auth.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/auth.ts:78)
- workspace: [lib/api/workspace.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/workspace.ts:55)
- account: [lib/api/account.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/account.ts:28)

### 2.2 已预留但当前 UI 未完整接通的接口

- `GET /styles`
- `POST /styles`
- `DELETE /styles/{style_id}`
- `GET /styles/{style_id}/versions`
- `POST /styles/{style_id}/versions`
- `POST /styles/{style_id}/versions/{version_id}/activate`
- `DELETE /styles/{style_id}/versions/{version_id}`
- `POST /training-jobs/{job_id}/cancel`
- `GET /base-models`
- `GET /auth/wechat` 或 OAuth 跳转入口

这些在 style / social auth 代码里已经有边界，但还没完全以“首屏真实 API 数据”驱动：

- [lib/api/style.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/api/style.ts:83)
- [lib/style/client.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/lib/style/client.ts:50)
- [components/auth/SocialAuth.tsx](/Users/eric/Documents/starUp/personal_lora/webPage/project/components/auth/SocialAuth.tsx:18)

---

## 3. Backend 技术选型建议

推荐技术栈：

- Python 3.12+
- FastAPI
- Pydantic v2
- SQLAlchemy 2.0 Async
- PostgreSQL
- Alembic
- Redis
- `httpx` 用于调用模型服务/第三方服务
- `python-multipart` 用于训练源文件上传
- `boto3` 或 MinIO SDK 用于训练源文件对象存储
- `pytest` + `pytest-asyncio`

推荐原因：

- 当前前端是明显的 CRUD + session + async job 结构，FastAPI 很适合；
- `/style` 页需要异步训练任务，Redis + worker 比同步阻塞接口更合理；
- 前端大量使用 `credentials: "include"`，cookie session 模式比纯 bearer token 更贴近现状。
- 当前 output 只有 markdown 文本，直接存 PostgreSQL 即可，不需要为 output 单独引入文件存储。

---

## 4. 推荐目录结构

如果 backend 独立成单独 repo，建议结构如下：

```text
backend/
  app/
    main.py
    api/
      deps.py
      v1/
        router.py
        endpoints/
          auth.py
          account.py
          projects.py
          chats.py
          generations.py
          outputs.py
          models.py
          styles.py
          style_versions.py
          training_jobs.py
          source_files.py
    core/
      config.py
      security.py
      exceptions.py
      logging.py
    db/
      base.py
      session.py
      models/
        user.py
        session.py
        project.py
        chat.py
        message.py
        chat_summary.py
        output.py
        base_model.py
        style_profile.py
        style_version.py
        training_job.py
        source_file.py
    schemas/
      common.py
      auth.py
      account.py
      project.py
      chat.py
      message.py
      generation.py
      output.py
      model_catalog.py
      style.py
      source_file.py
    repositories/
      users.py
      projects.py
      chats.py
      messages.py
      outputs.py
      styles.py
    services/
      auth_service.py
      account_service.py
      workspace_service.py
      style_service.py
      memory_service.py
      generation_service.py
      storage_service.py
      training_service.py
    workers/
      training_worker.py
  alembic/
  tests/
  pyproject.toml
  .env
```

原则：

- `endpoints/` 只做 HTTP 层；
- 业务逻辑放 `services/`；
- DB 访问尽量收敛到 `repositories/`；
- schema 和 ORM model 分离。

---

## 5. 环境变量

建议至少包含：

```env
APP_NAME=yourvoice-backend
APP_ENV=dev
APP_HOST=0.0.0.0
APP_PORT=8000

DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/yourvoice
REDIS_URL=redis://localhost:6379/0

SECRET_KEY=replace_me
SESSION_COOKIE_NAME=yourvoice_session
SESSION_EXPIRE_DAYS=7
REMEMBER_ME_EXPIRE_DAYS=30

FRONTEND_ORIGIN=http://localhost:3000

STORAGE_BUCKET=yourvoice-dev
STORAGE_REGION=us-east-1
STORAGE_ACCESS_KEY=...
STORAGE_SECRET_KEY=...
STORAGE_ENDPOINT=...

LLM_PROVIDER=openai
LLM_API_KEY=...
LLM_BASE_URL=...

CHAT_MEMORY_RECENT_MESSAGES=12
CHAT_MEMORY_SUMMARY_TRIGGER_COUNT=20
CHAT_MEMORY_SUMMARY_MAX_CHARS=4000
```

---

## 6. 认证与会话设计

### 6.1 为什么建议 cookie session

前端所有 `fetch` 都带 `credentials: "include"`，说明当前交互更适合：

- 登录后由 backend 写入 `HttpOnly` cookie；
- 后续请求自动带 session；
- frontend 不需要自己存 token。

这和当前前端实现最贴近。

### 6.2 session 设计

建议表：

```text
user_sessions
- id
- user_id
- session_token_hash
- expires_at
- created_at
- last_seen_at
- user_agent
- ip_address
- is_revoked
```

### 6.3 remember me

前端登录入参有：

```ts
type LoginPayload = {
  email: string;
  password: string;
  remember: boolean;
}
```

见 [types/auth.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/auth.ts:7)。

backend 行为建议：

- `remember=false`: session cookie 或较短 TTL
- `remember=true`: 按 `REMEMBER_ME_EXPIRE_DAYS` 写长期 cookie

### 6.4 cookie 配置

开发环境建议：

- `HttpOnly=true`
- `Secure=false` 本地 http 时
- `SameSite=Lax`

生产环境建议：

- `HttpOnly=true`
- `Secure=true`
- `SameSite=Lax` 或跨域时 `None`

---

## 7. 数据模型建议

> 2026-06-18 update: 根据当前 frontend `/Users/eric/Documents/starUp/personal_lora/webPage/project`
> 的 `types/` 和 `lib/api/` 重新对齐后，数据库 schema 已落到 SQLAlchemy model 和
> Alembic migration。以 `routeMap/DATABASE_SCHEMA.md` 和 `app/db/models/core.py`
> 为准；本节保留为解释性说明。
>
> 重要修订：backend 不只是保存训练 job 状态。backend 还负责把 source/paired dataset
> 渲染成 base-model-specific training prompt/package 并上传到 GPU service；runtime
> generation 也不是裸 completion，而是每个 chat 挂载独特 agent prompt + memory policy，
> 并强制匹配 style version 的训练 base model。

## 7.1 users

```text
users
- id (uuid)
- email (unique)
- password_hash
- display_name
- email_verified_at
- created_at
- updated_at
```

## 7.2 projects

对应前端：

- [Project](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/workspace.ts:27)

建议表：

```text
projects
- id
- user_id
- name
- default_model_id
- default_style_profile_id
- default_style_version_id
- created_at
- updated_at
```

## 7.3 chats

对应前端：

- [Chat](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/workspace.ts:33)

建议表：

```text
chats
- id
- user_id
- project_id nullable
- name
- model_id
- style_profile_id
- style_version_id
- created_at
- updated_at
```

## 7.4 messages

这是 memory 的基础表。

建议表：

```text
messages
- id
- chat_id
- role                 # system / user / assistant
- content_markdown
- sequence_number
- created_at
```

说明：

- 所有对话历史都应该先存 `messages`；
- `assistant` 的普通回复只需要存到这里；
- 不要只存最终草稿，不存 message history，否则无法做连续对话 memory。

## 7.5 chat_summaries

这是 summary memory 的核心表。

建议表：

```text
chat_summaries
- id
- chat_id
- summary_markdown
- covered_until_sequence
- created_at
- updated_at
```

说明：

- `summary_markdown` 用于压缩较早历史；
- `covered_until_sequence` 表示摘要已经覆盖到哪一条消息；
- 下次生成时，backend 只需要：
  - 取这条 summary；
  - 再取最近 N 条尚未压缩或需要保留的 messages；
  - 拼成最终发给模型的上下文。

## 7.6 outputs

对应前端：

- [WorkspaceOutput](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/workspace.ts:40)

建议表：

```text
outputs
- id
- user_id
- chat_id nullable
- source_message_id nullable
- title nullable
- prompt_text
- content_markdown
- status
- is_saved
- content_size_bytes
- created_at
- updated_at
```

`status` 建议：

- `pending`
- `completed`
- `failed`

说明：

- 当前你只有 markdown 输出，所以 `content_markdown` 直接存 PostgreSQL 即可；
- `outputs` 不是 memory 的基础表，`messages` 才是；
- `outputs` 的角色是“可单独打开、可保存的草稿文档”；
- 如果一条 assistant 回复只是普通聊天，不一定要单独插入 `outputs`；
- 推荐做法：
  - 所有 user / assistant 内容都写入 `messages`
  - 只有需要单独展示为文档草稿时，才额外写一条 `outputs`

## 7.7 model_catalog

当前前端有两套模型语义：

- workspace mock: `Standard / Creative / Precise`
- style mock: `Qwen7B V1 / Qwen7B V2 / Qwen8B V1`

backend 应统一成一张 catalog 表：

```text
base_models
- id
- name
- display_name
- model_family
- version
- capabilities (jsonb)
- max_tokens
- is_available
- created_at
- updated_at
```

## 7.8 style_profiles

对应前端：

- [StyleProfile](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/style.ts:61)

建议表：

```text
style_profiles
- id
- user_id
- name
- active_version_id nullable
- created_at
- updated_at
- deleted_at nullable
```

## 7.9 style_versions

对应前端：

- [PromptLayerVersion](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/style.ts:44)

建议表：

```text
style_versions
- id
- style_profile_id
- generated_version
- short_description nullable
- base_model_id
- based_on_version_id nullable
- status
- remarks nullable
- constraints nullable
- training_job_id nullable
- created_at
- updated_at
```

`status` 建议直接对齐前端：

- `ready`
- `active`
- `training`
- `pending`
- `failed`
- `draft`
- `canceled`

## 7.10 source_files

```text
source_files
- id
- user_id
- filename
- storage_key
- content_type
- size_bytes
- word_count nullable
- token_count nullable
- fingerprint nullable
- is_duplicate
- uploaded_at
```

## 7.11 style_version_sources

多对多表：

```text
style_version_sources
- style_version_id
- source_file_id
```

## 7.12 training_jobs

```text
training_jobs
- id
- user_id
- style_profile_id
- style_version_id
- status
- error_message nullable
- provider_job_id nullable
- created_at
- started_at nullable
- finished_at nullable
- canceled_at nullable
```

---

## 8. API 路由策略

## 8.1 兼容当前前端的最小方案

如果 backend 要先不改 frontend，建议先暴露兼容路由：

```text
POST /login
POST /register
GET  /projects
POST /projects
GET  /chats
POST /chats
POST /generate
POST /outputs
GET  /account/settings
PATCH /account/profile
POST /auth/logout
```

### 兼容层实现建议

FastAPI 中保留“兼容入口”，内部再转发到统一 service：

```python
@router.post("/login")
async def login_legacy(...):
    return await auth_service.login(...)
```

长期建议仍然收敛到：

```text
/api/v1/auth/*
/api/v1/me
/api/v1/projects
/api/v1/chats
/api/v1/chats/{chat_id}/messages
/api/v1/chats/{chat_id}/generate
/api/v1/outputs
/api/v1/models
/api/v1/styles
```

## 8.2 推荐正式路由

### Auth

- `POST /api/v1/auth/login`
- `POST /api/v1/auth/register`
- `POST /api/v1/auth/logout`
- `POST /api/v1/auth/password/forgot`
- `GET /api/v1/auth/oauth/wechat/start`

### Account

- `GET /api/v1/me`
- `PATCH /api/v1/me`

### Workspace

- `GET /api/v1/projects`
- `POST /api/v1/projects`
- `GET /api/v1/chats`
- `POST /api/v1/chats`
- `GET /api/v1/chats/{chat_id}/messages`
- `POST /api/v1/chats/{chat_id}/generate`
- `PATCH /api/v1/outputs/{output_id}`
- `GET /api/v1/chats/{chat_id}/outputs`

### Model Catalog

- `GET /api/v1/models`

### Style

- `GET /api/v1/styles`
- `POST /api/v1/styles`
- `GET /api/v1/styles/{style_id}`
- `DELETE /api/v1/styles/{style_id}`
- `GET /api/v1/styles/{style_id}/versions`
- `POST /api/v1/styles/{style_id}/versions`
- `POST /api/v1/styles/{style_id}/versions/{version_id}/activate`
- `DELETE /api/v1/styles/{style_id}/versions/{version_id}`
- `POST /api/v1/training-jobs/{job_id}/cancel`

### Source Upload

- `POST /api/v1/source-files/presign`
- `POST /api/v1/source-files/complete`

---

## 9. Pydantic Schema 建议

## 9.1 公共响应

```python
from pydantic import BaseModel
from typing import Generic, TypeVar

T = TypeVar("T")

class ApiError(BaseModel):
    code: str
    message: str
    details: dict | None = None

class ApiResponse(BaseModel, Generic[T]):
    data: T
    request_id: str
```

错误响应建议：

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

## 9.2 Auth Schema

```python
class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    remember: bool = False

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str

class AuthUser(BaseModel):
    id: str
    email: EmailStr
    name: str | None = None

class AuthResult(BaseModel):
    user: AuthUser | None
    requires_email_verification: bool = False
```

注意：

- `requires_email_verification` 若要兼容前端当前字段名，可以先返回 camelCase；
- 若 backend 全面采用 snake_case，需要前端同步调整。

## 9.3 Workspace Schema

```python
class CreateProjectRequest(BaseModel):
    name: str
    base_model_id: str
    style_profile_id: str
    style_version_id: str | None = None

class CreateChatRequest(BaseModel):
    name: str
    project_id: str | None = None
    base_model_id: str
    style_profile_id: str
    style_version_id: str | None = None

class GenerateRequest(BaseModel):
    prompt: str
    chat_id: str | None = None
    project_id: str | None = None
    model_id: str | None = None
    style_profile_id: str | None = None
    style_version_id: str | None = None

class MessageRead(BaseModel):
    id: str
    chat_id: str
    role: str
    content_markdown: str
    sequence_number: int
    created_at: datetime

class ChatSummaryRead(BaseModel):
    chat_id: str
    summary_markdown: str
    covered_until_sequence: int
    updated_at: datetime
```

说明：

- 当前前端只传 `prompt/chatId`；
- 但 backend schema 建议从第一版开始就预留完整上下文；
- 兼容当前前端时，可以把缺失字段从 chat/project 默认配置中推导。
- `MessageRead` 用于前端切换 chat 时读取历史消息；
- `ChatSummaryRead` 不一定直接给前端，但 backend 内部会依赖它做 summary memory。

## 9.4 Style Schema

```python
class CreateStyleRequest(BaseModel):
    name: str
    initial_version: "CreateStyleInitialVersion"

class CreateStyleInitialVersion(BaseModel):
    base_model_id: str
    short_description: str | None = None
    source_ids: list[str]
    constraints: str | None = None
    remarks: str | None = None

class CreateStyleVersionRequest(BaseModel):
    base_model_id: str
    based_on_version_id: str | None = None
    short_description: str | None = None
    source_ids: list[str]
    constraints: str | None = None
    remarks: str | None = None
```

关键点：

- `generatedVersion` 不要让 frontend 作为可信输入；
- 由 backend 生成 `V1 / V2 / V2-1 / V2-2`。

---

## 10. 各接口开发说明

## 10.1 登录

### 请求

```json
{
  "email": "name@example.com",
  "password": "secret",
  "remember": true
}
```

### 响应

```json
{
  "user": {
    "id": "usr_123",
    "email": "name@example.com"
  }
}
```

### 实现要求

- 校验邮箱格式；
- 校验密码；
- 成功后写 cookie；
- 错误时返回统一错误文案或错误码；
- 与当前前端兼容时，body 不需要额外 token 字段。

## 10.2 注册

### 请求

```json
{
  "email": "name@example.com",
  "password": "secret"
}
```

### 响应

```json
{
  "user": {
    "id": "usr_123",
    "email": "name@example.com"
  },
  "requiresEmailVerification": true
}
```

### 实现要求

- 邮箱唯一；
- 密码长度至少 8；
- 若启用邮箱验证，返回 `requiresEmailVerification=true`；
- 错误码建议：
  - `EMAIL_ALREADY_EXISTS`
  - `WEAK_PASSWORD`

## 10.3 获取项目列表

返回当前用户项目数组。

当前前端期望直接拿 `Project[]`，最小兼容响应可以先不包 `data`：

```json
[
  {
    "id": "prj_1",
    "name": "Launch writing",
    "baseModelId": "qwen7b-v2",
    "styleProfileId": "style_1"
  }
]
```

如果采用正式 v1 设计，则建议：

```json
{
  "data": [...]
}
```

## 10.4 创建项目

### 请求

```json
{
  "name": "Launch writing",
  "baseModelId": "qwen7b-v2",
  "styleProfileId": "style_1"
}
```

### backend 行为

- 校验 style profile 是否属于当前用户；
- 校验 model 是否可用；
- 创建项目；
- 返回创建后的项目对象。

## 10.5 获取聊天列表

最小兼容：

- 直接返回 `Chat[]`

推荐增强：

- 支持 `projectId`
- 支持分页

## 10.6 获取聊天消息历史

推荐接口：

- `GET /api/v1/chats/{chat_id}/messages`

用途：

- 前端切换到某个 chat 时，拉取这个 chat 的完整历史用于显示；
- backend 后续 generate 时，也会基于同一个 chat 的 `messages` 做 memory 组装。

推荐响应：

```json
[
  {
    "id": "msg_1",
    "chatId": "chat_1",
    "role": "user",
    "content": "帮我写一版产品介绍",
    "createdAt": "2026-06-18T10:00:00Z"
  },
  {
    "id": "msg_2",
    "chatId": "chat_1",
    "role": "assistant",
    "content": "# Draft\n\n这是第一版。",
    "createdAt": "2026-06-18T10:00:05Z"
  }
]
```

## 10.7 创建聊天

### 请求

```json
{
  "name": "Newsletter draft",
  "baseModelId": "qwen7b-v2",
  "styleProfileId": "style_1",
  "projectId": "prj_1"
}
```

### backend 行为

- 如果传 `projectId`，可校验并继承项目默认配置；
- 也可要求前端总是显式传 `baseModelId/styleProfileId`，逻辑更清晰。

## 10.8 生成内容

当前前端请求：

```json
{
  "prompt": "user input",
  "chatId": "chat_1"
}
```

当前这套只够兼容现状。

推荐正式接口：

- `POST /api/v1/chats/{chat_id}/generate`

推荐 backend 内部逻辑：

1. 若有 `chatId`，查 chat；
2. 先写入一条 `user` message；
3. 从 chat 解析 `model/style_profile/style_version`；
4. 读取 `chat_summaries`；
5. 再读取最近 N 条 messages；
6. 组装成：
   - system prompt
   - style constraints
   - summary memory
   - recent messages
   - current user input
7. 调用 LLM 服务；
8. 写入一条 `assistant` message；
9. 如果这次结果需要作为可单独打开的文档，再写入 `outputs`；
10. 返回：

```json
{
  "message": {
    "id": "msg_2",
    "chatId": "chat_1",
    "role": "assistant",
    "content": "# Draft\n\n...",
    "createdAt": "2026-06-18T10:00:00Z"
  }
}
```

### 重要约束

backend 必须自己持久化 message history。

否则后续 chat 切换和 summary memory 都无法工作。

## 10.9 Summary Memory 方案

你当前最适合的 memory 方案，不是“每次把全部历史都塞回模型”，而是：

```text
summary + recent messages + current input
```

建议规则：

1. 每个 chat 维护一条 `chat_summaries`
2. 每累计到一定数量的新消息，比如 20 条，就触发一次摘要更新
3. 摘要更新后，记录 `covered_until_sequence`
4. 下一次生成时：
   - 先取摘要
   - 再取摘要之后的最近 8~12 条消息
   - 再拼当前输入

推荐发给模型的上下文结构：

```python
[
    {"role": "system", "content": "你是 YourVoice 写作助手。"},
    {"role": "system", "content": f"Style constraints: {style_constraints}"},
    {"role": "system", "content": f"Conversation summary: {summary_markdown}"},
    *recent_messages,
    {"role": "user", "content": current_prompt},
]
```

为什么这么做：

- token 成本稳定；
- 上下文不会无限增长；
- 很适合你这种 markdown 写作产品；
- 对“切换 chat 后继续聊”也足够稳定。

## 10.10 保存输出

当前前端是：

```json
{
  "id": "out_1"
}
```

因为你现在的 output 只有 markdown 文本，所以建议：

- 直接把 `content_markdown` 存 PostgreSQL；
- 不需要为 output 走对象存储；
- `outputs` 只存“文档草稿”，不要承担 memory 职责。

建议兼容实现：

- `POST /outputs`
- 根据 `id` 将 `outputs.is_saved = true`

长期建议：

- 改成 `PATCH /outputs/{output_id}`

## 10.11 获取账号设置

当前前端期望：

```json
{
  "email": "eric@example.com",
  "name": "Eric",
  "subscription": {
    "currentPlan": "free",
    "plans": [
      { "id": "free", "name": "Free beta", "status": "current" },
      { "id": "light", "name": "Light", "status": "disabled", "disabledReason": "Coming soon" }
    ]
  }
}
```

见 [types/account.ts](/Users/eric/Documents/starUp/personal_lora/webPage/project/types/account.ts:20)。

实现建议：

- `subscription` 可先用静态配置；
- 不必一开始做真实 billing。

## 10.12 更新账号名称

当前前端调用：

```json
{
  "name": "Eric Li"
}
```

当前前端只要求返回：

```json
{
  "name": "Eric Li"
}
```

但建议 backend 返回完整 account 对象，长期更稳。

## 10.13 Style Profile 列表

当前 style 页还没在首屏真实消费这个接口，但 backend 应该直接按推荐实现。

建议不要在列表接口返回完整 versions。

建议返回：

```json
[
  {
    "id": "style_1",
    "name": "Founder LinkedIn",
    "activeVersionId": "ver_1",
    "sidebarStatus": "training",
    "versionCount": 3,
    "updatedAt": "2026-06-18T10:00:00Z"
  }
]
```

## 10.14 创建 Style Profile

当前 frontend 本地表单会收集：

- name
- baseModelId
- shortDescription
- sources: `File[]`
- constraints
- remarks

但现在发给 API 的只有 metadata，这不够。

推荐实现：

1. 先走 source upload；
2. backend 收到 `source_ids`；
3. 创建 style profile；
4. 同时创建第一版 `V1`；
5. 生成 training job。

## 10.15 获取版本列表

返回某个 style 下所有 version：

```json
[
  {
    "id": "ver_1",
    "styleProfileId": "style_1",
    "generatedVersion": "V1",
    "shortDescription": "Original voice",
    "baseModelId": "qwen7b-v1",
    "status": "active",
    "sources": [],
    "remarks": "Initial training",
    "constraints": "Keep direct founder voice.",
    "createdAt": "...",
    "updatedAt": "...",
    "trainingJobId": "job_1"
  }
]
```

## 10.16 创建新版本

当前 frontend 会算一次 `generatedVersion`，但 backend 不应信任它。

backend 规则：

- `basedOnVersionId = null` 且无版本时 -> `V1`
- 基于 `V1` 创建下一版 -> `V2`
- 若 `V2` + 相同描述已存在 -> `V2-1`
- 再冲突 -> `V2-2`

也就是说：

- frontend 可以显示预估版本号；
- backend 才是最终版本号生成者。

## 10.17 激活版本

只有 `ready` 版本可激活。

backend 行为：

1. 校验版本属于当前用户；
2. 校验状态为 `ready`；
3. 更新 `style_profiles.active_version_id`
4. 可选同步把该 version 状态设为 `active`

## 10.18 取消训练任务

只有 `pending/training` 可取消。

backend 行为：

1. 标记 `training_jobs.status = canceled`
2. 同步 `style_versions.status = canceled`
3. 若外部训练平台已发起，调用 provider cancel

---

## 11. 文件上传、训练任务与 Output 存储边界

## 11.1 为什么不能直接只传 metadata

当前前端实际选择的是 `File[]`，见：

- [TrainingSourcesInput.tsx](/Users/eric/Documents/starUp/personal_lora/webPage/project/components/StylePage/TrainingSourcesInput.tsx:11)

如果 backend 只收到：

- filename
- sizeBytes
- fingerprint?

那 backend 无法：

- 保存原始文件；
- 计算真实 fingerprint；
- 提取字数/token；
- 做训练。

注意：

- 这里讨论的是 `/style` 训练源文件；
- 不是聊天 output；
- 你的聊天 output 只有 markdown，直接存数据库即可。

## 11.2 推荐上传流程

### 第一步：申请上传

`POST /api/v1/source-files/presign`

请求：

```json
{
  "files": [
    {
      "filename": "founder-posts.md",
      "sizeBytes": 12345,
      "contentType": "text/markdown"
    }
  ]
}
```

响应：

```json
{
  "data": [
    {
      "sourceId": "src_1",
      "uploadUrl": "https://...",
      "headers": {}
    }
  ]
}
```

### 第二步：前端直传对象存储

- S3 / MinIO / Supabase Storage 均可

### 第三步：确认上传完成

`POST /api/v1/source-files/complete`

请求：

```json
{
  "sourceIds": ["src_1", "src_2"]
}
```

响应：

```json
{
  "data": [
    {
      "id": "src_1",
      "filename": "founder-posts.md",
      "uploadedAt": "2026-06-18T10:00:00Z",
      "sizeBytes": 12345,
      "wordCount": 3200,
      "fingerprint": "sha256:abc",
      "isDuplicate": false
    }
  ]
}
```

## 11.3 训练任务执行建议

不要在 API 请求里同步训练。

建议流程：

1. API 创建 style version；
2. 创建 `training_jobs` 记录，状态 `pending`；
3. 推送到 Redis queue；
4. worker 异步执行训练；
5. 训练完成后更新：
   - `training_jobs.status`
   - `style_versions.status`

可选队列方案：

- `arq`
- `rq`
- `celery`

如果项目倾向简单，优先推荐 `arq`。

## 11.4 Output 存储策略

对你当前项目，建议明确区分：

### A. memory 存储

- 用 `messages`
- 用 `chat_summaries`

### B. 文档草稿存储

- 用 `outputs.content_markdown`

当前你只有 markdown 输出，所以这里不建议为 `outputs` 引入对象存储分流。

只有当以后出现下面情况时，才考虑把 output 从数据库迁到对象存储：

- 单篇 output 极长
- output 里开始混入附件或富媒体
- 需要保存大量导出文件而不只是 markdown 正文

---

## 12. FastAPI 中间件与基础设施

## 12.1 CORS

开发环境至少允许：

```python
allow_origins=["http://localhost:3000"]
allow_credentials=True
allow_methods=["*"]
allow_headers=["*"]
```

### 重点

如果要让 cookie session 正常工作，必须：

- `allow_credentials=True`
- 前端 origin 精确配置，不能偷懒写 `*`

## 12.2 异常处理

建议统一拦截：

- 参数校验错误
- 未认证
- 无权限
- 业务错误
- DB 错误
- 第三方服务错误

错误码建议：

- `UNAUTHORIZED`
- `FORBIDDEN`
- `NOT_FOUND`
- `VALIDATION_ERROR`
- `EMAIL_ALREADY_EXISTS`
- `WEAK_PASSWORD`
- `STYLE_VERSION_NOT_READY`
- `TRAINING_JOB_ALREADY_FINISHED`
- `MODEL_NOT_AVAILABLE`

## 12.3 日志

建议日志字段：

- request_id
- user_id
- route
- status_code
- latency_ms
- error_code

---

## 13. 开发顺序建议

## Phase 1：先跑通当前前端

优先实现：

1. `POST /login`
2. `POST /register`
3. `POST /auth/logout`
4. `GET /account/settings`
5. `PATCH /account/profile`
6. `GET /projects`
7. `POST /projects`
8. `GET /chats`
9. `POST /chats`
10. `GET /chats/{chat_id}/messages`
11. `POST /generate` 或 `POST /chats/{chat_id}/generate`
12. `POST /outputs`
13. `chat_summaries` 的自动更新逻辑

这一阶段可以先不做：

- 真正 style 训练
- 真正 source upload
- billing

## Phase 2：做正式 v1

1. `/api/v1/*` 正式路由
2. 统一模型目录 `/models`
3. summary memory 的稳定触发策略
4. style 列表/版本列表
5. source upload
6. training jobs
7. style activate/cancel/delete

## Phase 3：补体验与稳定性

1. forgot password
2. WeChat OAuth
3. 分页
4. 审计日志
5. 限流
6. 监控和告警

---

## 14. 测试建议

至少覆盖：

### 单元测试

- password hash / verify
- version naming
- sidebar status derivation backend logic
- project/chat ownership check
- summary rebuild logic
- recent message window selection logic

### 集成测试

- register -> login -> get account
- create project
- create chat
- get chat messages
- generate output
- save output
- create style
- create style version
- activate style version
- cancel training job

### API 合约测试

建议用 fixture 固定响应结构，确保不破坏前端当前字段名：

- `baseModelId`
- `styleProfileId`
- `generatedVersion`
- `requiresEmailVerification`

---

## 15. 当前前后端对接风险

1. frontend 当前 `/style` 首页仍然用 mock 数据初始化，不会自动读取 backend list 接口。
2. `generate` 当前只传 `prompt/chatId`，若 backend 未来要求完整上下文，需要同步改 frontend。
3. `POST /outputs` 只传 `{id}`，必须保证 generation 已落库。
4. `/register` 成功后 frontend 现在跳 `/`，但 `/` 还是占位页。
5. `/forgot-password` 在 UI 中有入口，但还没有页面和完整 API 流程。
6. 如果 summary 更新时机不稳定，聊天“记忆感”会忽强忽弱。

---

## 16. 最终建议

对 backend 团队，最实用的策略是：

1. 先做一层兼容当前前端的 legacy 路由；
2. 内部 service 直接按 `/api/v1` 结构组织；
3. session 用 cookie；
4. generation 一定先落 `messages`，必要时再落 `outputs`；
5. memory 采用 `chat_summaries + recent messages`；
6. style 训练一定走异步 job；
7. source 文件一定独立上传，不要继续只传 metadata。

这样做的好处是：

- 前端现在可以尽快联调；
- backend 不会因为兼容当前不完整接口而把内部结构做坏；
- 后续前端切到正式 `/api/v1` 时，迁移成本很低。
