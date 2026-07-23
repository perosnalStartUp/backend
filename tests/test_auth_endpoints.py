from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_account_service, get_auth_service, get_current_user
from app.core.config import get_settings
from app.core.security import SessionRecord
from app.db.models.core import Profile
from app.main import app
from app.services.account_service import AccountPlan, AccountSettingsResult
from app.services.auth_service import AuthResult, AuthSession

USER_ID = uuid4()


@dataclass
class FakeAuthService:
    logout_called_with: str | None = None

    async def login(self, *, email: str, password: str, remember: bool) -> AuthResult:
        return make_auth_result(email=email, token="login_token", max_age_seconds=3600)

    async def register(self, *, email: str, password: str) -> AuthResult:
        return make_auth_result(email=email, token="register_token", max_age_seconds=3600)

    async def get_authenticated_user(self, *, token: str) -> Profile:
        return Profile(id=uuid4(), email="user@example.com")

    async def logout(self, *, token: str) -> None:
        self.logout_called_with = token


@dataclass
class FakeAccountService:
    settings_called_with: UUID | None = None
    update_payload: dict[str, object] | None = None

    def get_settings(self, *, user: Profile) -> AccountSettingsResult:
        self.settings_called_with = user.id
        return make_account_settings(name=user.name or "")

    async def update_profile(self, *, user_id: UUID, name: str) -> AccountSettingsResult:
        self.update_payload = {"user_id": user_id, "name": name}
        return make_account_settings(name=name)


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


def make_account_settings(*, name: str = "Eric") -> AccountSettingsResult:
    return AccountSettingsResult(
        email="user@example.com",
        name=name,
        current_plan="free",
        plans=[
            AccountPlan(id="free", name="Free beta", status="current"),
            AccountPlan(
                id="light",
                name="Light",
                status="disabled",
                disabled_reason="Coming soon",
            ),
            AccountPlan(
                id="heavy",
                name="Heavy",
                status="disabled",
                disabled_reason="Coming soon",
            ),
        ],
    )


def override_auth_service(fake_service: FakeAuthService) -> None:
    app.dependency_overrides[get_auth_service] = lambda: fake_service


def override_account_service(fake_service: FakeAccountService) -> None:
    app.dependency_overrides[get_current_user] = lambda: Profile(
        id=USER_ID,
        email="user@example.com",
        name="Eric",
        plan="free",
    )
    app.dependency_overrides[get_account_service] = lambda: fake_service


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


def test_get_user_account_settings_returns_current_user_account() -> None:
    fake_service = FakeAccountService()
    override_account_service(fake_service)
    client = TestClient(app)

    response = client.get("/api/v1/user/account/settings")

    clear_overrides()
    assert response.status_code == 200
    assert response.json() == {
        "email": "user@example.com",
        "name": "Eric",
        "subscription": {
            "currentPlan": "free",
            "plans": [
                {"id": "free", "name": "Free beta", "status": "current", "disabledReason": None},
                {
                    "id": "light",
                    "name": "Light",
                    "status": "disabled",
                    "disabledReason": "Coming soon",
                },
                {
                    "id": "heavy",
                    "name": "Heavy",
                    "status": "disabled",
                    "disabledReason": "Coming soon",
                },
            ],
        },
    }
    assert fake_service.settings_called_with == USER_ID


def test_update_user_account_profile_returns_full_account() -> None:
    fake_service = FakeAccountService()
    override_account_service(fake_service)
    client = TestClient(app)

    response = client.patch("/api/v1/user/account/profile", json={"name": "Eric Li"})

    clear_overrides()
    assert response.status_code == 200
    assert response.json()["name"] == "Eric Li"
    assert response.json()["subscription"]["currentPlan"] == "free"
    assert fake_service.update_payload == {"user_id": USER_ID, "name": "Eric Li"}


def test_account_settings_requires_session() -> None:
    client = TestClient(app)

    response = client.get("/api/v1/user/account/settings")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_update_account_profile_requires_session() -> None:
    client = TestClient(app)

    response = client.patch("/api/v1/user/account/profile", json={"name": "Eric Li"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_update_account_profile_requires_name_field() -> None:
    fake_service = FakeAccountService()
    override_account_service(fake_service)
    client = TestClient(app)

    response = client.patch("/api/v1/user/account/profile", json={})

    clear_overrides()
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert fake_service.update_payload is None


def test_legacy_account_routes_are_not_registered() -> None:
    client = TestClient(app)

    settings_response = client.get("/api/v1/account/settings")
    profile_response = client.patch("/api/v1/account/profile", json={"name": "Eric Li"})

    assert settings_response.status_code == 404
    assert profile_response.status_code == 404
