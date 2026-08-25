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
- `POST /logout`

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

AWS_REGION=us-east-1
TRAINING_QUEUE_URL=https://sqs.us-east-1.amazonaws.com/<account>/yourvoice-training-jobs
TRAINING_CALLBACK_TOKEN=replace_me

VLLM_BASE_URL=http://10.0.x.10:8000
VLLM_API_KEY=...

CHAT_MEMORY_RECENT_MESSAGES=12
CHAT_MEMORY_SUMMARY_TRIGGER_COUNT=20
CHAT_MEMORY_SUMMARY_MAX_CHARS=4000
```

Production AWS training uses SQS + ASG. Do not add a Redis training queue for the AWS path.
`STORAGE_ACCESS_KEY` / `STORAGE_SECRET_KEY` are only for local or non-EC2 storage adapters; EC2
production should use IAM instance roles.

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

> 2026-07-01 update: MVP schema 以 SQL 文件为最终权威来源，参考
> [DATABASE_SCHEMA.md](/Users/eric/Documents/starUp/personal_lora/small_backend/routeMap/DATABASE_SCHEMA.md)
> 和 [DB SQL README](/Users/eric/Documents/starUp/personal_lora/small_backend/app/migrition/DB_design/sql/README.md)。
>
> 如果 ORM、Alembic、API 实现和 SQL 不一致，后续应修正代码匹配 SQL 的 10-table MVP schema。
> SQL 中没有 `paired_dataset_items`、`outputs`、`training_prompt_artifacts`、
> `chat_agent_prompts`、`chat_summaries`、subscription normalization tables。

## 7.1 `user_profiles`

```text
user_profiles
- id
- email
- name
- password_hash nullable
- plan
- created_at
- updated_at
```

说明：

- 如果使用 Supabase Auth，不要存密码。
- 如果 backend 自建 auth，只保存 `password_hash`。
- `plan` 在 MVP 中直接存在 `user_profiles.plan`，不做 subscription 表拆分。
- `user_profiles 1:n workspaces`。
- `user_profiles 1:n voice_lora_sets`。

## 7.2 `workspaces`

```text
workspaces
- id
- user_id FK user_profiles.id
- workspace_name
- description
- created_at
- updated_at
```

对应前端 projects/workspaces。

## 7.3 `voice_lora_sets`

```text
voice_lora_sets
- id
- user_id FK user_profiles.id
- active_lora_id nullable FK loras.id
- set_name
- set_status
- created_at
- updated_at
```

说明：

- 这是用户可见的 voice/style 容器。
- 一个用户可以有多个 set。
- 一个 set 可以有多个 `loras` versions。
- `active_lora_id` 指向当前激活的 LoRA version；API 对外返回为 `activeVersionId`。
- `set_status` 取值为 `active`, `inactive`, `deleted`。

## 7.4 `models`

```text
models
- id
- model_name
- provider_model_id nullable
- max_content
- max_output
- model_status
- created_at
- updated_at
```

说明：

- workspace generation 和 LoRA training 共用这张模型目录。
- 业务逻辑使用 `models.id`，不要依赖 display name 做关联。
- `model_status` 取值为 `active`, `inactive`。

## 7.5 `loras`

```text
loras
- id
- set_id FK voice_lora_sets.id
- base_model_id FK models.id
- base_model_name
- version
- lora_name
- lora_status
- description
- save_path
- created_at
- updated_at
```

说明：

- LoRA row 是前端可见的版本记录。
- `lora_status` 取值为 `created`, `queued`, `running`, `succeeded`, `failed`, `canceled`,
  `deleted`。
- `created` 表示 version 已创建但还没有提交 GPU training job。
- 训练中、失败、取消的 row 也可以存在，方便前端展示状态和文件列表。
- 只有 `succeeded` 的 row 可以被激活、选中用于 chat generation。
- `save_path` 只在训练成功后指向 adapter artifact。
- `(set_id, version)` 唯一。
- 用户可见的 version label 是 text，可由用户编辑；frontend 可以建议 `V1` / `V2`
  作为默认值，但业务不能依赖 label 做排序或唯一逻辑。

## 7.6 `source_file_lists`

```text
source_file_lists
- id
- lora_id FK loras.id unique
- upload_time
- file_count
```

说明：

- 这是某个 LoRA version 对应的上传文件批次。
- SQL 设计上通过 `source_file_lists.lora_id` 挂在 `loras` 下。
- 它不是 durable dataset。

## 7.7 `source_files`

```text
source_files
- id
- file_list_id FK source_file_lists.id
- file_name
- file_path_local
- file_path_server
- file_size
- file_status
- upload_time
- deleted_at nullable
```

说明：

- 文件内容是临时训练输入，可以在训练流程结束后删除。
- 如果文件已删除，代码不能假设 `file_path_local` / `file_path_server` 仍可下载。
- `file_status` 取值为 `uploaded`, `deleted`, `error`。

## 7.8 `training_jobs`

```text
training_jobs
- id
- lora_id FK loras.id unique
- model_id FK models.id
- gpu_job_id
- training_log_path
- training_cost
- status
- error_message
- created_at
- queued_at
- started_at
- last_heartbeat_at
- ended_at
- instance_id
- dataset_s3_uri
- adapter_s3_uri
- checkpoint_prefix
- metrics_path
- cancel_requested_at
```

`status` 取值：

- `queued`
- `running`
- `succeeded`
- `failed`
- `canceled`

说明：

- 前端主要读取 training status。
- 失败训练可以保留 `loras.lora_status=failed`。
- 取消训练应写入 `training_jobs.status=canceled`，并同步
  `loras.lora_status=canceled`。
- 失败原因写入 `training_jobs.error_message`。
- `dataset_s3_uri` 指向 `s3://<bucket>/datasets/{user_id}/{dataset_id}/processed.jsonl`。
- `adapter_s3_uri` 指向 `s3://<bucket>/adapters/{user_id}/{job_id}/`。
- 训练成功、失败或取消后，backend-controlled storage 中的 source file 内容都应删除；
  DB 只保留 source file metadata。新的训练/version 需要重新上传 source 文件。

## 7.9 `chats`

```text
chats
- id
- user_id FK user_profiles.id
- workspace_id FK workspaces.id
- title
- model_id FK models.id
- lora_id FK loras.id
- summary_text
- created_at
- updated_at
```

说明：

- `chats` 是 SQL 中的 chat/session 最终表名。
- generation 从 chat 解析 `model_id` 和 `lora_id`。
- backend 必须校验所选 LoRA 的 base model 和 chat model 匹配。
- `summary_text` 是 MVP summary memory 字段，不单独建 `chat_summaries` 表。

## 7.10 `messages`

```text
messages
- id bigserial PK
- chat_id FK chats.id
- sequence_number
- role
- content
- token_count
- created_at
```

说明：

- 所有 user / assistant 内容都写入 `messages`。
- assistant 生成的 markdown 就存在 `messages.content`。
- markdown 下载由前端当前 md view 完成，不需要 backend `outputs` 表。
- `role` 取值为 `system`, `user`, `assistant`。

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
POST /logout
```

### 兼容层实现建议

FastAPI 中保留“兼容入口”，内部再转发到统一 service：

```python
@router.post("/login")
async def login_legacy(...):
    return await auth_service.login(...)
```

长期建议仍然按业务域收敛到：

```text
/api/v1/user/*
/api/v1/me
/api/v1/projects
/api/v1/chats
/api/v1/chats/{chat_id}/messages
/api/v1/chats/{chat_id}/generate
/api/v1/models
/api/v1/styles
```

## 8.2 推荐正式路由

### User

- `POST /api/v1/user/login`
- `POST /api/v1/user/register`
- `POST /api/v1/user/logout`
- `POST /api/v1/user/password/forgot`
- `GET /api/v1/user/oauth/wechat/start`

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

- `POST /api/v1/source/upload`
- `GET /api/v1/source/metadata?loraId=...`
- legacy completion only: `POST /api/v1/source-files/complete`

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
    content: str
    sequence_number: int
    created_at: datetime

```

说明：

- 当前前端只传 `prompt/chatId`；
- 但 backend schema 建议从第一版开始就预留完整上下文；
- 兼容当前前端时，可以把缺失字段从 chat/project 默认配置中推导。
- `MessageRead` 用于前端切换 chat 时读取历史消息；
- MVP 不建 `chat_summaries` 表；summary 存在 `chats.summary_text`。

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
3. 从 `chats` 解析 `model_id` 和 `lora_id`；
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

MVP 不建单独的 `chat_summaries` 表。先直接使用最近 N 条 messages；需要 summary 时，
使用 `chats.summary_text` 加最近 N 条 messages：

```text
summary + recent messages + current input
```

未来建议规则：

1. 每个 chat 在 `chats.summary_text` 维护摘要
2. 每累计到一定数量的新消息，比如 20 条，就触发一次摘要更新
3. 摘要更新后，仍从 `messages.sequence_number` 控制最近消息窗口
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

1. 先走 source upload staging/batch；
2. backend 创建 style profile；
3. 同时创建第一版 LoRA，状态为 `created`；
4. 将 upload batch 绑定为该 LoRA 的 `source_file_lists` / `source_files` metadata；
5. 由独立 training endpoint 提交 GPU training job；
6. GPU 返回 job id 后生成/更新 `training_jobs` row；
7. training 成功、失败或取消后删除 source file 内容，只保留 LoRA info 所需的轻量文件列表。

## 10.15 获取版本列表

返回某个 style 下所有 version：

```json
[
  {
    "id": "ver_1",
    "styleProfileId": "style_1",
    "displayVersion": "V1",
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

当前 frontend 可以给出 version label 的默认建议，但最终保存的是用户可编辑 text。

backend 规则：

- backend 保留内部 `version` integer 用于排序；
- API 使用 `displayVersion` 表示用户可见、可编辑的版本 label；
- frontend 可以基于已有版本建议 `V1` / `V2`；
- 创建 version 后初始状态为 `created`，不能激活或用于 chat；
- 提交 GPU training job 成功入队后，状态进入 `queued`。

## 10.16.1 提交版本训练任务

`POST /api/v1/styles/{style_id}/versions/{version_id}/training-jobs`

backend 行为：

1. 校验 style/version 属于当前用户；
2. 校验 version 处于 `created` 或允许重试的失败状态；
3. 校验 `source_files` 包含由 `/source/upload` 写入的有效 S3 object key；
4. 创建或复用幂等 `training_jobs` 记录；
5. 生成 SQS training message；
6. `SendMessage` 到 `TRAINING_QUEUE_URL`；
7. 写入 `training_jobs.status=queued`；
8. 同步 `loras.lora_status=queued`。

SQS message 必须包含：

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

Backend 不调用 `RunInstances`，不写 Launch Template，也不直接连接 training GPU。

## 10.16.2 训练状态回调

`POST /api/v1/internal/training-jobs/{jobId}/status`

这是已确认的 training-agent 内部回调路径。训练机通过它上报 heartbeat、进度和 terminal
result；实现必须保持幂等。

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

`adapterS3Uri`, `artifactVersion`, and `artifactSha256` are all required when
`status=succeeded`; all three are forbidden for non-success states. The URI is the exact immutable
directory `s3://<bucket>/adapters/{userId}/{jobId}/{artifactVersion}/`, and
`artifactSha256` is the lowercase SHA-256 of the exact `artifact_manifest.json` bytes.
`errorMessage` is required when `status=failed`.

状态迁移：

```text
queued -> running -> succeeded
queued -> running -> failed
queued -> canceled
queued -> running -> canceled
```

Backend 行为：

1. 校验 callback token 或等价内部鉴权；
2. 根据 `jobId` 查找 `training_jobs`；
3. 重复 terminal callback 直接返回 200；
4. `running` 更新 `last_heartbeat_at`、`instance_id`、`training_jobs.status=running`、
   `loras.lora_status=running`；
5. `succeeded` 先验证 bucket、user/job/version 和 manifest hash，再更新
   `training_jobs.status=succeeded`、`loras.lora_status=succeeded`、两表的
   `artifact_version/artifact_sha256`、`loras.save_path=adapterS3Uri`、`ended_at`；
6. `failed` 更新 `training_jobs.status=failed`、`loras.lora_status=failed`、
   `error_message`、`ended_at`；
7. `canceled` 更新 `training_jobs.status=canceled`、`loras.lora_status=canceled`、`ended_at`。

## 10.17 激活版本

只有 `succeeded` / `ready` 的 LoRA 版本可用于 chat generation。

backend 行为：

1. 校验版本属于当前用户；
2. 校验 `lora_status` 可用；
3. 只有 `succeeded` 的 LoRA 版本可激活；
4. 将 style profile 的 active version pointer 指向该 `lora_id`；
5. backend generation 时再次校验 LoRA base model、version 和 chat model 匹配。

## 10.18 取消训练任务

只有 `queued` 或 `running` job 可取消。

backend 行为：

1. 标记 `training_jobs.status = canceled`
2. 同步 `loras.lora_status = canceled`
3. 记录 `cancel_requested_at`
4. 不直接连接 training GPU；worker 通过 backend 状态/取消检查协作停止
5. 删除临时 source object 内容，只保留 DB metadata 和 durable dataset metadata

## 10.19 删除 Style / Version

数据库记录采用软删除；已经发布的 S3 adapter 目录通过 durable cleanup outbox 清理。

原因：

- `chats.lora_id` 会引用历史 LoRA version；
- 如果物理删除 LoRA row，会破坏历史 chat 的模型/风格引用；
- 软删除可以让普通列表隐藏记录，同时保留审计和历史上下文。

backend 行为：

1. 删除 version：设置 `loras.lora_status=deleted`；
2. 删除 style：设置 `voice_lora_sets.set_status=deleted`；
3. active version 不能直接删除，除非先切换 active version 或显式清空 active pointer；
4. `deleted` version/style 不出现在普通选择器中，也不能用于 chat generation。
5. 对每个已经成功发布的版本，校验并写入精确
   `adapters/{userId}/{jobId}/{artifactVersion}/` cleanup work，然后尝试删除该前缀下全部
   文件；失败保留在 outbox 中重试。
6. adapter cleanup 不复用 terminal source cleanup，也绝不能删除
   `datasets/{userId}/{datasetId}/`。
7. 如果 bucket 开启 versioning，request-time `DeleteObjects` 只隐藏当前版本；Terraform
   必须另行配置经过审查的 noncurrent-version/delete-marker lifecycle。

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

2026-07-22 决定：浏览器使用 multipart 将训练文件提交给 FastAPI；FastAPI 使用 env 中按环境选择的
AWS region、bucket 和 credential chain 上传 S3。浏览器不接收 AWS credential 或 presigned URL。

### 上传并绑定 LoRA

`POST /api/v1/source/upload`

请求使用 `multipart/form-data`：

```text
loraId    required UUID
file      required .md, .docx, or .doc
localPath optional metadata
```

Backend 行为：

1. 校验 LoRA ownership；
2. `.doc` / `.docx` 转换成 Markdown；
3. 使用 `source_file_lists.id` 作为 dataset id；
4. 上传到 `datasets/{user_id}/{dataset_id}/source/{source_id}/{filename}.md`；
5. 将 object key 写入 `source_files.file_path_server`；
6. 返回完整 source metadata。

最终训练任务消费的数据集路径必须按新 AWS 格式组织：

```text
s3://<bucket>/datasets/{user_id}/{dataset_id}/raw.jsonl
s3://<bucket>/datasets/{user_id}/{dataset_id}/processed.jsonl
```

SQS message 同时携带 `sourceObjectKeys`，让 training worker 可以读取原始 Markdown source。
`processed.jsonl` 的生成仍由 backend/offline worker/training worker 的最终职责决定。

旧 `source_upload_batches` / `source_upload_files` 表和 `/source-files/complete` 仅用于兼容已签发的历史
batch。新的 `/source-files/presign` 路由已删除。

## 11.3 训练任务执行建议

不要在 API 请求里同步训练。

建议流程：

1. API 创建 LoRA version；
2. 创建 `source_file_lists` 和 `source_files`；
3. 确认 `/source/upload` 已写入 S3 object key，并计算
   `datasets/{user_id}/{dataset_id}/processed.jsonl`；
4. 创建或复用 `training_jobs` 记录，状态 `queued`；
5. 推送到 SQS training queue；
6. Training ASG worker 消费 SQS 并异步执行训练；
7. Worker 通过 `POST /api/v1/internal/training-jobs/{jobId}/status` 上报 `running` /
   terminal status；
8. 训练完成后更新：
   - `training_jobs.status`
   - `loras.lora_status`
   - `loras.save_path`
9. 训练流程结束后可以删除临时 source object，保留 durable dataset metadata。

Current implementation deletes temporary S3 source objects when the internal callback reports
`succeeded`, `failed`, or `canceled`. It does not delete the LoRA/source metadata rows.

Adapter / logs / checkpoints 必须按 AWS 文档固定格式写入：

```text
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

`adapterOutputPrefix` only ends at `{job_id}/`. Training selects `artifact_version`, publishes a
complete PEFT directory beneath it, and writes `READY` last. Backend stores the final directory URI,
version, and manifest SHA-256 instead of separate paths for JSON and safetensors.

Do not use Redis / `arq` / `rq` / `celery` for AWS production training dispatch. The confirmed
queue is SQS and ASG scales from queue depth.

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
3. `POST /logout`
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

1. `/style` 已在配置 API base URL 时读取 backend Style/version/model 数据；未配置时才使用
   local mock fallback。
2. generation 已统一为 `POST /api/v1/chats/{chat_id}/generate` + `{content}`，并写入
   `messages`；不再存在 `/outputs` 调用。
3. `/register` 成功后 frontend 仍跳 `/`，而 `/` 是 baseline 占位页，正式产品应决定跳
   `/app` 或 onboarding。
4. `/forgot-password` 在 UI 中有入口，但还没有页面和完整 API 流程。
5. localhost 假 S3/SQS/worker/vLLM 全流程已通过；真实 dev AWS 与 GPU LoRA path 仍待配置验证。
6. 如果未来加入 summary 自动维护，更新时机必须稳定，避免聊天“记忆感”忽强忽弱。

---

## 16. 最终建议

对 backend 团队，最实用的策略是：

1. 前端直接跟随 backend 现有 `/api/v1` 业务域路由，不再扩展未被真实客户端需要的 alias；
2. session 使用 HttpOnly opaque cookie，token hash 存 PostgreSQL `user_sessions`；
3. generation 落 `messages`，不为 MVP 建 `outputs`；
4. memory 使用 `summary_text + recent messages`，summary 自动更新留待长对话需求；
5. style/LoRA 训练走异步 job，SQS publication 通过 DB outbox 支持幂等重试；
6. source 文件通过 FastAPI 上传 S3；终态 callback 删除 S3 临时内容但保留 DB metadata，
   paired dataset 仍是不可由训练清理删除的耐久资产；
7. 下一阶段重点是真实 dev AWS、worker cancel 消费和 GPU vLLM LoRA path 验证。

这样做的好处是：

- 前端现在可以尽快联调；
- backend 不会因为兼容当前不完整接口而把内部结构做坏；
- 后续前端切到正式 `/api/v1` 时，迁移成本很低。

---

## 17. 开发记录

### 2026-07-23T20:06:59-04:00 — 固化目录 Artifact、回调身份与删除语义

Git context:

- branch: `gpu_ec2_restricts`
- base commit: `4c2c91a`
- result: local working-tree changes; no commit, push, or PR created in this work

Implemented:

1. `loras` and `training_jobs` now persist `artifact_version` and `artifact_sha256` together with
   the one final directory URI.
2. Successful Training callbacks require and validate
   `adapterS3Uri + artifactVersion + artifactSha256`; the URI must exactly match the configured
   bucket and `adapters/{userId}/{jobId}/{artifactVersion}/`.
   Repeating the exact committed success is idempotent; changing its immutable identity returns
   `409 TRAINING_ARTIFACT_CONFLICT`.
3. Backend generation derives `lora-<loraId>-<manifestHashPrefix>` and sends the complete immutable
   identity to Working Adapter Manager.
4. Style/version deletion remains a DB soft delete but records a durable
   `artifact_cleanup_outbox` item and deletes only the validated final adapter version prefix.
   Failed cleanup remains retryable through later delete traffic or
   `scripts/drain_artifact_cleanup_outbox.py`.
5. Temporary training-source cleanup remains exact-object deletion and is deliberately separate
   from adapter-prefix cleanup; durable dataset prefixes are never adapter cleanup targets.
6. Added Alembic revision `20260723_0005_adapter_artifact_identity` and synchronized the SQL/schema
   and API design documents.

Verification at this checkpoint:

- Alembic upgrade `20260722_0004 -> 20260723_0005` completed against the configured local
  PostgreSQL development database.
- Targeted unit/contract run after the final callback-shape test: `19 passed`.
- PostgreSQL style/workspace integration run after the migration: `9 passed`.
- Full Backend suite after adding six durable-dataset deletion-boundary cases: `77 passed` with
  14 existing/upstream deprecation warnings.
- Local HTTP flow with fake S3/SQS/worker/vLLM passed using the versioned directory callback and
  exact Working load identity; it persisted two messages and performed one load plus one
  generation.
- The first full-suite attempt inside the restricted sandbox produced 25 setup errors because
  localhost PostgreSQL access was denied. Re-running the identical suite with approved local
  database access passed the suite; the setup errors were environmental, not assertions.
- A first cleanup-retry test reused one async SQLAlchemy session across separate event loops and
  failed for that test-harness reason. The test was corrected to keep one client/event loop and
  then passed; no production cleanup behavior was weakened.
- Real AWS S3 deletion, GPU Training publication, and GPU Working load remain unverified and are
  required before production use.
