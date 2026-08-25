# Personal LoRA Backend

[English](./README.md) | [简体中文](./README.zh-CN.md)

Personal LoRA 的 FastAPI 控制面。该服务位于 Next.js 客户端与私有 GPU 执行面之间，负责身份认证与授权、PostgreSQL 数据持久化、训练源接入、训练任务编排，以及支持 LoRA 的内容生成。

## Backend 已实现能力

- 邮箱/密码注册与登录，以及基于数据库的透明 `HttpOnly` Session。
- 账号设置、显示名修改、退出登录与可配置的 Remember Me 有效期。
- 用户隔离的 Project、绑定模型/LoRA 的 Chat、有序消息历史与 Markdown 内容生成。
- Base Model Catalog、Style Profile、LoRA 版本、激活、取消与软删除。
- TXT、Markdown、DOC、DOCX 的 multipart 上传、校验与 Markdown 标准化。
- 按环境隔离的 S3 存储、内容 Hash 去重与临时训练源生命周期管理。
- 通过 PostgreSQL Transactional Outbox 与 SQS 实现幂等训练任务提交。
- 带认证、遵循状态机的训练回调与不可变 Adapter Artifact Identity。
- 通过独立 Cleanup Outbox 实现可重试的 Adapter 清理。
- 面向私有 vLLM 兼容服务的动态 LoRA 加载与 Chat Completion 编排。
- 统一 camelCase 响应、结构化错误、Request ID、CORS 与异步数据库访问。

## 系统架构

```mermaid
flowchart LR
    Web[Next.js 客户端] -->|HTTPS + HttpOnly Cookie| API[FastAPI Router]

    subgraph Backend[Personal LoRA Backend]
      API --> Service[Service Layer<br/>业务规则 + 权限校验]
      Service --> Repo[Repository Layer<br/>仅负责持久化]
      Repo --> DB[(PostgreSQL)]

      Service --> Auth[密码与 Session 安全]
      Service --> Upload[训练源标准化<br/>与校验]
      Service --> Training[训练编排<br/>与 Transactional Outbox]
      Service --> Generation[Chat Memory + 模型/LoRA<br/>兼容性校验]
    end

    Upload --> S3[(Amazon S3)]
    Training --> SQS[[Amazon SQS]]
    SQS --> Worker[GPU Training Worker]
    Worker -->|认证状态回调| API
    Worker -->|Adapter + 日志 + Checkpoint| S3
    Generation -->|加载 Adapter + 生成| VLLM[私有 Adapter Manager / vLLM]
    VLLM --> S3
```

服务内部依赖方向固定为：

```text
API Router → Service → Repository → Database
```

Router 只负责校验传输层输入并返回 Response Model；Service 负责业务规则、权限、外部 Provider 编排与事务边界；Repository 只负责读写数据，不依赖 FastAPI。

## 核心请求流程

### 身份认证

```text
账号凭据
  → bcrypt 校验密码
  → 以 HttpOnly Cookie 返回透明 Session Token
  → PostgreSQL 只保存 Token 的 SHA-256 Hash
  → Auth Dependency 解析当前用户
```

数据库不会保存原始 Session Token。Cookie 安全选项、普通有效期与 Remember Me 有效期均可按环境配置。

### 训练源上传与任务提交

```mermaid
sequenceDiagram
    participant C as Client
    participant B as FastAPI Backend
    participant D as PostgreSQL
    participant S as S3
    participant Q as SQS
    participant W as Training Worker

    C->>B: multipart 上传训练源
    B->>B: 校验并标准化为 Markdown
    B->>S: 写入临时 Source Object
    B->>D: 保存 Source Metadata
    C->>B: 提交训练任务
    B->>D: 创建/复用 Job + Committed Outbox
    B->>Q: 发布幂等 Job Envelope
    W->>Q: 消费 Job
    W->>S: 发布 Dataset、日志、Checkpoint、Adapter
    W->>B: 认证状态回调
    B->>D: 更新 Job 与 LoRA 状态
    B->>S: 清理终态临时训练源
```

训练任务公开状态为 `queued`、`running`、`succeeded`、`failed`、`canceled`。同一个 LoRA Version 会复用 Job Identity，因此重复提交不会创建重复 Adapter。

成功回调记录一个不可变 Adapter 目录：

```text
s3://<bucket>/adapters/<userId>/<jobId>/<artifactVersion>/
├── adapter_config.json
├── adapter_model.safetensors
├── eval_metrics.json
├── artifact_manifest.json
└── READY
```

Backend 在接受成功状态前会校验 URI、`artifactVersion` 与精确 Artifact Manifest 的 SHA-256。任务进入终态后会清理临时上传对象，同时保留其 Metadata 和长期保留的 Paired Dataset。

### LoRA 内容生成

```text
认证用户
  → 校验 Chat 所有权
  → 解析精确 Base Model 与 LoRA
  → 强制校验模型/Adapter 兼容性
  → 构建 System + Summary + 最近消息 + 当前输入
  → 请求加载 Adapter
  → 请求 vLLM Chat Completion
  → 原子保存 User 与 Assistant Message
```

线上推理链完全使用自托管服务：Client → Backend → 私有 Adapter Manager/vLLM → Backend → Client，不会使用闭源模型作为实时降级路径。

## API 概览

默认 API Prefix 为 `/api/v1`。服务运行后可通过 `/docs` 查看 FastAPI OpenAPI 文档。

| 模块 | 接口 |
| --- | --- |
| 健康检查 | `GET /health`、`GET /api/v1/health` |
| 身份认证 | `POST /user/register`、`POST /user/login`、`POST /user/logout` |
| 账号 | `GET /user/account/settings`、`PATCH /user/account/profile` |
| Project | `GET /projects`、`POST /projects` |
| Chat | `GET /chats`、`POST /chats` |
| Message | `GET /chats/{chatId}/messages`、`POST /chats/{chatId}/generate` |
| Model 与 Style | `GET /base-models`、`GET /styles`、`POST /styles`、`DELETE /styles/{styleId}` |
| LoRA Version | 查询/创建 Version，以及激活和删除接口 |
| Training | 提交 Version Job、取消 Job、内部认证状态回调 |
| Source | `POST /source/upload`、`GET /source/metadata` |

系统同时保留顶层 `/login`、`/register`、`/logout` 兼容路由。产品自有的请求与响应字段统一使用 camelCase。

## 训练源限制

Backend 是上传规则的权威校验方：

| 规则 | 限制 |
| --- | --- |
| 支持类型 | `.txt`、`.md`、`.doc`、`.docx` |
| 训练前最少 Active Source | 3 |
| 单个 Source 最大尺寸 | 5 MiB |
| Active Source Set 总上限 | 100 MiB |

TXT 与 Markdown 直接进行标准化；DOCX 的段落和表格会转为 Markdown；旧版 `.doc` 使用配置的外部 Converter Command。

## 技术栈

- Python `>=3.11,<3.13`
- FastAPI 与 Uvicorn
- Pydantic Settings
- SQLAlchemy 2 Async 与 `asyncpg`
- PostgreSQL 与 Alembic
- boto3：S3 与 SQS
- httpx：推理服务 Client
- bcrypt 密码 Hash
- pytest、pytest-asyncio、Ruff 与 mypy

## 本地开发

本仓库所有 Python 命令统一在 `appDev` Conda 环境运行。

### 1. 配置 PostgreSQL

创建数据库后复制环境变量模板：

```bash
cp .env.example .env
```

至少配置：

```dotenv
APP_ENV=dev
FRONTEND_ORIGIN=http://localhost:3000
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/personal_lora
SESSION_COOKIE_SECURE=false
```

S3、SQS、Callback 和 vLLM 配置仅在对应集成流程中需要。所有 Credential 与 Token 都必须排除在版本控制之外。

### 2. 执行数据库迁移

```bash
conda run -n appDev ./scripts/migrate.sh
```

### 3. 启动 API

```bash
conda run -n appDev uvicorn app.main:app --reload
```

默认地址：

- API：[http://localhost:8000](http://localhost:8000)
- OpenAPI UI：[http://localhost:8000/docs](http://localhost:8000/docs)
- Health：[http://localhost:8000/health](http://localhost:8000/health)

## 验证命令

```bash
conda run -n appDev python -m pytest -q
conda run -n appDev ruff check .
conda run -n appDev mypy app
```

使用 Fake Cloud/GPU Dependency 运行本地 Browser-to-Backend 流程，可参考 [`tests/run_local_e2e_flow.py`](./tests/run_local_e2e_flow.py)。

## 数据库迁移

ORM Model 位于 [`app/db/models/core.py`](./app/db/models/core.py)，Alembic Revision 位于 [`alembic/versions/`](./alembic/versions/)。不得手工修改已部署环境的 Schema。

```bash
conda run -n appDev ./scripts/new_migration.sh "describe the change"
conda run -n appDev ./scripts/migrate.sh
```

Backend 持久化 Identity 与 Session、Model Catalog、Style/LoRA 状态、Source Metadata、Training/Outbox 状态、Project、Chat 和有序 Message。生成的 Markdown 保存为 Assistant Message Content，不单独创建 Outputs Table。

## 仓库结构

```text
small_backend/
├── app/
│   ├── api/v1/endpoints/       # FastAPI Transport Layer
│   ├── core/                   # 配置、安全、错误与 Request ID
│   ├── db/                     # Async Engine 与 ORM Model
│   ├── repositories/           # Persistence Adapter
│   ├── schemas/                # Pydantic API Contract
│   └── services/               # 业务与外部集成编排
├── alembic/                    # 版本化数据库迁移
├── packer/                     # 不可变 Backend AMI 定义
├── scripts/                    # Migration 与 Outbox 运维脚本
├── tests/                      # Unit、Integration、Contract 与本地 E2E Test
├── ai/                         # 仓库约束与架构上下文
└── routeMap/                   # API、数据库、部署与开发记录
```

## 安全与数据边界

- Backend 是 Identity、Ownership 和模型/LoRA 兼容性的权威来源。
- 浏览器不会获得 AWS Credential，也不会直接访问 GPU 服务。
- 密码使用 bcrypt；数据库只保存 Session Token Hash。
- Training Callback 必须携带服务端 Token。
- GPU Training Worker 不会获得数据库 Credential。
- Secret 不得出现在源码、AMI、客户端可见变量或普通应用日志中。
- Paired Dataset 是长期保留资产；Adapter Cleanup 与临时 Source Cleanup 是两个严格隔离的流程。

## 更多文档

- [Backend 架构规则](./ai/backend-architecture.md)
- [API Contract](./ai/api-contract.md)
- [项目背景](./ai/project-background.md)
- [数据库设计](./routeMap/DATABASE_SCHEMA.md)
- [Workspace 与 Chat API](./routeMap/WORKSPACE_CHAT_API_PR.md)
- [Backend 开发记录](./routeMap/BACKEND_FASTAPI_DEV_DOC.md)
- [AMI 与 ASG 部署](./routeMap/AMI_ASG_DEPLOYMENT.md)
