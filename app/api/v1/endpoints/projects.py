from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user, get_workspace_service
from app.db.models.core import Profile, Workspace
from app.schemas.workspace import (
    CreateProjectRequest,
    ProjectListResponse,
    ProjectRead,
    ProjectResponse,
)
from app.services.workspace_service import WorkspaceService

router = APIRouter(tags=["projects"])


def to_project_read(workspace: Workspace) -> ProjectRead:
    return ProjectRead(
        id=workspace.id,
        name=workspace.workspace_name,
        description=workspace.description,
        createdAt=workspace.created_at,
        updatedAt=workspace.updated_at,
    )


@router.get("/projects", response_model=ProjectListResponse)
async def list_projects(
    current_user: Annotated[Profile, Depends(get_current_user)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
) -> ProjectListResponse:
    projects = await workspace_service.list_projects(user_id=current_user.id)
    return ProjectListResponse(data=[to_project_read(project) for project in projects])


@router.post("/projects", response_model=ProjectResponse)
async def create_project(
    payload: CreateProjectRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    workspace_service: Annotated[WorkspaceService, Depends(get_workspace_service)],
) -> ProjectResponse:
    project = await workspace_service.create_project(
        user_id=current_user.id,
        name=payload.name,
        description=payload.description,
    )
    return ProjectResponse(data=to_project_read(project))
