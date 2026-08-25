from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Coroutine, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar
from uuid import UUID, uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_workspace_service
from app.core.config import Settings
from app.db.models.core import Profile
from app.db.session import get_sessionmaker
from app.main import app
from app.services.vllm_client import VllmGenerationResult
from app.services.workspace_service import WorkspaceService

T = TypeVar("T")


def get_database_url() -> str | None:
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    env_path = Path(".env")
    if not env_path.exists():
        return None
    for line in env_path.read_text().splitlines():
        if line.startswith("DATABASE_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def async_run(coroutine: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coroutine)


async def fetchval(query: str, *args: object) -> object:
    database_url = get_database_url()
    if database_url is None:
        pytest.skip("DATABASE_URL is not configured")
    conn = await asyncpg.connect(database_url.replace("+asyncpg", ""))
    try:
        return await conn.fetchval(query, *args)
    finally:
        await conn.close()


async def execute(query: str, *args: object) -> None:
    database_url = get_database_url()
    if database_url is None:
        pytest.skip("DATABASE_URL is not configured")
    conn = await asyncpg.connect(database_url.replace("+asyncpg", ""))
    try:
        await conn.execute(query, *args)
    finally:
        await conn.close()


@pytest.fixture
def db_ids() -> Iterator[dict[str, UUID]]:
    ids = {
        "user_id": uuid4(),
        "model_id": uuid4(),
        "set_id": uuid4(),
        "lora_id": uuid4(),
    }
    unique = ids["user_id"].hex
    async_run(
        execute(
            """
            insert into user_profiles (id, email, name)
            values ($1, $2, $3)
            """,
            ids["user_id"],
            f"workspace-chat-{unique}@example.com",
            "Workspace Chat Test",
        ),
    )
    async_run(
        execute(
            """
            insert into models (id, model_name, provider_model_id, model_status)
            values ($1, $2, $3, 'active')
            """,
            ids["model_id"],
            f"test-model-{unique}",
            f"provider-model-{unique}",
        ),
    )
    async_run(
        execute(
            """
            insert into voice_lora_sets (id, user_id, set_name)
            values ($1, $2, $3)
            """,
            ids["set_id"],
            ids["user_id"],
            f"test-set-{unique}",
        ),
    )
    async_run(
        execute(
            """
            insert into loras (
                id,
                set_id,
                base_model_id,
                version,
                lora_name,
                display_version,
                lora_status,
                save_path,
                artifact_version,
                artifact_sha256
            )
            values ($1, $2, $3, 1, $4, $4, 'succeeded', $5, 'v1', $6)
            """,
            ids["lora_id"],
            ids["set_id"],
            ids["model_id"],
            f"test-lora-{unique}",
            f"s3://test/adapters/{ids['user_id']}/{ids['lora_id']}/v1/",
            "a" * 64,
        ),
    )
    try:
        yield ids
    finally:
        async_run(execute("delete from chats where user_id = $1", ids["user_id"]))
        async_run(execute("delete from workspaces where user_id = $1", ids["user_id"]))
        async_run(execute("delete from loras where id = $1", ids["lora_id"]))
        async_run(execute("delete from voice_lora_sets where id = $1", ids["set_id"]))
        async_run(execute("delete from models where id = $1", ids["model_id"]))
        async_run(execute("delete from user_profiles where id = $1", ids["user_id"]))


@dataclass
class FakeInferenceClient:
    requests: list[dict[str, object]] = field(default_factory=list)

    async def generate(
        self,
        *,
        base_model: str,
        lora_name: str,
        lora_path: str,
        lora_id: str,
        artifact_version: str,
        artifact_sha256: str,
        messages: list[dict[str, str]],
    ) -> VllmGenerationResult:
        self.requests.append(
            {
                "base_model": base_model,
                "lora_name": lora_name,
                "lora_path": lora_path,
                "lora_id": lora_id,
                "artifact_version": artifact_version,
                "artifact_sha256": artifact_sha256,
                "messages": messages,
            },
        )
        return VllmGenerationResult(content="A warmer launch email.", completion_tokens=5)


def override_current_user(user_id: UUID) -> FakeInferenceClient:
    async def fake_current_user() -> Profile:
        return Profile(id=user_id, email=f"{user_id.hex}@example.com")

    inference = FakeInferenceClient()

    async def workspace_service_override() -> AsyncIterator[WorkspaceService]:
        sessionmaker = get_sessionmaker()
        async with sessionmaker() as session:
            yield WorkspaceService(session, Settings(), inference=inference)

    app.dependency_overrides[get_current_user] = fake_current_user
    app.dependency_overrides[get_workspace_service] = workspace_service_override
    return inference


def clear_overrides() -> None:
    app.dependency_overrides.clear()


def test_projects_and_chats_work_against_dev_database(db_ids: dict[str, UUID]) -> None:
    inference = override_current_user(db_ids["user_id"])
    try:
        with TestClient(app) as client:
            create_project = client.post(
                "/api/v1/projects",
                json={
                    "name": f"Project {db_ids['user_id'].hex}",
                    "description": "DB integration project",
                },
            )
            assert create_project.status_code == 200
            project = create_project.json()["data"]

            list_projects = client.get("/api/v1/projects")
            assert list_projects.status_code == 200
            assert any(item["id"] == project["id"] for item in list_projects.json()["data"])

            create_chat = client.post(
                "/api/v1/chats",
                json={
                    "projectId": project["id"],
                    "title": "DB integration chat",
                    "modelId": str(db_ids["model_id"]),
                    "loraId": str(db_ids["lora_id"]),
                },
            )
            assert create_chat.status_code == 200
            chat = create_chat.json()["data"]
            assert chat["projectId"] == project["id"]

            list_chats = client.get(f"/api/v1/chats?projectId={project['id']}")
            assert list_chats.status_code == 200
            assert any(item["id"] == chat["id"] for item in list_chats.json()["data"])

            async_run(
                execute(
                    """
                    insert into messages (chat_id, sequence_number, role, content)
                    values
                        ($1, 1, 'user', 'Write a short launch email.'),
                        ($1, 2, 'assistant', 'Here is a short launch email.')
                    """,
                    UUID(chat["id"]),
                ),
            )
            list_messages = client.get(f"/api/v1/chats/{chat['id']}/messages?afterSequence=1")
            assert list_messages.status_code == 200
            message_payload = list_messages.json()
            assert message_payload["nextAfterSequence"] == 2
            assert [item["sequenceNumber"] for item in message_payload["data"]] == [2]
            assert message_payload["data"][0]["content"] == "Here is a short launch email."

            generate = client.post(
                f"/api/v1/chats/{chat['id']}/generate",
                json={"content": "Make it warmer."},
            )
            assert generate.status_code == 200
            assert generate.json()["data"]["content"] == "A warmer launch email."
            assert generate.json()["data"]["sequenceNumber"] == 4
            assert inference.requests[0]["lora_name"] == (f"lora-{db_ids['lora_id']}-{'a' * 12}")
            assert inference.requests[0]["lora_path"] == (
                f"s3://test/adapters/{db_ids['user_id']}/{db_ids['lora_id']}/v1/"
            )
            assert inference.requests[0]["artifact_version"] == "v1"
            assert inference.requests[0]["artifact_sha256"] == "a" * 64

        stored_workspace_name = async_run(
            fetchval("select workspace_name from workspaces where id = $1", UUID(project["id"])),
        )
        stored_chat_title = async_run(
            fetchval("select title from chats where id = $1", UUID(chat["id"])),
        )
    finally:
        clear_overrides()
    assert stored_workspace_name == project["name"]
    assert stored_chat_title == chat["title"]
    stored_turn_count = async_run(
        fetchval("select count(*) from messages where chat_id = $1", UUID(chat["id"])),
    )
    assert stored_turn_count == 4


def test_message_edges_work_against_dev_database(db_ids: dict[str, UUID]) -> None:
    override_current_user(db_ids["user_id"])
    try:
        with TestClient(app) as client:
            create_project = client.post(
                "/api/v1/projects",
                json={
                    "name": f"Message Edge Project {db_ids['user_id'].hex}",
                    "description": "DB integration message edge project",
                },
            )
            assert create_project.status_code == 200
            project = create_project.json()["data"]

            create_chat = client.post(
                "/api/v1/chats",
                json={
                    "projectId": project["id"],
                    "title": "DB integration message edge chat",
                    "modelId": str(db_ids["model_id"]),
                    "loraId": str(db_ids["lora_id"]),
                },
            )
            assert create_chat.status_code == 200
            chat = create_chat.json()["data"]

            empty_messages = client.get(f"/api/v1/chats/{chat['id']}/messages")
            assert empty_messages.status_code == 200
            assert empty_messages.json() == {"data": [], "nextAfterSequence": None}

            async_run(
                execute(
                    """
                    insert into messages (chat_id, sequence_number, role, content, token_count)
                    values
                        ($1, 3, 'assistant', 'Third response.', 12),
                        ($1, 1, 'user', 'First prompt.', 4),
                        ($1, 2, 'assistant', 'Second response.', 8)
                    """,
                    UUID(chat["id"]),
                ),
            )

            first_page = client.get(f"/api/v1/chats/{chat['id']}/messages?limit=2")
            assert first_page.status_code == 200
            first_page_payload = first_page.json()
            assert [item["sequenceNumber"] for item in first_page_payload["data"]] == [1, 2]
            assert first_page_payload["nextAfterSequence"] == 2

            next_page = client.get(f"/api/v1/chats/{chat['id']}/messages?afterSequence=2")
            assert next_page.status_code == 200
            next_page_payload = next_page.json()
            assert [item["sequenceNumber"] for item in next_page_payload["data"]] == [3]
            assert next_page_payload["data"][0]["id"].isdigit()
            assert next_page_payload["data"][0]["tokenCount"] == 12
            assert next_page_payload["nextAfterSequence"] == 3

            no_new_messages = client.get(f"/api/v1/chats/{chat['id']}/messages?afterSequence=99")
            assert no_new_messages.status_code == 200
            assert no_new_messages.json() == {"data": [], "nextAfterSequence": 99}

            invalid_query = client.get(f"/api/v1/chats/{chat['id']}/messages?afterSequence=-1")
            assert invalid_query.status_code == 422

            blank_generate = client.post(
                f"/api/v1/chats/{chat['id']}/generate",
                json={"content": "   "},
            )
            assert blank_generate.status_code == 422
            assert blank_generate.json()["error"]["code"] == "VALIDATION_ERROR"

            override_current_user(uuid4())
            hidden_messages = client.get(f"/api/v1/chats/{chat['id']}/messages")
            assert hidden_messages.status_code == 404
            assert hidden_messages.json()["error"]["code"] == "CHAT_NOT_FOUND"

            hidden_generate = client.post(
                f"/api/v1/chats/{chat['id']}/generate",
                json={"content": "Should not access this chat."},
            )
            assert hidden_generate.status_code == 404
            assert hidden_generate.json()["error"]["code"] == "CHAT_NOT_FOUND"
    finally:
        clear_overrides()
