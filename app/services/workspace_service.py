from __future__ import annotations

from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.errors import AppError
from app.db.models.core import Chat, Message, Workspace
from app.repositories.chats import ChatRepository, LoraRepository, ModelRepository
from app.repositories.messages import MessageRepository
from app.repositories.workspaces import WorkspaceRepository


class WorkspaceService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.workspaces = WorkspaceRepository(db)
        self.chats = ChatRepository(db)
        self.messages = MessageRepository(db)
        self.models = ModelRepository(db)
        self.loras = LoraRepository(db)

    async def list_projects(self, *, user_id: UUID) -> list[Workspace]:
        return await self.workspaces.list_by_user(user_id)

    async def create_project(
        self,
        *,
        user_id: UUID,
        name: str,
        description: str | None,
    ) -> Workspace:
        normalized_name = self._require_nonblank(name, field_name="name")
        normalized_description = self._normalize_optional_text(description)
        try:
            workspace = await self.workspaces.create(
                user_id=user_id,
                name=normalized_name,
                description=normalized_description,
            )
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise AppError(
                "WORKSPACE_ALREADY_EXISTS",
                "A project with this name already exists.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        return workspace

    async def list_chats(
        self,
        *,
        user_id: UUID,
        project_id: UUID | None,
        limit: int,
    ) -> list[Chat]:
        if project_id is not None:
            await self._get_owned_workspace(user_id=user_id, workspace_id=project_id)
        return await self.chats.list_by_user(
            user_id=user_id,
            workspace_id=project_id,
            limit=limit,
        )

    async def create_chat(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        title: str,
        model_id: UUID,
        lora_id: UUID,
    ) -> Chat:
        normalized_title = self._require_nonblank(title, field_name="title")
        await self._get_owned_workspace(user_id=user_id, workspace_id=project_id)
        model = await self.models.get_active_by_id(model_id)
        if model is None:
            raise AppError(
                "MODEL_NOT_AVAILABLE",
                "Model is not available.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        lora = await self.loras.get_owned_by_id(lora_id=lora_id, user_id=user_id)
        if lora is None:
            raise AppError(
                "LORA_NOT_FOUND",
                "LoRA was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if lora.lora_status != "succeeded":
            raise AppError(
                "LORA_NOT_READY",
                "LoRA is not ready for chat generation.",
                status_code=status.HTTP_409_CONFLICT,
            )
        if lora.base_model_id != model.id:
            raise AppError(
                "MODEL_LORA_MISMATCH",
                "LoRA base model does not match the selected model.",
                status_code=status.HTTP_409_CONFLICT,
            )

        chat = await self.chats.create(
            user_id=user_id,
            workspace_id=project_id,
            title=normalized_title,
            model_id=model_id,
            lora_id=lora_id,
        )
        await self.db.commit()
        return chat

    async def list_messages(
        self,
        *,
        user_id: UUID,
        chat_id: UUID,
        after_sequence: int | None,
        limit: int,
    ) -> list[Message]:
        # Message history is always scoped through an owned chat to avoid leaking chat existence.
        await self._get_owned_chat(user_id=user_id, chat_id=chat_id)
        return await self.messages.list_by_chat(
            chat_id=chat_id,
            after_sequence=after_sequence,
            limit=limit,
        )

    async def generate_chat_response(
        self,
        *,
        user_id: UUID,
        chat_id: UUID,
        content: str,
    ) -> Message:
        # TODO(generate): persist the user turn, call vLLM with recent messages and LoRA,
        # then persist the assistant turn in one consistent chat-turn workflow.
        self._require_nonblank(content, field_name="content")
        await self._get_owned_chat(user_id=user_id, chat_id=chat_id)
        raise AppError(
            "GENERATION_NOT_IMPLEMENTED",
            "Chat generation is reserved but not implemented yet.",
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            details={
                "todo": [
                    "load chat.model_id, chat.lora_id, and recent messages",
                    "append the user message with the next sequence_number",
                    "call the configured vLLM API with timeout/error handling",
                    "append the assistant response to messages.content",
                    "optionally update chats.summary_text for memory compaction",
                ],
            },
        )

    async def _get_owned_workspace(self, *, user_id: UUID, workspace_id: UUID) -> Workspace:
        workspace = await self.workspaces.get_by_id_for_user(
            workspace_id=workspace_id,
            user_id=user_id,
        )
        if workspace is None:
            raise AppError(
                "WORKSPACE_NOT_FOUND",
                "Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return workspace

    async def _get_owned_chat(self, *, user_id: UUID, chat_id: UUID) -> Chat:
        chat = await self.chats.get_by_id_for_user(chat_id=chat_id, user_id=user_id)
        if chat is None:
            raise AppError(
                "CHAT_NOT_FOUND",
                "Chat was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return chat

    @staticmethod
    def _require_nonblank(value: str, *, field_name: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise AppError(
                "VALIDATION_ERROR",
                f"{field_name} must not be blank.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return normalized

    @staticmethod
    def _normalize_optional_text(value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None
