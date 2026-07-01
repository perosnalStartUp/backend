from __future__ import annotations

from pydantic import BaseModel


class SubscriptionPlan(BaseModel):
    id: str
    name: str
    status: str
    disabledReason: str | None = None


class SubscriptionSummary(BaseModel):
    currentPlan: str
    plans: list[SubscriptionPlan]


class AccountSettings(BaseModel):
    email: str
    name: str
    subscription: SubscriptionSummary


class UpdateAccountProfileRequest(BaseModel):
    name: str
