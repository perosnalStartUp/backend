# Backend Context

> Business-logic and API layer for the personalized AI content product.
> Sits between the **frontend** (Next.js) and the **GPU/inference** service.
> Owns generation orchestration, job coordination, and any server-side secrets.

## Stack `[ASSUMPTION]`

- **Language**: Python `[ASSUMPTION — defaulting to Python; switch to Node/TS if you want one language across front+back]`
- **Framework**: FastAPI `[ASSUMPTION]`
- **DB / Auth / Storage**: Supabase (Postgres) — shared with frontend
- **DB migrations**: Alembic migrations are versioned in git and applied during deployment
- **Inference**: calls the GPU repo's vLLM server over HTTP (OpenAI-compatible API)
- **Package mgmt**: `uv` or `pip` + `venv` `[ASSUMPTION]`

> If any of the above is wrong, correct it here first — every session reads this file.

## Responsibilities (what this repo owns)

- **Generation orchestration**: receive a request from the frontend, look up which per-user
  LoRA adapter to use, call the vLLM server with that adapter, post-process, return result.
- **Training/job coordination**: kick off LoRA training jobs on the GPU server, track status,
  handle the "base-model upgrade → retrain from paired dataset" flow.
- **Training prompt packaging/upload**: render the base-model-specific training prompt/dataset
  package and upload it to the GPU service before starting training.
- **Chat agent orchestration**: each chat has its own runtime agent prompt, memory policy, model,
  style profile, and style version; the selected chat base model must match the style version's
  training base model.
- **Server-side secrets**: the Supabase **service-role key** lives here, never in the frontend.
- **Data ownership**: the per-user **paired dataset** (neutral → user-voice samples) is the
  durable asset. Persist and protect it — adapters are disposable, datasets are not.

## Suggested layout `[ASSUMPTION]`

```text
app/
  main.py            FastAPI entrypoint
  api/               Route handlers (generation, training, user, health)
  core/              Config, settings, env validation
  services/
    inference.py     Client for the GPU vLLM server (adapter selection, requests)
    training.py      LoRA job orchestration against the GPU server
    supabase.py      Server-side Supabase client (service-role)
  models/            Pydantic request/response schemas
  data/              Paired-dataset access + persistence helpers
tests/
```

## Architecture rules

- **Separation of concerns**: the *offline data-synthesis pipeline* and the *live inference
  chain* are different worlds. Strong closed-source APIs (e.g. GPT) may be used **offline** to
  synthesize paired training data, then must be **fully removed from the live inference path**.
  Do not let a closed API leak into runtime generation.
- The live inference chain is: backend → self-hosted vLLM (base model + per-user LoRA). Nothing
  else in the hot path.
- **Per-user LoRA, not full fine-tune**: each user gets a LoRA adapter trained on a few hundred
  paired samples. Full fine-tuning a 7B from one person's corpus is infeasible — don't propose it.
- **Don't add a post-processing "style rewriter" model.** A secondary small model that rewrites
  output reintroduces the exact homogenization problem the product exists to solve.
- vLLM serves one base model and **hot-swaps LoRA adapters per request** (multi-LoRA). The
  backend's job is to pass the right adapter id, not to spin up a model per user.
- Runtime generation is an agent-style chat orchestration step: build the chat-specific system /
  developer prompt, attach memory, select the matching base model + LoRA adapter, then call vLLM.
- Never attach a style version trained for one base model to a chat using another base model.

## Environment variables `[ASSUMPTION]`

```bash
SUPABASE_URL=
SUPABASE_SERVICE_ROLE_KEY=     # server-side ONLY — never ships to frontend
DATABASE_URL=                  # PostgreSQL URL for Alembic/SQLAlchemy migrations
VLLM_BASE_URL=                 # URL of the GPU vLLM server
VLLM_API_KEY=                  # if the inference server is auth-gated
```

- The service-role key is secret. Never log it, never return it, never expose it to a client.
- Keep dev/preview/prod pointing at the correct Supabase + GPU endpoints — never cross prod
  with a dev model server.

## Commands `[ASSUMPTION]`

```bash
conda run -n appDev uvicorn app.main:app --reload           # local dev
conda run -n appDev scripts/new_migration.sh "message"      # create migration
conda run -n appDev scripts/migrate.sh                      # apply migrations
conda run -n appDev python -m pytest                        # tests
conda run -n appDev ruff check .                            # lint  [ASSUMPTION]
conda run -n appDev mypy app                                # typecheck  [ASSUMPTION]
```

Local development and testing are standardized on the `appDev` Conda environment.
Do not use system Python or ad hoc virtualenvs for local backend work unless an explicit task says
to do so.

## Database migration rule

Schema changes must go through Alembic. Local development should generate a migration under
`alembic/versions/` and commit it with the ORM model change. Deployment must run
`alembic upgrade head` against the EC2/cloud database before restarting the backend service.
Do not manually edit production schema outside migrations.

The current database design source is `routeMap/DATABASE_SCHEMA.md`; implemented ORM models live
in `app/db/models/core.py`.

## Key operational risk (carry this context)

Base-model upgrades periodically **invalidate existing per-user LoRAs** (adapters are
base-model-specific). Mitigation, already decided: **retain each user's paired dataset as the
durable asset**, so a new base only needs retraining compute, not new data collection. Any code
touching adapters/datasets should respect this — never treat the adapter as the source of truth.

## What this repo does NOT do

- No UI. That's the frontend repo.
- No model weights, no GPU code, no vLLM server process, no training loop internals — it
  *calls* the GPU repo, it doesn't *contain* it.

## `[ASSUMPTION]` summary — confirm or correct

1. Language/framework = Python + FastAPI.
2. Supabase = Auth + DB + Storage; backend holds the service-role key and orchestrates generation.
3. Frontend talks to Supabase directly for auth + light data; backend handles generation/training.
4. Inference reached via HTTP to the GPU repo's vLLM (OpenAI-compatible) server.
