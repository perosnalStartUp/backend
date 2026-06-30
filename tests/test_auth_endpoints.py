from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_auth_service
from app.core.config import get_settings
from app.core.security import SessionRecord
from app.db.models.core import Profile
from app.main import app
from app.services.auth_service import AuthResult, AuthSession


@dataclass
class FakeAuthService:
    logout_called_with: str | None = None

    async def login(self, *, email: str, password: str, remember: bool) -> AuthResult:
        return make_auth_result(email=email, token="login_token", max_age_seconds=3600)

    async def register(self, *, email: str, password: str) -> AuthResult:
        return make_auth_result(email=email, token="register_token", max_age_seconds=3600)

    async def get_authenticated_user(self, *, token: str) -> Profile:
        return Profile(id=uuid4(), email="user@example.com")

    def logout(self, *, token: str) -> None:
        self.logout_called_with = token


def make_auth_result(*, email: str, token: str, max_age_seconds: int) -> AuthResult:
    user_id = uuid4()
    now = datetime.now(UTC)
    return AuthResult(
        user=Profile(id=user_id, email=email.strip().lower()),
        session=AuthSession(
            token=token,
            max_age_seconds=max_age_seconds,
            record=SessionRecord(
                user_id=user_id,
                created_at=now,
                expires_at=now + timedelta(seconds=max_age_seconds),
            ),
        ),
    )


def override_auth_service(fake_service: FakeAuthService) -> None:
    app.dependency_overrides[get_auth_service] = lambda: fake_service


def clear_overrides() -> None:
    app.dependency_overrides.clear()


def test_login_returns_user_and_sets_cookie() -> None:
    fake_service = FakeAuthService()
    override_auth_service(fake_service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/user/login",
        json={"email": "USER@example.com", "password": "password123", "remember": False},
    )

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "user@example.com"
    assert response.json()["requiresEmailVerification"] is False
    assert response.cookies.get(get_settings().session_cookie_name) == "login_token"


def test_register_returns_user_and_sets_cookie() -> None:
    fake_service = FakeAuthService()
    override_auth_service(fake_service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/user/register",
        json={"email": "new@example.com", "password": "password123"},
    )

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "new@example.com"
    assert response.cookies.get(get_settings().session_cookie_name) == "register_token"


def test_logout_requires_session_cookie() -> None:
    fake_service = FakeAuthService()
    override_auth_service(fake_service)
    client = TestClient(app)

    response = client.post("/api/v1/user/logout")

    clear_overrides()
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_logout_revokes_session_and_clears_cookie() -> None:
    fake_service = FakeAuthService()
    override_auth_service(fake_service)
    client = TestClient(app)
    cookie_name = get_settings().session_cookie_name
    client.cookies.set(cookie_name, "session_token")

    response = client.post("/api/v1/user/logout")

    clear_overrides()
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert fake_service.logout_called_with == "session_token"
    assert response.cookies.get(cookie_name) is None


def test_login_get_method_returns_405() -> None:
    client = TestClient(app)

    response = client.get("/api/v1/user/login")

    assert response.status_code == 405


def test_legacy_login_route_remains_available_for_current_frontend() -> None:
    fake_service = FakeAuthService()
    override_auth_service(fake_service)
    client = TestClient(app)

    response = client.post(
        "/api/v1/login",
        json={"email": "legacy@example.com", "password": "password123", "remember": False},
    )

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "legacy@example.com"


def test_auth_alias_is_not_registered() -> None:
    client = TestClient(app)

    response = client.post("/api/v1/auth/logout")

    assert response.status_code == 404
