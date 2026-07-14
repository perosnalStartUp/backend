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
from app.services.workspace_service import WorkspaceService


def get_auth_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    return AuthService(db, settings)


def get_workspace_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> WorkspaceService:
    return WorkspaceService(db)


def get_account_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AccountService:
    return AccountService(db)


def get_style_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> StyleService:
    return StyleService(db)


def get_source_upload_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SourceUploadService:
    return SourceUploadService(db, settings, Boto3S3StorageClient(settings))


def get_training_service(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TrainingService:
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
    session_token = request.cookies.get(settings.session_cookie_name)
    if session_token is None:
        raise AppError(
            "UNAUTHORIZED",
            "Authentication required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return await auth_service.get_authenticated_user(token=session_token)
