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
