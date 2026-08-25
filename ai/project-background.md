# Personal LoRA Project Background and Implementation Status

> Snapshot date: 2026-07-22  
> Backend snapshot: `small_backend`, branch `gpu_ec2_restricts`, commit `4c2c91a`  
> Frontend snapshot: `webPage`, branch `main`, commit `bcfbbd5`  
> Purpose: explain what the product is building, what is genuinely implemented, what is only
> locally simulated or designed, and what should be built next.

## 1. Executive Summary

Personal LoRA is a personalized writing product. A user uploads examples of their writing, the
system derives a reusable paired dataset, trains a LoRA adapter for a selected base model, and uses
that adapter during chat-style content generation.

The intended user journey is:

```text
Register/login
-> create a Style
-> upload source documents
-> build paired training data
-> train a LoRA version
-> activate a successful version
-> create a Project and Chat
-> generate content with the exact base model + LoRA
```

Current position:

- The Next.js frontend and FastAPI backend implement the visible MVP workflows.
- Authentication, account settings, projects/chats, Style/version management, source upload
  orchestration, SQS submission, training callbacks and a vLLM HTTP client exist.
- The browser-to-backend workflow has passed locally with real PostgreSQL and fake
  S3/SQS/GPU/vLLM dependencies.
- The current Backend suite passes: `60 passed`, with `10` dependency deprecation warnings.
- Real AWS S3/SQS/ASG behavior has not been verified end to end.
- GPU Working EC2 and GPU Training EC2 are designed but not implemented.
- No real LoRA has completed the intended path from user files through training and then real vLLM
  multi-LoRA inference.

The project is at the boundary between a connected Web/backend MVP and the first real GPU
execution-plane implementation.

## 2. Status Vocabulary

Use these labels consistently:

| Label | Meaning |
|---|---|
| Implemented | Code exists in the referenced repository |
| Locally verified | Executed locally against real local dependencies or documented fakes |
| AWS verified | Executed against identified non-production AWS resources |
| GPU verified | Executed on the selected real GPU hardware/runtime |
| Deployed | Running in an identified environment |
| Designed only | Architecture/specification exists but implementation does not |
| Not started | Neither implementation nor meaningful verification exists |

Do not treat “implemented” as “AWS verified,” “GPU verified,” or “deployed.”

## 3. Product Goal

### 3.1 User problem

Generic writing assistants tend to produce a common model voice. This product aims to learn a
specific user's recurring writing characteristics from their own examples and make that style
reusable across projects and chats.

### 3.2 Product promise

The system should:

- preserve the user's writing characteristics without inventing facts;
- let one user maintain multiple Style/voice sets;
- support multiple LoRA versions per Style;
- keep historical versions visible;
- activate only a successfully trained version;
- ensure a Chat uses a LoRA compatible with its selected base model;
- generate long-form Markdown content in a workspace-like UI.

### 3.3 Core technical strategy

- One self-hosted base model deployment serves many users.
- Each user/style version is represented by a relatively small LoRA adapter.
- vLLM selects a compatible LoRA per request.
- Per-user paired datasets are retained so adapters can be regenerated after a base-model upgrade.
- Closed-source models may be used only in an approved offline data-synthesis pipeline, never in
  live inference.

## 4. Non-Negotiable Invariants

### 4.1 Live inference boundary

The production request path is:

```text
Frontend -> Backend -> self-hosted GPU Working service -> Backend -> Frontend
```

No closed-source API is allowed as live fallback, temporary implementation or test path.

### 4.2 Durable data boundary

- The neutral-input → user-style-output paired dataset is the durable asset.
- LoRA adapters are disposable and regenerable.
- User-uploaded source objects are temporary training inputs.
- Terminal training cleanup may delete temporary source objects but must retain metadata.
- Temporary-source cleanup must never delete the durable paired dataset.

### 4.3 Model compatibility

- A LoRA is specific to an exact base model revision.
- A Chat cannot use a LoRA trained for another model.
- A base-model upgrade intentionally requires retraining adapters from retained paired data.

### 4.4 API and security

- Product-owned API fields use camelCase.
- Backend is authoritative for user identity, ownership and business authorization.
- Browsers never receive AWS credentials.
- GPU Training instances do not receive database credentials.
- Secrets do not belong in source control, AMIs, images, Terraform state values exposed in plans,
  or ordinary application logs.

## 5. System Architecture

```mermaid
flowchart LR
    User["User"] --> Frontend["Next.js Frontend"]
    Frontend --> Backend["FastAPI Backend"]
    Backend --> DB["PostgreSQL"]
    Backend --> S3["AWS S3"]
    Backend --> SQS["AWS SQS"]
    SQS --> Training["GPU Training EC2 / ASG"]
    Training --> S3
    Training -->|"status callback"| Backend
    Backend --> Working["GPU Working EC2 / vLLM"]
    Working --> S3
    Working --> Backend
```

### 5.1 Frontend

Repository:

```text
/Users/eric/Documents/starUp/personal_lora/webPage/project
```

Responsibilities:

- login/register/logout UI;
- workspace/project/chat UI;
- Markdown generation result view;
- Style/version creation and status UI;
- source-file selection and upload requests;
- training submission, retry, activation, cancellation and soft-delete actions;
- account/settings UI;
- API adapters and local mock fallback when no Backend URL is configured.

### 5.2 Backend

Repository:

```text
/Users/eric/Documents/starUp/personal_lora/small_backend
```

Responsibilities:

- email/password authentication and database-backed sessions;
- user ownership and authorization;
- PostgreSQL persistence;
- project/chat/message orchestration;
- model/LoRA compatibility checks;
- source conversion and S3 upload;
- training-job idempotency and SQS submission;
- authenticated worker callbacks and terminal source cleanup;
- vLLM/LoRA inference request orchestration;
- server-side secrets and environment-specific AWS configuration.

### 5.3 GPU Working EC2

Repository/design staging location:

```text
/Users/eric/Documents/starUp/personal_lora/gpu_ec2
```

Status: designed only.

Responsibilities:

- run one pinned Qwen 7B base model in vLLM;
- load many compatible user LoRAs;
- select the correct LoRA per generation request;
- safely materialize S3 artifacts into local vLLM paths;
- provide backpressure, caching, health checks and metrics.

The selected design places a LoRA Adapter Manager in front of vLLM.

### 5.4 GPU Training EC2

Repository/design staging location:

```text
/Users/eric/Documents/starUp/personal_lora/gpu_ec2
```

Status: designed only.

Responsibilities:

- consume SQS jobs;
- build and retain the paired dataset;
- train and evaluate a LoRA;
- upload checkpoints, logs, metrics and adapter artifacts;
- callback Backend state;
- handle cancellation, duplicate messages and interruption;
- protect active workers from normal ASG scale-in.

### 5.5 AWS infrastructure

Target ownership:

- Terraform owns network, IAM, storage, queues, Launch Templates, ASGs, ALB and monitoring.
- Packer produces immutable AMIs.
- GitHub Actions validates, builds and passes approved AMI IDs into Terraform.
- Application configuration and secrets are injected at runtime.

The current Backend deployment workflow predates the GPU design. It uses repository AWS
credentials and directly creates a child Launch Template version before starting an ASG refresh.
The planned GPU execution plane instead uses GitHub OIDC and Terraform as the sole Launch
Template/ASG writer. The older Backend workflow should not be copied unchanged into the GPU repo.

## 6. Main Domain Model

The original MVP domain design had ten tables. The current ORM/migration state has fourteen:
the ten domain tables plus database sessions, legacy upload-staging tables and a training outbox.

| Table | Purpose |
|---|---|
| `user_profiles` | User identity, profile, plan and password hash |
| `user_sessions` | Hashed opaque session tokens |
| `models` | Base model catalog |
| `voice_lora_sets` | User-visible Style/voice containers |
| `loras` | Versioned LoRA records and artifact path/status |
| `source_file_lists` | Uploaded source set associated with a LoRA |
| `source_files` | Temporary source-object metadata |
| `source_upload_batches` | Legacy/historical staged-upload batch records |
| `source_upload_files` | Legacy/historical staged-upload object records |
| `training_jobs` | One idempotent training job per LoRA version |
| `training_outbox` | Committed SQS message payload and publish-attempt state |
| `workspaces` | Projects |
| `chats` | Chat model/LoRA selection and summary field |
| `messages` | Ordered user/system/assistant history |

MVP intentionally does not have:

- a separate `outputs` table; generated Markdown is stored in `messages.content`;
- normalized subscription/billing tables;
- a separate chat-summary table; `chats.summary_text` is the current field;
- one database row for every paired-dataset item.

Schema changes use Alembic. Current migration chain:

```text
20260701_0001_final_mvp_schema
20260701_0002_style_api_lifecycle
20260714_0003_aws_training_statuses
20260722_0004_integration_reliability
```

## 7. Core Integration Contracts

### 7.1 Source upload

```text
POST /api/v1/source/upload
Content-Type: multipart/form-data
```

Input:

```text
loraId
file
localPath optional
```

Accepted types:

```text
.txt
.md
.doc
.docx
```

Rules:

- at least 3 active sources before training;
- at most 5 MiB per source;
- at most 100 MiB for the active source set;
- Backend converts supported files to normalized Markdown;
- Backend uploads to S3 and persists metadata;
- `.doc` requires a configured external converter; no converter is bundled.

### 7.2 Training submission

```text
POST /api/v1/styles/{styleId}/versions/{versionId}/training-jobs
```

Backend creates or reuses an idempotent job and committed outbox row, then publishes:

```json
{
  "jobId": "...",
  "userId": "...",
  "loraId": "...",
  "modelId": "...",
  "datasetS3Uri": "s3://.../processed.jsonl",
  "adapterOutputPrefix": "s3://.../adapters/...",
  "trainingLogPrefix": "s3://.../training-logs/...",
  "checkpointPrefix": "s3://.../checkpoints/...",
  "sourceObjectKeys": ["..."],
  "callbackPath": "/api/v1/internal/training-jobs/<jobId>/status"
}
```

Important: Backend currently calculates the future `processed.jsonl` URI; it does not create that
dataset. Dataset construction belongs to GPU Training.

### 7.3 Training status callback

```text
POST /api/v1/internal/training-jobs/{jobId}/status
X-Training-Callback-Token: <secret>
```

Current job states:

```text
queued
running
succeeded
failed
canceled
```

Terminal callbacks clean temporary source objects while retaining their metadata. A succeeded
callback records one exact immutable adapter-directory URI plus `artifactVersion` and
`artifactSha256`. The hash is over the exact published `artifact_manifest.json` bytes.

The Artifact is a PEFT directory rather than one object:

```text
s3://<bucket>/adapters/<userId>/<jobId>/<artifactVersion>/
  adapter_config.json
  adapter_model.safetensors
  eval_metrics.json
  artifact_manifest.json
  READY
```

Training receives the parent ending at `<jobId>/`, uploads payloads and the manifest, then writes
`READY` last. Backend validates and stores the final version directory; it does not need a DB column
for each file.

### 7.4 Generation

```text
POST /api/v1/chats/{chatId}/generate
```

Backend:

1. verifies Chat ownership;
2. verifies active base model;
3. verifies LoRA ownership, status and artifact path;
4. verifies base model compatibility;
5. builds `system + summary + recent N messages + current user message`;
6. asks the inference client to load/select the LoRA;
7. calls vLLM chat completion;
8. persists user and assistant messages after successful generation.

Current inference client sequence:

```text
POST /v1/load_lora_adapter
POST /v1/chat/completions
```

Backend passes the stored S3 directory URI and its exact version/manifest hash while native vLLM
expects a local directory. GPU Working's Adapter Manager owns that boundary: it validates the
approved S3 prefix, `READY`, manifest and file checksums; materializes the complete directory
atomically; and supplies only the local absolute directory to vLLM.

Deleting a style/version is a DB soft delete plus durable, retryable cleanup of its one validated
immutable adapter version prefix. This path is separate from terminal source-object cleanup and
must never delete a durable dataset prefix.

## 8. Current Implementation Status

### 8.1 Summary

| Area | Implementation | Verification |
|---|---|---|
| Frontend UI | Implemented | Local browser flow documented as passed |
| Frontend API adapters | Implemented | Local Backend integration documented as passed |
| Backend auth/account | Implemented | Current tests pass |
| Projects/chats/messages | Implemented | Current tests pass |
| Style/version lifecycle | Implemented | Current tests pass |
| Source normalization/upload orchestration | Implemented | Current tests/fake S3 pass |
| SQS submission/outbox | Implemented | Current tests/fake SQS pass |
| Training callback/cleanup | Implemented | Current tests pass |
| vLLM HTTP client | Implemented | Contract tests/fake vLLM pass |
| Real S3/SQS integration | Not verified | Non-production AWS test required |
| GPU Working runtime | Designed only | No real GPU smoke |
| GPU Training runtime | Designed only | No real training |
| End-to-end real LoRA | Not started | No real adapter trained and served |

### 8.2 Frontend implemented

Current stack:

```text
Next.js 16
React 19
TypeScript 5
Tailwind CSS 4
```

Implemented pages and flows:

- login and registration;
- responsive `/app` workspace shell;
- project and chat creation;
- long-text composer and Markdown document panel;
- Style sidebar, versions, details and creation dialogs;
- source upload, training submission and recovery UI;
- ready-version activation;
- queued/running cancellation;
- failed-version re-upload/retry;
- Style/version soft-delete actions;
- account menu, settings dialog, profile-name update and logout;
- responsive and accessibility passes from the planned frontend PR sequence.

Runtime behavior:

- When `NEXT_PUBLIC_API_BASE_URL` is configured, API adapters call FastAPI.
- When it is absent, supported areas use local mock state.
- WeChat login is a visible placeholder and is not connected.

### 8.3 Backend implemented

Current stack:

```text
Python 3.11
FastAPI
Pydantic
SQLAlchemy async
PostgreSQL
Alembic
boto3/httpx adapters
```

Implemented areas:

- bcrypt password hashing;
- opaque HttpOnly session cookie with SHA-256 token hash in PostgreSQL;
- canonical `/user/*` routes plus retained top-level auth compatibility routes;
- account settings and profile update;
- projects, chats, message listing and generation;
- base-model catalog;
- Style creation/list/delete;
- LoRA version creation/list/activation/delete;
- model/LoRA ownership and compatibility validation;
- multipart source upload and Markdown normalization;
- source-content hash deduplication and aggregate-size enforcement;
- environment-scoped S3/SQS clients;
- idempotent training job and committed outbox;
- authenticated training status callback;
- terminal source-object cleanup with metadata retention;
- cooperative cancellation state in PostgreSQL;
- vLLM dynamic LoRA-load and chat-completion client;
- request IDs and structured API errors.

Known implementation seams:

- There is no scheduled outbox drainer; resubmitting a queued job retries an unpublished outbox.
- Cancellation is stored in PostgreSQL, but no worker-readable cancel endpoint/queue exists.
- `chats.summary_text` is read when present, but no component updates it.
- Chat-list cursor pagination is incomplete; message polling pagination exists.
- `.doc` conversion depends on an externally configured command.

### 8.4 Database and Backend CI/deployment implemented

- The initial 10-table domain schema has been extended to the current 14-table ORM/migration state
  with sessions, legacy upload staging and a training outbox.
- Four Alembic migrations exist.
- Pull-request workflow starts disposable PostgreSQL, runs migrations and pytest, and validates
  Packer syntax.
- Backend Packer files build an immutable CPU Backend AMI.
- A dev ASG refresh workflow exists for the Backend.

This snapshot does not claim that a current dev/prod Backend AMI or ASG deployment was verified.

### 8.5 GPU implementation

Not implemented:

- vLLM Working container/host runtime;
- LoRA Adapter Manager;
- S3 adapter materialization/cache;
- real multi-user LoRA request isolation;
- Dataset Builder;
- TRL/PEFT training loop;
- checkpoint/resume;
- SQS worker visibility heartbeat;
- ASG scale-in protection/lifecycle handling;
- real adapter manifests and evaluation;
- Working/Training GPU AMIs;
- GPU Terraform resources;
- GPU benchmarks and production capacity values.

GPU design and development-control documents currently live under:

```text
/Users/eric/Documents/starUp/personal_lora/gpu_ec2/ai
/Users/eric/Documents/starUp/personal_lora/gpu_ec2/routeMap
```

## 9. Verification Evidence

### 9.1 Current Backend test run

Executed on 2026-07-22:

```text
conda run -n appDev python -m pytest -q
```

Result:

```text
60 passed, 10 warnings in 4.09s
```

Warnings are Starlette/FastAPI compatibility deprecations. They are not current failures but should
be resolved during dependency maintenance.

### 9.2 Documented localhost end-to-end flow

The existing development record reports this successful flow with real Next.js, FastAPI and local
PostgreSQL:

```text
register
-> create Style
-> upload 3 sources
-> fake SQS job
-> fake failed worker callback
-> temporary source cleanup
-> explicit re-upload and same-job retry
-> fake running/succeeded callback
-> activate LoRA version
-> create Project and Chat
-> fake vLLM LoRA load and generation
-> display and persist assistant response
```

Faked in that verification:

- S3 object operations;
- SQS;
- GPU worker;
- vLLM.

The frontend development record reports lint, typecheck and production build passing on
2026-07-22. Those frontend commands were not rerun while creating this snapshot.

### 9.3 Not yet verified

- real AWS S3 upload and cleanup;
- real SQS publish/redelivery/DLQ;
- ASG scale-from-zero;
- real GPU driver/container/model startup;
- real paired-dataset creation;
- real LoRA training quality;
- real vLLM dynamic multi-LoRA serving;
- production HTTPS/cookies/CORS/network boundaries;
- capacity, latency and cost.

## 10. Work Remaining

### 10.1 Immediate P0 — GPU Working EC2

- freeze the exact Qwen repo/revision/tokenizer/chat template;
- define the adapter manifest;
- implement Adapter Manager;
- implement S3 allowlist/download/checksum/atomic cache;
- start pinned vLLM with LoRA enabled;
- verify one and then multiple adapters on a real GPU;
- build Working AMI and private ALB/ASG/Terraform;
- benchmark before choosing capacity values.

### 10.2 Immediate P0 — GPU Training EC2

- decide how neutral-input → user-style-output pairs are produced;
- define and retain `processed.jsonl` plus its manifest;
- implement Dataset Builder;
- implement the TRL/PEFT QLoRA candidate profile;
- implement the idempotent SQS worker;
- implement visibility heartbeat and DLQ behavior;
- implement checkpoint/resume;
- implement worker-visible cancellation;
- implement ASG scale-in protection and lifecycle hook;
- publish and evaluate an adapter that Working vLLM can load.

### 10.3 Immediate P0 — Real AWS integration

- test Backend multipart upload against a non-production S3 bucket;
- submit one non-production SQS job;
- validate IAM/KMS/prefix permissions;
- validate callback reachability and authentication;
- validate terminal source cleanup;
- prove scale-from-zero and safe scale-in.

### 10.4 P1 — Reliability and operations

- automatic outbox draining;
- structured request/job/provider latency logs;
- CloudWatch dashboards and alarms;
- rate limits and quotas;
- error classification and retry budgets;
- secret rotation;
- incident/runbook documentation;
- one-time migration runner for rolling Backend releases;
- move the legacy Backend AWS workflow from long-lived credentials toward OIDC/short-lived access.

### 10.5 P2 — Product completeness

- password reset;
- WeChat OAuth;
- logout-all-devices;
- long-chat summary update job;
- chat cursor pagination if product volume requires it;
- billing/plan enforcement;
- LoRA quality evaluation and version comparison;
- account deletion, data export and retention workflows.

## 11. Recommended Delivery Order

```text
Phase 0: Freeze shared model, dataset, adapter and callback contracts
Phase 1: Working Adapter Manager local tests
Phase 2: Training Dataset Builder and tiny deterministic fixture
Phase 3: One real GPU training run and vLLM adapter-load smoke
Phase 4: SQS/ASG/Terraform/Packer integration in non-production AWS
Phase 5: Real browser -> Backend -> training -> activation -> generation
Phase 6: Failure drills, observability, security hardening and benchmark
Phase 7: Production rollout
```

Working and Training can be developed in parallel after Phase 0. Their first shared acceptance
point is a real Training artifact successfully loaded by Working.

## 12. Technical MVP Completion Definition

The technical MVP is not complete until one non-production end-to-end run proves:

1. A real user registers and creates a Style.
2. At least three allowed sources reach real S3 through Backend.
3. Backend publishes the job to real SQS.
4. Training ASG scales from zero.
5. Worker produces and retains a paired dataset.
6. Worker trains, evaluates and atomically publishes a LoRA.
7. Backend receives terminal success and activates the version.
8. Working vLLM loads the artifact through Adapter Manager.
9. A Chat generates with that exact LoRA.
10. Ownership isolation, logs and source cleanup are correct.
11. Failure/retry/cancel paths do not duplicate jobs or delete the durable paired dataset.

Until this succeeds, the system is a connected Web/backend MVP with simulated GPU dependencies,
not a complete personalized-LoRA product.

## 13. Main Risks and Decision Gates

| Risk | Current mitigation or required decision |
|---|---|
| Markdown does not directly create style pairs | Define Dataset Builder and pair-generation policy |
| LoRA/base mismatch | Immutable shared model and artifact manifests |
| vLLM needs local adapter paths | Adapter Manager materializes validated S3 artifacts |
| Duplicate SQS delivery | `jobId` idempotency, canonical prefixes and commit marker |
| Training interrupted by scale-in | protection, heartbeat, checkpoint and lifecycle hook |
| Cancel only changes DB | add worker-visible cancel control |
| User data leakage | private networking, least privilege and no content logs |
| Capacity/cost unknown | benchmark selected model/hardware; do not estimate |
| Terraform/workflow drift | Terraform becomes sole GPU Launch Template/ASG owner |
| Documentation becomes stale | update this file only after verified project-level milestones |

## 14. Source-of-Truth Order

When sources conflict:

1. Actual current code and executed tests.
2. `ai/invariants.md` and other hard repository rules.
3. Database migrations and current API schemas.
4. Accepted Working/Training design documents.
5. Current service development records.
6. This background snapshot.
7. Historical PR plans and early proposals.

This file summarizes the system; it does not replace API schemas, migrations, design docs or
development logs.

## 15. Maintenance Rule

Update this background when:

- an end-to-end phase becomes genuinely verified;
- a major component moves from designed to implemented or deployed;
- the product's core workflow or invariant changes;
- a new repository/service becomes part of the system;
- the next major delivery phase changes.

Do not update it for every commit. Branch/PR/test details belong in the relevant development record;
only verified project-level status should be promoted here.

## 16. Primary References

Backend:

```text
ai/invariants.md
ai/backend-context.md
routeMap/dev4_5_todolist.md
routeMap/structure_aws_update_PR.md
routeMap/DATABASE_SCHEMA.md
routeMap/AMI_ASG_DEPLOYMENT.md
```

Frontend:

```text
/Users/eric/Documents/starUp/personal_lora/webPage/routeMap/login&Register.md
/Users/eric/Documents/starUp/personal_lora/webPage/routeMap/main-page.md
/Users/eric/Documents/starUp/personal_lora/webPage/routeMap/mainPage-prs.md
/Users/eric/Documents/starUp/personal_lora/webPage/routeMap/StylePageDesign.md
/Users/eric/Documents/starUp/personal_lora/webPage/routeMap/StylePage-Pr.md
/Users/eric/Documents/starUp/personal_lora/webPage/routeMap/setting.md
/Users/eric/Documents/starUp/personal_lora/webPage/routeMap/settingPage-prs.md
/Users/eric/Documents/starUp/personal_lora/webPage/routeMap/tech-stack-selection.md
```

GPU:

```text
/Users/eric/Documents/starUp/personal_lora/gpu_ec2/ai/BASE_SETTINGS.md
/Users/eric/Documents/starUp/personal_lora/gpu_ec2/ai/LIMITS.md
/Users/eric/Documents/starUp/personal_lora/gpu_ec2/routeMap/GPU_WORKING_EC2_DESIGN.md
/Users/eric/Documents/starUp/personal_lora/gpu_ec2/routeMap/GPU_TRAINING_EC2_DESIGN.md
/Users/eric/Documents/starUp/personal_lora/gpu_ec2/routeMap/GPU_WORKING_EC2_DEV_DOC.md
/Users/eric/Documents/starUp/personal_lora/gpu_ec2/routeMap/GPU_TRAINING_EC2_DEV_DOC.md
```
