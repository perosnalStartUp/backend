"""Compose the versioned HTTP API and document its external service boundaries.

``create_app`` mounts this router at ``Settings.api_v1_prefix`` (``/api/v1`` by
default).  The route groups point to these backend capabilities:

* ``/login``, ``/register``, ``/logout`` and ``/user/*`` use PostgreSQL-backed
  users and sessions.  The duplicate top-level and ``/user`` auth paths are
  intentional compatibility routes.
* ``/projects``, ``/chats`` and ``/chats/{chat_id}/*`` use PostgreSQL for
  workspace history; generation additionally calls the configured vLLM host.
* ``/source/upload`` accepts multipart files at the backend, converts them to
  Markdown, and writes the content to S3.  Browser code never receives AWS
  credentials or a presigned upload URL.
* ``/styles/*/training-jobs`` persists a job/outbox record and publishes the
  worker contract to SQS.  ``/internal/training-jobs/*/status`` is the
  token-authenticated callback used by the GPU worker.

Current integration seams are documented next to their services: worker-side
cancellation transport, GPU-visible LoRA path materialization, legacy ``.doc``
conversion, chat cursor pagination, and automatic summary maintenance.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import chats, health, messages, projects, source_uploads, styles, user

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(user.router)
api_router.include_router(projects.router)
api_router.include_router(chats.router)
api_router.include_router(messages.router)
api_router.include_router(styles.router)
api_router.include_router(source_uploads.router)
