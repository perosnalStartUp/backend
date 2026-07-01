from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from starlette import status

from app.api.deps import get_current_user, get_workspace_service
from app.core.errors import AppError
from app.db.models.core import Chat, Message, Profile, Workspace
from app.main import app

USER_ID = uuid4()
PROJECT_ID = uuid4()
MODEL_ID = uuid4()
LORA_ID = uuid4()
CHAT_ID = uuid4()
NOW = datetime(2026, 7, 1, 16, 0, tzinfo=UTC)


@dataclass
class FakeWorkspaceService:
    created_project_payload: dict[str, object] | None = None
    list_chats_payload: dict[str, object] | None = None
    created_chat_payload: dict[str, object] | None = None
    list_messages_payload: dict[str, object] | None = None
    generate_payload: dict[str, object] | None = None
    projects: list[Workspace] = field(default_factory=list)
    chats: list[Chat] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)

    async def list_projects(self, *, user_id: UUID) -> list[Workspace]:
        assert user_id == USER_ID
        return self.projects

    async def create_project(
        self,
        *,
        user_id: UUID,
        name: str,
        description: str | None,
    ) -> Workspace:
        self.created_project_payload = {
            "user_id": user_id,
            "name": name,
            "description": description,
        }
        return make_workspace(name=name, description=description)

    async def list_chats(
        self,
        *,
        user_id: UUID,
        project_id: UUID | None,
        limit: int,
    ) -> list[Chat]:
        self.list_chats_payload = {
            "user_id": user_id,
            "project_id": project_id,
            "limit": limit,
        }
        return self.chats

    async def create_chat(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        title: str,
        model_id: UUID,
        lora_id: UUID,
    ) -> Chat:
        self.created_chat_payload = {
            "user_id": user_id,
            "project_id": project_id,
            "title": title,
            "model_id": model_id,
            "lora_id": lora_id,
        }
        return make_chat(title=title)

    async def list_messages(
        self,
        *,
        user_id: UUID,
        chat_id: UUID,
        after_sequence: int | None,
        limit: int,
    ) -> list[Message]:
        self.list_messages_payload = {
            "user_id": user_id,
            "chat_id": chat_id,
            "after_sequence": after_sequence,
            "limit": limit,
        }
        return self.messages

    async def generate_chat_response(
        self,
        *,
        user_id: UUID,
        chat_id: UUID,
        content: str,
    ) -> Message:
        self.generate_payload = {
            "user_id": user_id,
            "chat_id": chat_id,
            "content": content,
        }
        raise AppError(
            "GENERATION_NOT_IMPLEMENTED",
            "Chat generation is reserved but not implemented yet.",
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
        )


def make_workspace(
    *,
    name: str = "Launch writing",
    description: str | None = "Launch copy",
) -> Workspace:
    return Workspace(
        id=PROJECT_ID,
        user_id=USER_ID,
        workspace_name=name,
        description=description,
        created_at=NOW,
        updated_at=NOW,
    )


def make_chat(*, title: str = "Newsletter draft") -> Chat:
    return Chat(
        id=CHAT_ID,
        user_id=USER_ID,
        workspace_id=PROJECT_ID,
        title=title,
        model_id=MODEL_ID,
        lora_id=LORA_ID,
        created_at=NOW,
        updated_at=NOW,
    )


def make_message(
    *,
    message_id: int = 1,
    sequence_number: int = 1,
    role: str = "user",
    content: str = "Draft this launch email.",
) -> Message:
    return Message(
        id=message_id,
        chat_id=CHAT_ID,
        sequence_number=sequence_number,
        role=role,
        content=content,
        token_count=None,
        created_at=NOW,
    )


async def fake_current_user() -> Profile:
    return Profile(id=USER_ID, email="user@example.com")


def override_dependencies(fake_service: FakeWorkspaceService) -> None:
    app.dependency_overrides[get_current_user] = fake_current_user
    app.dependency_overrides[get_workspace_service] = lambda: fake_service


def clear_overrides() -> None:
    app.dependency_overrides.clear()


def test_list_projects_returns_current_user_projects() -> None:
    fake_service = FakeWorkspaceService(projects=[make_workspace()])
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.get("/api/v1/projects")

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"] == [
        {
            "id": str(PROJECT_ID),
            "name": "Launch writing",
            "description": "Launch copy",
            "createdAt": "2026-07-01T16:00:00Z",
            "updatedAt": "2026-07-01T16:00:00Z",
        },
    ]


def test_create_project_delegates_to_workspace_service() -> None:
    fake_service = FakeWorkspaceService()
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/projects",
        json={"name": "Launch writing", "description": "Launch copy"},
    )

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"]["name"] == "Launch writing"
    assert fake_service.created_project_payload == {
        "user_id": USER_ID,
        "name": "Launch writing",
        "description": "Launch copy",
    }


def test_list_chats_supports_project_filter() -> None:
    fake_service = FakeWorkspaceService(chats=[make_chat()])
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.get(f"/api/v1/chats?projectId={PROJECT_ID}&limit=20")

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"][0]["projectId"] == str(PROJECT_ID)
    assert response.json()["data"][0]["title"] == "Newsletter draft"
    assert response.json()["pageInfo"] == {"nextCursor": None}
    assert fake_service.list_chats_payload == {
        "user_id": USER_ID,
        "project_id": PROJECT_ID,
        "limit": 20,
    }


def test_create_chat_delegates_to_workspace_service() -> None:
    fake_service = FakeWorkspaceService()
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/chats",
        json={
            "projectId": str(PROJECT_ID),
            "title": "Newsletter draft",
            "modelId": str(MODEL_ID),
            "loraId": str(LORA_ID),
        },
    )

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["data"]["id"] == str(CHAT_ID)
    assert fake_service.created_chat_payload == {
        "user_id": USER_ID,
        "project_id": PROJECT_ID,
        "title": "Newsletter draft",
        "model_id": MODEL_ID,
        "lora_id": LORA_ID,
    }


def test_list_messages_supports_after_sequence() -> None:
    fake_service = FakeWorkspaceService(
        messages=[
            make_message(message_id=2, sequence_number=2, role="assistant", content="Draft body"),
        ],
    )
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.get(f"/api/v1/chats/{CHAT_ID}/messages?afterSequence=1&limit=10")

    clear_overrides()
    assert response.status_code == 200
    assert response.json() == {
        "data": [
            {
                "id": "2",
                "chatId": str(CHAT_ID),
                "sequenceNumber": 2,
                "role": "assistant",
                "content": "Draft body",
                "tokenCount": None,
                "createdAt": "2026-07-01T16:00:00Z",
            },
        ],
        "nextAfterSequence": 2,
    }
    assert fake_service.list_messages_payload == {
        "user_id": USER_ID,
        "chat_id": CHAT_ID,
        "after_sequence": 1,
        "limit": 10,
    }


def test_list_messages_requires_auth() -> None:
    clear_overrides()
    client = TestClient(app)

    response = client.get(f"/api/v1/chats/{CHAT_ID}/messages")

    assert response.status_code == 401


def test_list_messages_rejects_invalid_polling_params() -> None:
    fake_service = FakeWorkspaceService()
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.get(f"/api/v1/chats/{CHAT_ID}/messages?afterSequence=-1&limit=101")

    clear_overrides()
    assert response.status_code == 422
    assert fake_service.list_messages_payload is None


def test_generate_route_is_reserved_for_vllm_flow() -> None:
    fake_service = FakeWorkspaceService()
    override_dependencies(fake_service)
    client = TestClient(app)

    response = client.post(
        f"/api/v1/chats/{CHAT_ID}/generate",
        json={"content": "Write a launch email."},
    )

    clear_overrides()
    assert response.status_code == 501
    assert response.json()["error"]["code"] == "GENERATION_NOT_IMPLEMENTED"
    assert fake_service.generate_payload == {
        "user_id": USER_ID,
        "chat_id": CHAT_ID,
        "content": "Write a launch email.",
    }


def test_generate_requires_auth() -> None:
    clear_overrides()
    client = TestClient(app)

    response = client.post(
        f"/api/v1/chats/{CHAT_ID}/generate",
        json={"content": "Write a launch email."},
    )

    assert response.status_code == 401
