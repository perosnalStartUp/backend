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

Before adding code, ask: which layer does this belong to? If unsure, ask —
don't drop it into the router because it's convenient.
