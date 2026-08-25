from __future__ import annotations

from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import Settings
from app.core.errors import AppError
from app.db.models.core import Chat, Message, Workspace
from app.repositories.chats import ChatRepository, LoraRepository, ModelRepository
from app.repositories.messages import MessageRepository
from app.repositories.workspaces import WorkspaceRepository
from app.services.vllm_client import InferenceClient


class WorkspaceService:
    """Persist workspace/chat state and bridge generation to an inference client.

    PostgreSQL stores projects, chats, and ordered message history.  Generation
    uses ``chats.summary_text`` when present plus a configured recent-message
    window, then calls the injected vLLM adapter and commits a user/assistant
    pair in one transaction.

    Integration note: no component currently writes ``summary_text``.  When
    long conversations require compaction, add a configurable summarization job
    that updates that column and records the message sequence it covers.
    """

    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        inference: InferenceClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.inference = inference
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
        """Generate with the selected base model/LoRA and persist the successful pair."""
        normalized_content = self._require_nonblank(content, field_name="content")
        chat = await self._lock_owned_chat(user_id=user_id, chat_id=chat_id)
        model = await self.models.get_active_by_id(chat.model_id)
        if model is None:
            raise AppError(
                "MODEL_NOT_AVAILABLE",
                "Chat model is not available.",
                status_code=status.HTTP_409_CONFLICT,
            )
        lora = await self.loras.get_owned_by_id(lora_id=chat.lora_id, user_id=user_id)
        if lora is None:
            raise AppError(
                "LORA_NOT_FOUND",
                "Chat LoRA was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if (
            lora.lora_status != "succeeded"
            or not lora.save_path
            or not lora.artifact_version
            or not lora.artifact_sha256
        ):
            raise AppError(
                "LORA_NOT_READY",
                "Chat LoRA is not ready for generation.",
                status_code=status.HTTP_409_CONFLICT,
            )
        if lora.base_model_id != model.id:
            raise AppError(
                "MODEL_LORA_MISMATCH",
                "Chat model does not match the selected LoRA base model.",
                status_code=status.HTTP_409_CONFLICT,
            )
        if self.inference is None:
            raise AppError(
                "VLLM_NOT_CONFIGURED",
                "The vLLM inference client is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        recent_messages = await self.messages.list_recent(
            chat_id=chat.id,
            limit=self.settings.generation_recent_message_limit,
        )
        inference_messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    "You are the live writing assistant for this chat. Follow the loaded LoRA "
                    "adapter's writing style and answer the user's request directly."
                ),
            },
        ]
        if chat.summary_text:
            inference_messages.append(
                {
                    "role": "system",
                    "content": f"Conversation summary:\n{chat.summary_text}",
                },
            )
        inference_messages.extend(
            {"role": message.role, "content": message.content}
            for message in recent_messages
            if message.role in {"user", "assistant", "system"}
        )
        inference_messages.append({"role": "user", "content": normalized_content})

        try:
            runtime_name = f"lora-{lora.id}-{lora.artifact_sha256[:12]}"
            result = await self.inference.generate(
                base_model=model.provider_model_id or model.model_name,
                lora_name=runtime_name,
                lora_path=lora.save_path,
                lora_id=str(lora.id),
                artifact_version=lora.artifact_version,
                artifact_sha256=lora.artifact_sha256,
                messages=inference_messages,
            )
            next_sequence = await self.messages.next_sequence_number(chat_id=chat.id)
            await self.messages.create(
                chat_id=chat.id,
                sequence_number=next_sequence,
                role="user",
                content=normalized_content,
            )
            assistant = await self.messages.create(
                chat_id=chat.id,
                sequence_number=next_sequence + 1,
                role="assistant",
                content=result.content,
                token_count=result.completion_tokens,
            )
            await self.messages.touch_chat(chat_id=chat.id)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise
        return assistant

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

    async def _lock_owned_chat(self, *, user_id: UUID, chat_id: UUID) -> Chat:
        chat = await self.chats.lock_by_id_for_user(chat_id=chat_id, user_id=user_id)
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
