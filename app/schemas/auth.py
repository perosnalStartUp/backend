from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class LoginRequest(BaseModel):
    email: str
    password: str
    remember: bool = False


class RegisterRequest(BaseModel):
    email: str
    password: str


class AuthUser(BaseModel):
    id: UUID
    email: str

    model_config = ConfigDict(from_attributes=True)


class AuthResponse(BaseModel):
    user: AuthUser
    requiresEmailVerification: bool = False


class LogoutResponse(BaseModel):
    ok: bool
