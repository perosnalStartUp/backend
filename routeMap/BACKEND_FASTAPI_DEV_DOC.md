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
- `POST /outputs` legacy compatibility only; MVP download is frontend-only from the md view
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
- 当前生成结果作为 assistant message 存在 `messages` 中；markdown 文件下载由前端 md view 完成，MVP 不需要单独的 `outputs` 表。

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
      model_catalog.py
      style.py
      source_file.py
    repositories/
      users.py
      projects.py
      chats.py
      messages.py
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

> 2026-06-30 update: MVP schema 已收敛为最终 10-table 设计，参考
> [DATABASE_SCHEMA.md](/Users/eric/Documents/starUp/personal_lora/small_backend/routeMap/DATABASE_SCHEMA.md)
> 和 [DB_design/mvp_database_design.png](/Users/eric/Documents/starUp/personal_lora/small_backend/routeMap/DB_design/mvp_database_design.png)。
>
> 当前产品取舍：上传文件是临时训练输入，训练流程结束后可以删除文件内容；数据库只保留 LoRA info 页面需要的轻量文件列表。MVP 不保存 `paired_dataset_items`，也不建 `outputs` 表。
> 如果当前 ORM/Alembic 与这 10 张表不一致，后续 PR0 应以本文档和 PNG 为准修正 ORM/Alembic。

## 7.1 `user_profile`

```text
user_profile
- uuid
- name
- email
- password_hash nullable
- plan
- create_time
- update_time
```

说明：

- 如果使用 Supabase Auth，不要存密码。
- 如果 backend 自建 auth，只保存 `password_hash`。
- `user_profile 1:n work_space_sets`。
- `user_profile 1:n voice_lora_sets`。

## 7.2 `work_space_sets`

```text
work_space_sets
- uid_workspace
- uuid FK
- workspace_name
- desc
- create_time
```

对应前端 projects/workspaces。

## 7.3 `voice_lora_sets`

```text
voice_lora_sets
- uid_set
- uuid FK
- set_name
- set_status
```

说明：

- 这是用户可见的 voice/style 容器。
- 一个用户可以有多个 set。
- 一个 set 可以有多个 LoRA versions。

## 7.4 `models`

```text
models
- uid_model
- model_name
- max_content
- max_output
```

说明：

- workspace generation 和 LoRA training 共用这张模型目录。
- 业务逻辑使用 `uid_model`，不要依赖 display name 做关联。

## 7.5 `loras`

```text
loras
- uid_lora
- uid_set FK
- uid_file_list FK
- base_model_name
- uid_base_model FK
- version
- lora_name
- lora_status
- desc
- save_path
- create_time
- update_time
```

说明：

- LoRA row 是前端可见的版本记录。
- `lora_status` 至少支持 `training`, `succeed`, `error`。
- 训练中或失败的 row 也可以存在，方便前端展示状态和文件列表。
- `save_path` 只在训练成功后指向 adapter artifact。

## 7.6 `sourceFiles_list`

```text
sourceFiles_list
- uid_file_list
- uid_lora FK
- upload_time
- counts
```

说明：

- 这是某个 LoRA version 对应的上传文件批次。
- 设计上挂在 `loras` 下面，是因为 LoRA info 页面需要展示当时使用的文件。
- 它不是 durable dataset。

## 7.7 `sourceFiles`

```text
sourceFiles
- uid_file
- uid_file_list FK
- file_name
- file_path_local
- file_path_server
- file_size
- upload_time
- files
```

说明：

- 文件内容是临时训练输入，可以在训练流程结束后删除。
- 如果文件已删除，代码不能假设 `file_path_local` / `file_path_server` 仍可下载。

## 7.8 `training`

```text
training
- uid_training
- uid_lora FK
- uid_model FK
- gpu_job
- training_log_path
- create_time
- end_time
- training_cost
- status
```

`status` 建议：

- `training`
- `succeed`
- `error`

说明：

- 前端主要读取 training status。
- 失败训练可以保留 `loras.lora_status=error`。
- 如果训练失败且文件仍未删除，可以 retry；如果文件已删除，新的训练/version 需要重新上传。

## 7.9 `chats/session`

```text
chats/session
- uid_chat
- uid_workspace FK
- title
- uid_model FK
- uid_lora FK
- summary_text
- create_time
```

说明：

- generation 从 chat 解析 `uid_model` 和 `uid_lora`。
- backend 必须校验所选 LoRA 的 base model 和 chat model 匹配。

## 7.10 `messages`

```text
messages
- id_message PK auto-growth
- uid_session FK
- seq
- role
- content
- token_count
- create_time
```

说明：

- 所有 user / assistant 内容都写入 `messages`。
- assistant 生成的 markdown 就存在 `messages.content`。
- markdown 下载由前端当前 md view 完成，不需要 backend `outputs` 表。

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
    lora_set_id: str

class CreateChatRequest(BaseModel):
    name: str
    project_id: str | None = None
    base_model_id: str
    lora_id: str

class GenerateRequest(BaseModel):
    prompt: str
    chat_id: str | None = None
    project_id: str | None = None
    model_id: str | None = None
    lora_id: str | None = None

class MessageRead(BaseModel):
    id: str
    chat_id: str
    role: str
    content_markdown: str
    sequence_number: int
    created_at: datetime

```

说明：

- 当前前端只传 `prompt/chatId`；
- 但 backend schema 建议从第一版开始就预留完整上下文；
- 兼容当前前端时，可以把缺失字段从 chat/project 默认配置中推导。
- `MessageRead` 用于前端切换 chat 时读取历史消息；
- MVP 不要求 `ChatSummaryRead` 或 `chat_summaries` 表。

## 9.4 Style Schema

```python
class CreateStyleRequest(BaseModel):
    name: str
    initial_version: "CreateStyleInitialVersion"

class CreateStyleInitialVersion(BaseModel):
    base_model_id: str
    short_description: str | None = None
    source_file_list_id: str
    constraints: str | None = None
    remarks: str | None = None

class CreateStyleVersionRequest(BaseModel):
    base_model_id: str
    based_on_version_id: str | None = None
    short_description: str | None = None
    source_file_list_id: str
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
3. 从 chat 解析 `uid_model/uid_lora`；
4. 校验 LoRA 对应的 base model 和 chat model 一致；
5. 读取最近 N 条 messages；
6. 组装成：
   - system prompt
   - style constraints
   - recent messages
   - current user input
7. 调用 LLM 服务；
8. 写入一条 `assistant` message；
9. 返回：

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

否则后续 chat 切换、上下文续写和未来 summary memory 都无法工作。

## 10.9 Summary Memory 方案

MVP 可以先不建 `chat_summaries` 表，直接使用最近 N 条 messages。等对话明显变长后，再升级为：

```text
summary + recent messages + current input
```

未来建议规则：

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

## 10.10 保存/下载输出

当前前端是：

```json
{
  "id": "out_1"
}
```

当前产品决定：MVP 不做 backend `outputs` 持久化。生成内容已经在 assistant message 里，下载由前端 md view 直接生成文件。

兼容实现：

- `POST /outputs` 可以临时返回成功，或前端改为不调用；
- 不创建 `outputs` 表；
- 不维护 `is_saved` 状态。

以后如果产品要“保存草稿文档库”，再新增 `outputs` 表和 `PATCH /outputs/{output_id}`。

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
2. backend 创建 `sourceFiles_list` 和 `sourceFiles`；
3. 创建 style profile；
4. 同时创建第一版 LoRA `V1`；
5. 生成 training job；
6. training 结束后可以删除上传文件内容，但保留 LoRA info 所需的轻量文件列表。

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

只有 `succeed` / `ready` 的 LoRA 版本可用于 chat generation。

backend 行为：

1. 校验版本属于当前用户；
2. 校验 `lora_status` 可用；
3. 将前端选择的 chat/workspace 指向该 `uid_lora`；
4. backend generation 时再次校验 LoRA base model 和 chat model 匹配。

## 10.18 取消训练任务

只有 `pending/training` 可取消。

backend 行为：

1. 标记 `training.status = error` 或 `canceled`
2. 同步 `loras.lora_status = error`
3. 若外部训练平台已发起，调用 provider cancel

---

## 11. 文件上传、训练任务与 Markdown 下载边界

## 11.1 为什么不能直接只传 metadata

当前前端实际选择的是 `File[]`，见：

- [TrainingSourcesInput.tsx](/Users/eric/Documents/starUp/personal_lora/webPage/project/components/StylePage/TrainingSourcesInput.tsx:11)

如果 backend 只收到：

- filename
- sizeBytes

那 backend 无法：

- 临时接收训练文件；
- 做训练。

注意：

- 这里讨论的是 `/style` 训练源文件；
- 不是聊天 markdown 下载；
- 聊天生成内容存在 `messages.content`，下载由前端 md view 完成。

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

- S3 / MinIO / Supabase Storage 均可；
- 文件内容是临时训练输入，训练流程结束后可以删除。

### 第三步：确认上传完成

`POST /api/v1/source-files/complete`

请求：

```json
{
  "sourceIds": ["src_1", "src_2"],
  "loraId": "lora_1"
}
```

响应：

```json
{
  "data": [
    {
      "id": "src_1",
      "sourceFileListId": "file_list_1",
      "filename": "founder-posts.md",
      "uploadedAt": "2026-06-18T10:00:00Z",
      "sizeBytes": 12345
    }
  ]
}
```

## 11.3 训练任务执行建议

不要在 API 请求里同步训练。

建议流程：

1. API 创建 LoRA version；
2. 创建 `sourceFiles_list` 和 `sourceFiles`；
3. 创建 `training` 记录，状态 `training`；
4. 推送到 Redis queue；
5. worker 异步执行训练；
6. 训练完成后更新：
   - `training.status`
   - `loras.lora_status`
   - `loras.save_path`
7. 训练流程结束后可以删除上传文件内容。

可选队列方案：

- `arq`
- `rq`
- `celery`

如果项目倾向简单，优先推荐 `arq`。

## 11.4 Markdown 下载策略

对你当前项目，建议明确区分：

### A. chat history

- 用 `messages`

### B. markdown download

- 前端从当前 md view 直接下载
- backend 不建 `outputs` 表

当前你只有 markdown 输出，所以这里不建议为 output 引入对象存储或数据库表。

只有当以后出现下面情况时，才考虑新增 `outputs` 或对象存储：

- 需要独立文档库
- 需要保存大量历史导出文件
- output 里开始混入附件或富媒体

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
12. legacy `POST /outputs` no-op 或前端移除调用

这一阶段可以先不做：

- 真正 style 训练
- 真正 source upload
- billing
- `chat_summaries`

## Phase 2：做正式 v1

1. `/api/v1/*` 正式路由
2. 统一模型目录 `/models`
3. style 列表/版本列表
4. source upload
5. training jobs
6. style activate/cancel/delete
7. summary memory 的稳定触发策略，如果真实长对话需要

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
- recent message window selection logic

### 集成测试

- register -> login -> get account
- create project
- create chat
- get chat messages
- generate output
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
3. `POST /outputs` 当前只传 `{id}`，MVP 应改为前端 md view 下载，或由 backend 做 no-op 兼容。
4. `/register` 成功后 frontend 现在跳 `/`，但 `/` 还是占位页。
5. `/forgot-password` 在 UI 中有入口，但还没有页面和完整 API 流程。
6. 如果未来加入 summary memory，更新时机不稳定会让聊天“记忆感”忽强忽弱。

---

## 16. 最终建议

对 backend 团队，最实用的策略是：

1. 先做一层兼容当前前端的 legacy 路由；
2. 内部 service 直接按 `/api/v1` 结构组织；
3. session 用 cookie；
4. generation 一定落 `messages`，不要为 MVP 建 `outputs`；
5. memory 先采用 recent messages，`chat_summaries` 延后；
6. style/LoRA 训练一定走异步 job；
7. source 文件一定独立上传，训练结束后可删除文件内容，仅保留 LoRA info 需要的轻量文件列表。

这样做的好处是：

- 前端现在可以尽快联调；
- backend 不会因为兼容当前不完整接口而把内部结构做坏；
- 后续前端切到正式 `/api/v1` 时，迁移成本很低。
