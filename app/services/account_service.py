from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.errors import AppError
from app.db.models.core import Profile
from app.repositories.users import UserRepository


@dataclass(frozen=True)
class AccountPlan:
    id: str
    name: str
    status: str
    disabled_reason: str | None = None


@dataclass(frozen=True)
class AccountSettingsResult:
    email: str
    name: str
    current_plan: str
    plans: list[AccountPlan]


class AccountService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.users = UserRepository(db)

    def get_settings(self, *, user: Profile) -> AccountSettingsResult:
        return self._to_settings(user)

    async def update_profile(self, *, user_id: UUID, name: str) -> AccountSettingsResult:
        normalized_name = self._require_nonblank(name, field_name="name")
        user = await self.users.update_name(user_id=user_id, name=normalized_name)
        if user is None:
            raise AppError(
                "USER_NOT_FOUND",
                "User was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        await self.db.commit()
        return self._to_settings(user)

    def _to_settings(self, user: Profile) -> AccountSettingsResult:
        current_plan = user.plan
        return AccountSettingsResult(
            email=user.email,
            name=user.name or "",
            current_plan=current_plan,
            plans=self._subscription_plans(current_plan=current_plan),
        )

    @staticmethod
    def _subscription_plans(*, current_plan: str) -> list[AccountPlan]:
        plans = [
            ("free", "Free beta", None),
            ("light", "Light", "Coming soon"),
            ("heavy", "Heavy", "Coming soon"),
        ]
        return [
            AccountPlan(
                id=plan_id,
                name=name,
                status="current" if plan_id == current_plan else "disabled",
                disabled_reason=None if plan_id == current_plan else disabled_reason,
            )
            for plan_id, name, disabled_reason in plans
        ]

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
