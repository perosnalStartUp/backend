# Backend Architecture

Dependency direction is fixed: API -> Service -> Repository -> DB.
Never depend upward.

- Router layer (FastAPI routes) does only: validate request, call service,
  return response model. No business logic in routers.
- Business logic lives only in the service layer. Never in routers, never in
  ORM models, never in Pydantic schemas.
- Repository layer has no knowledge of FastAPI and no business rules — it
  only persists and retrieves data.
- Redis queue operations (training jobs) are wrapped in the service layer.
  Routers never touch Redis directly.
- Route modules and paths are grouped by business domain, not technical
  mechanism. For example, login/register/logout belong to the user account
  lifecycle, so their public routes live under `/user/*`; `auth` is an
  implementation/security mechanism, not a top-level business route group.
- Mechanism-specific helpers may keep precise internal names, such as
  `AuthService`, password hashing, or session stores, but those names should
  not force the public API path structure.

Before adding code, ask: which layer does this belong to? If unsure, ask —
don't drop it into the router because it's convenient.
