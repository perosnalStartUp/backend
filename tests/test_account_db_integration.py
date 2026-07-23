from __future__ import annotations

import asyncio
import os
from collections.abc import Coroutine, Iterator
from pathlib import Path
from typing import Any, TypeVar
from uuid import uuid4

import asyncpg  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.security import hash_password
from app.main import app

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
def account_user() -> Iterator[dict[str, object]]:
    user_id = uuid4()
    unique = user_id.hex
    user = {
        "id": user_id,
        "email": f"account-{unique}@example.com",
        "name": "Local Account Test",
        "password": "password123",
        "plan": "free",
    }
    async_run(
        execute(
            """
            insert into user_profiles (id, email, name, password_hash, plan)
            values ($1, $2, $3, $4, $5)
            """,
            user["id"],
            user["email"],
            user["name"],
            hash_password(str(user["password"])),
            user["plan"],
        ),
    )
    try:
        yield user
    finally:
        async_run(execute("delete from user_profiles where id = $1", user_id))


def test_account_lifecycle_works_against_dev_database(account_user: dict[str, object]) -> None:
    cookie_name = get_settings().session_cookie_name

    with TestClient(app) as client:
        login = client.post(
            "/api/v1/user/login",
            json={
                "email": account_user["email"],
                "password": account_user["password"],
                "remember": False,
            },
        )
        assert login.status_code == 200
        assert login.cookies.get(cookie_name) is not None

        settings = client.get("/api/v1/user/account/settings")
        assert settings.status_code == 200
        settings_payload = settings.json()
        assert settings_payload["email"] == account_user["email"]
        assert settings_payload["name"] == "Local Account Test"
        assert settings_payload["subscription"]["currentPlan"] == "free"
        assert settings_payload["subscription"]["plans"][0] == {
            "id": "free",
            "name": "Free beta",
            "status": "current",
            "disabledReason": None,
        }

        update = client.patch(
            "/api/v1/user/account/profile",
            json={"name": "  Local Account Updated  "},
        )
        assert update.status_code == 200
        assert update.json()["name"] == "Local Account Updated"

        stored_name = async_run(
            fetchval("select name from user_profiles where id = $1", account_user["id"]),
        )
        assert stored_name == "Local Account Updated"

        refreshed = client.get("/api/v1/user/account/settings")
        assert refreshed.status_code == 200
        assert refreshed.json()["name"] == "Local Account Updated"

        logout = client.post("/api/v1/user/logout")
        assert logout.status_code == 200
        assert logout.json() == {"ok": True}

        after_logout = client.get("/api/v1/user/account/settings")
        assert after_logout.status_code == 401
        assert after_logout.json()["error"]["code"] == "UNAUTHORIZED"


def test_account_profile_edges_work_against_dev_database(
    account_user: dict[str, object],
) -> None:
    with TestClient(app) as client:
        login = client.post(
            "/api/v1/user/login",
            json={
                "email": account_user["email"],
                "password": account_user["password"],
                "remember": False,
            },
        )
        assert login.status_code == 200

        blank_update = client.patch("/api/v1/user/account/profile", json={"name": "   "})
        assert blank_update.status_code == 422
        assert blank_update.json()["error"]["code"] == "VALIDATION_ERROR"

        stored_name = async_run(
            fetchval("select name from user_profiles where id = $1", account_user["id"]),
        )
        assert stored_name == "Local Account Test"

        old_settings = client.get("/api/v1/account/settings")
        old_profile = client.patch("/api/v1/account/profile", json={"name": "Should not work"})
        assert old_settings.status_code == 404
        assert old_profile.status_code == 404

        missing_name = client.patch("/api/v1/user/account/profile", json={})
        assert missing_name.status_code == 422
        assert missing_name.json()["error"]["code"] == "VALIDATION_ERROR"


def test_session_is_database_backed_across_clients_and_revoked_on_logout(
    account_user: dict[str, object],
) -> None:
    cookie_name = get_settings().session_cookie_name
    with TestClient(app) as first_client:
        login = first_client.post(
            "/api/v1/user/login",
            json={
                "email": account_user["email"],
                "password": account_user["password"],
                "remember": False,
            },
        )
        assert login.status_code == 200
        session_token = login.cookies.get(cookie_name)
        assert session_token is not None

    stored_sessions = async_run(
        fetchval(
            "select count(*) from user_sessions where user_id = $1",
            account_user["id"],
        ),
    )
    assert stored_sessions == 1

    with TestClient(app) as second_client:
        second_client.cookies.set(cookie_name, session_token)
        settings = second_client.get("/api/v1/user/account/settings")
        assert settings.status_code == 200
        logout = second_client.post("/api/v1/user/logout")
        assert logout.status_code == 200

    remaining_sessions = async_run(
        fetchval(
            "select count(*) from user_sessions where user_id = $1",
            account_user["id"],
        ),
    )
    assert remaining_sessions == 0
