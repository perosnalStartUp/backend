"""FastAPI dependency wiring for database and external resource clients.

Each request receives one SQLAlchemy ``AsyncSession``.  AWS and vLLM clients
read their endpoint/credential configuration from ``Settings``; credentials
stay in the backend process and are never returned by an API.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.models.core import Profile
from app.db.session import get_db_session
from app.services.account_service import AccountService
from app.services.auth_service import AuthService
from app.services.aws_clients import Boto3S3StorageClient, Boto3SqsTrainingQueueClient
from app.services.source_upload_service import SourceUploadService
from app.services.style_service import StyleService
from app.services.training_service import TrainingService
from app.services.vllm_client import HttpVllmClient
from app.services.workspace_service import WorkspaceService


def get_auth_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    """Build authentication over PostgreSQL user and hashed-session records."""
    return AuthService(db, settings)


def get_workspace_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WorkspaceService:
    """Build workspace CRUD plus the HTTP adapter for the configured vLLM host."""
    return WorkspaceService(db, settings, HttpVllmClient(settings))


def get_account_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AccountService:
    """Build account/profile operations backed only by PostgreSQL."""
    return AccountService(db)


def get_style_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> StyleService:
    """Build style/version operations plus durable adapter-prefix cleanup."""
    return StyleService(db, settings, Boto3S3StorageClient(settings))


def get_source_upload_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SourceUploadService:
    """Build backend-owned multipart-to-S3 upload handling plus DB metadata."""
    return SourceUploadService(db, settings, Boto3S3StorageClient(settings))


def get_training_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TrainingService:
    """Build training orchestration over PostgreSQL, SQS, and S3 cleanup."""
    return TrainingService(
        db,
        settings,
        queue=Boto3SqsTrainingQueueClient(settings),
        storage=Boto3S3StorageClient(settings),
    )


async def get_current_user(
    request: Request,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Profile:
    """Resolve the opaque session cookie through the shared PostgreSQL session table."""
    session_token = request.cookies.get(settings.session_cookie_name)
    if session_token is None:
        raise AppError(
            "UNAUTHORIZED",
            "Authentication required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return await auth_service.get_authenticated_user(token=session_token)
