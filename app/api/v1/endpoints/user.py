from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from starlette import status

from app.api.deps import get_account_service, get_auth_service, get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.models.core import Profile
from app.schemas.account import (
    AccountSettings,
    SubscriptionPlan,
    SubscriptionSummary,
    UpdateAccountProfileRequest,
)
from app.schemas.auth import AuthResponse, AuthUser, LoginRequest, LogoutResponse, RegisterRequest
from app.services.account_service import AccountService, AccountSettingsResult
from app.services.auth_service import AuthResult, AuthService

router = APIRouter(tags=["user"])


def set_session_cookie(response: Response, settings: Settings, auth_result: AuthResult) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=auth_result.session.token,
        max_age=auth_result.session.max_age_seconds,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )


def to_auth_response(auth_result: AuthResult) -> AuthResponse:
    return AuthResponse(
        user=AuthUser(id=auth_result.user.id, email=auth_result.user.email),
        requiresEmailVerification=False,
    )


def to_account_settings(result: AccountSettingsResult) -> AccountSettings:
    return AccountSettings(
        email=result.email,
        name=result.name,
        subscription=SubscriptionSummary(
            currentPlan=result.current_plan,
            plans=[
                SubscriptionPlan(
                    id=plan.id,
                    name=plan.name,
                    status=plan.status,
                    disabledReason=plan.disabled_reason,
                )
                for plan in result.plans
            ],
        ),
    )


async def login_handler(
    payload: LoginRequest,
    response: Response,
    auth_service: AuthService,
    settings: Settings,
) -> AuthResponse:
    auth_result = await auth_service.login(
        email=payload.email,
        password=payload.password,
        remember=payload.remember,
    )
    set_session_cookie(response, settings, auth_result)
    return to_auth_response(auth_result)


async def register_handler(
    payload: RegisterRequest,
    response: Response,
    auth_service: AuthService,
    settings: Settings,
) -> AuthResponse:
    auth_result = await auth_service.register(email=payload.email, password=payload.password)
    set_session_cookie(response, settings, auth_result)
    return to_auth_response(auth_result)


async def logout_handler(
    request: Request,
    response: Response,
    auth_service: AuthService,
    settings: Settings,
) -> LogoutResponse:
    token = request.cookies.get(settings.session_cookie_name)
    if token is None:
        raise AppError(
            "UNAUTHORIZED",
            "Authentication required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    await auth_service.get_authenticated_user(token=token)
    await auth_service.logout(token=token)
    clear_session_cookie(response, settings)
    return LogoutResponse(ok=True)


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthResponse:
    return await login_handler(payload, response, auth_service, settings)


@router.post("/register", response_model=AuthResponse)
async def register(
    payload: RegisterRequest,
    response: Response,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthResponse:
    return await register_handler(payload, response, auth_service, settings)


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    request: Request,
    response: Response,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LogoutResponse:
    return await logout_handler(request, response, auth_service, settings)


@router.post("/user/login", response_model=AuthResponse)
async def user_login(
    payload: LoginRequest,
    response: Response,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthResponse:
    return await login_handler(payload, response, auth_service, settings)


@router.post("/user/register", response_model=AuthResponse)
async def user_register(
    payload: RegisterRequest,
    response: Response,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthResponse:
    return await register_handler(payload, response, auth_service, settings)


@router.post("/user/logout", response_model=LogoutResponse)
async def user_logout(
    request: Request,
    response: Response,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LogoutResponse:
    return await logout_handler(request, response, auth_service, settings)


@router.get("/user/account/settings", response_model=AccountSettings)
async def get_user_account_settings(
    current_user: Annotated[Profile, Depends(get_current_user)],
    account_service: Annotated[AccountService, Depends(get_account_service)],
) -> AccountSettings:
    return to_account_settings(account_service.get_settings(user=current_user))


@router.patch("/user/account/profile", response_model=AccountSettings)
async def update_user_account_profile(
    payload: UpdateAccountProfileRequest,
    current_user: Annotated[Profile, Depends(get_current_user)],
    account_service: Annotated[AccountService, Depends(get_account_service)],
) -> AccountSettings:
    result = await account_service.update_profile(user_id=current_user.id, name=payload.name)
    return to_account_settings(result)
