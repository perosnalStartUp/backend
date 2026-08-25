# Personal LoRA Backend

[English](./README.md) | [简体中文](./README.zh-CN.md)

The FastAPI control plane for Personal LoRA. This service sits between the Next.js client and the private GPU execution plane, owning authentication, authorization, PostgreSQL persistence, source ingestion, training orchestration, and LoRA-aware generation.

## What this backend delivers

- Email/password registration and login with opaque, database-backed `HttpOnly` sessions.
- Account settings, display-name updates, session logout, and configurable remember-me expiry.
- User-owned Projects, model/LoRA-bound Chats, ordered message history, and Markdown generation.
- Base-model catalog, Style Profiles, versioned LoRAs, activation, cancellation, and soft deletion.
- Multipart uploads for TXT, Markdown, DOC, and DOCX sources with validation and Markdown normalization.
- Environment-scoped S3 storage, content-hash deduplication, and temporary-source lifecycle management.
- Idempotent training-job creation through a committed PostgreSQL outbox and SQS dispatch.
- Authenticated, state-safe training callbacks with immutable adapter artifact identity.
- Retryable adapter cleanup through a dedicated cleanup outbox.
- Dynamic LoRA loading and chat-completion orchestration against a private vLLM-compatible service.
- Consistent camelCase responses, structured errors, request IDs, CORS, and async database access.

## Architecture

```mermaid
flowchart LR
    Web[Next.js client] -->|HTTPS + HttpOnly cookie| API[FastAPI routers]

    subgraph Backend[Personal LoRA Backend]
      API --> Service[Service layer<br/>business rules + authorization]
      Service --> Repo[Repository layer<br/>persistence only]
      Repo --> DB[(PostgreSQL)]

      Service --> Auth[Password + session security]
      Service --> Upload[Source normalization<br/>and validation]
      Service --> Training[Training orchestration<br/>and transactional outbox]
      Service --> Generation[Chat memory + model/LoRA<br/>compatibility checks]
    end

    Upload --> S3[(Amazon S3)]
    Training --> SQS[[Amazon SQS]]
    SQS --> Worker[GPU training worker]
    Worker -->|authenticated callback| API
    Worker -->|adapter + logs + checkpoints| S3
    Generation -->|load adapter + completion| VLLM[Private Adapter Manager / vLLM]
    VLLM --> S3
```

The dependency direction inside the service is fixed:

```text
API router → Service → Repository → Database
```

Routers validate transport input and return response models. Services own business rules, authorization, provider coordination, and transaction boundaries. Repositories only retrieve and persist data and do not depend on FastAPI.

## Core request flows

### Authentication

```text
credentials
  → bcrypt password verification
  → opaque session token returned as HttpOnly cookie
  → SHA-256 token hash stored in PostgreSQL
  → authenticated dependency resolves the current user
```

Raw session tokens are never stored in the database. Cookie security, normal expiry, and remember-me expiry are environment-configurable.

### Source upload and training

```mermaid
sequenceDiagram
    participant C as Client
    participant B as FastAPI Backend
    participant D as PostgreSQL
    participant S as S3
    participant Q as SQS
    participant W as Training Worker

    C->>B: multipart source upload
    B->>B: validate + normalize to Markdown
    B->>S: write temporary source object
    B->>D: persist source metadata
    C->>B: submit training job
    B->>D: create/reuse job + committed outbox
    B->>Q: publish idempotent job envelope
    W->>Q: consume job
    W->>S: publish dataset, logs, checkpoints, adapter
    W->>B: authenticated status callback
    B->>D: transition job and LoRA state
    B->>S: clean terminal temporary sources
```

Training jobs use the public states `queued`, `running`, `succeeded`, `failed`, and `canceled`. The same LoRA version reuses its job identity, so a repeated submission does not create a duplicate adapter.

A successful callback records one immutable adapter directory:

```text
s3://<bucket>/adapters/<userId>/<jobId>/<artifactVersion>/
├── adapter_config.json
├── adapter_model.safetensors
├── eval_metrics.json
├── artifact_manifest.json
└── READY
```

The backend validates the URI, `artifactVersion`, and SHA-256 of the exact artifact manifest before accepting success. Temporary uploaded source objects are cleaned at terminal state while their metadata and the durable paired dataset remain intact.

### LoRA-aware generation

```text
authenticate user
  → verify Chat ownership
  → resolve the exact base model and LoRA
  → enforce model/adapter compatibility
  → build system + summary + recent messages + current input
  → request adapter load
  → request vLLM chat completion
  → persist user and assistant messages atomically
```

The live inference path is exclusively self-hosted: Client → Backend → private Adapter Manager/vLLM → Backend → Client. No closed-source model is used as a live fallback.

## API overview

The default base prefix is `/api/v1`. OpenAPI documentation is available from FastAPI at `/docs` while the service is running.

| Area | Endpoints |
| --- | --- |
| Health | `GET /health`, `GET /api/v1/health` |
| Authentication | `POST /user/register`, `POST /user/login`, `POST /user/logout` |
| Account | `GET /user/account/settings`, `PATCH /user/account/profile` |
| Projects | `GET /projects`, `POST /projects` |
| Chats | `GET /chats`, `POST /chats` |
| Messages | `GET /chats/{chatId}/messages`, `POST /chats/{chatId}/generate` |
| Models and Styles | `GET /base-models`, `GET /styles`, `POST /styles`, `DELETE /styles/{styleId}` |
| LoRA versions | `GET/POST /styles/{styleId}/versions`, activate and delete version routes |
| Training | submit version job, cancel job, and authenticated internal status callback |
| Sources | `POST /source/upload`, `GET /source/metadata` |

Top-level `/login`, `/register`, and `/logout` compatibility routes are also retained. Product-owned request and response fields use camelCase.

## Source limits

The backend is authoritative for upload constraints:

| Constraint | Limit |
| --- | --- |
| Supported files | `.txt`, `.md`, `.doc`, `.docx` |
| Minimum active sources for training | 3 |
| Maximum source size | 5 MiB |
| Maximum active source set | 100 MiB |

TXT and Markdown are normalized directly. DOCX paragraphs and tables are converted to Markdown. Legacy `.doc` files use the configured external converter command.

## Technology stack

- Python `>=3.11,<3.13`
- FastAPI and Uvicorn
- Pydantic Settings
- SQLAlchemy 2 async and `asyncpg`
- PostgreSQL and Alembic
- boto3 for S3 and SQS
- httpx for the inference service
- bcrypt password hashing
- pytest, pytest-asyncio, Ruff, and mypy

## Local development

All Python commands for this repository run in the `appDev` Conda environment.

### 1. Configure PostgreSQL

Create a database, then copy the environment template:

```bash
cp .env.example .env
```

At minimum, set:

```dotenv
APP_ENV=dev
FRONTEND_ORIGIN=http://localhost:3000
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/personal_lora
SESSION_COOKIE_SECURE=false
```

S3, SQS, callback, and vLLM settings are required for their corresponding integration flows. Keep credentials and tokens out of source control.

### 2. Apply migrations

```bash
conda run -n appDev ./scripts/migrate.sh
```

### 3. Start the API

```bash
conda run -n appDev uvicorn app.main:app --reload
```

The default endpoints are:

- API: [http://localhost:8000](http://localhost:8000)
- OpenAPI UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- Health: [http://localhost:8000/health](http://localhost:8000/health)

## Validation

```bash
conda run -n appDev python -m pytest -q
conda run -n appDev ruff check .
conda run -n appDev mypy app
```

To exercise the documented local browser-to-backend flow with fake cloud/GPU dependencies, see [`tests/run_local_e2e_flow.py`](./tests/run_local_e2e_flow.py).

## Database migrations

ORM models live in [`app/db/models/core.py`](./app/db/models/core.py), and Alembic revisions live in [`alembic/versions/`](./alembic/versions/). Never change a deployed schema manually.

```bash
conda run -n appDev ./scripts/new_migration.sh "describe the change"
conda run -n appDev ./scripts/migrate.sh
```

The backend persists identity and sessions, model catalog entries, Style/LoRA state, source metadata, training/outbox state, Projects, Chats, and ordered Messages. Generated Markdown is stored as assistant message content rather than in a separate outputs table.

## Repository structure

```text
small_backend/
├── app/
│   ├── api/v1/endpoints/       # FastAPI transport layer
│   ├── core/                   # configuration, security, errors, request IDs
│   ├── db/                     # async engine and ORM models
│   ├── repositories/           # persistence adapters
│   ├── schemas/                # Pydantic API contracts
│   └── services/               # business and integration orchestration
├── alembic/                    # versioned database migrations
├── packer/                     # immutable backend AMI definition
├── scripts/                    # migration and outbox operations
├── tests/                      # unit, integration, contract, and local E2E tests
├── ai/                         # repository invariants and architecture context
└── routeMap/                   # API, database, deployment, and development records
```

## Security and data boundaries

- The backend is authoritative for identity, ownership, and model/LoRA compatibility.
- Browsers never receive AWS credentials or direct access to GPU services.
- Passwords use bcrypt; only session-token hashes are persisted.
- Training callbacks require a server-side token.
- GPU training workers do not receive database credentials.
- Secrets must not appear in source, AMIs, client-visible variables, or application logs.
- Paired datasets are durable assets; adapter cleanup and temporary-source cleanup are deliberately separate operations.

## Further documentation

- [Backend architecture rules](./ai/backend-architecture.md)
- [API contract](./ai/api-contract.md)
- [Project background](./ai/project-background.md)
- [Database schema](./routeMap/DATABASE_SCHEMA.md)
- [Workspace and Chat API](./routeMap/WORKSPACE_CHAT_API_PR.md)
- [Backend development record](./routeMap/BACKEND_FASTAPI_DEV_DOC.md)
- [AMI and ASG deployment](./routeMap/AMI_ASG_DEPLOYMENT.md)
