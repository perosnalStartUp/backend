# Auth Backend Development Doc

Date: 2026-06-30

## Purpose

This document records the current backend user-auth implementation plan, completed schema changes,
and known issues for login, register, and logout.

## Current Decision

The backend owns email/password auth for MVP.

- Passwords are stored only as bcrypt hashes.
- Session state is in memory for the first implementation.
- Session cookies are HttpOnly and carry an opaque random token.
- The database does not store sessions in the current MVP step.
- A database-backed or Redis-backed session store can replace the in-memory store later.

## Implemented Changes

### Database

The existing `profiles` table now supports backend-owned password auth:

```text
profiles.password_hash text nullable
```

Implementation files:

- `app/db/models/core.py`
- `alembic/versions/20260630_0003_add_profile_password_hash.py`

The column is nullable so existing profile rows and future external-auth rows can coexist without
requiring a backend password.

### API

The official API routes are grouped by the business domain: user account lifecycle.

```text
POST /api/v1/user/register
POST /api/v1/user/login
POST /api/v1/user/logout
```

For current frontend compatibility, the backend also exposes top-level legacy routes:

```text
POST /api/v1/register
POST /api/v1/login
POST /api/v1/logout
```

Do not add `/auth/*` aliases for these endpoints. `auth` is a mechanism, not the business domain.

Expected auth response:

```json
{
  "user": {
    "id": "uuid",
    "email": "user@example.com"
  },
  "requiresEmailVerification": false
}
```

Logout can return:

```json
{
  "ok": true
}
```

Implementation files:

- `app/api/v1/endpoints/user.py`
- `app/api/deps.py`
- `app/schemas/auth.py`
- `app/services/auth_service.py`
- `app/repositories/users.py`
- `app/core/security.py`

### Configuration

Auth-related settings are configured through:

```text
SESSION_COOKIE_NAME
SESSION_EXPIRE_DAYS
REMEMBER_ME_EXPIRE_DAYS
SESSION_COOKIE_SECURE
```

Local development defaults keep `SESSION_COOKIE_SECURE=false`; production HTTPS should set it to
`true`.

## Password Handling

Use bcrypt for password hashing and verification.

Rules:

- Never store plaintext passwords.
- Normalize email with `strip().lower()` before lookup or insert.
- Enforce at least 8 characters for backend password validation.
- Return a generic login failure message for missing users and wrong passwords:
  `Email or password is incorrect.`
- Return a stable duplicate-register message:
  `An account with this email already exists.`

## In-Memory Session Design

Use an internal session store abstraction so the implementation can later move to Redis or Postgres.

Suggested shape:

```python
{
    "sha256_session_token": {
        "user_id": "...",
        "expires_at": datetime,
        "created_at": datetime,
    }
}
```

Cookie behavior:

- Cookie stores the raw opaque session token.
- Server stores only the token hash.
- `HttpOnly=true`
- `SameSite=Lax`
- local dev: `Secure=false`
- production HTTPS: `Secure=true`
- `remember=false`: short TTL
- `remember=true`: longer TTL

## Known Issues And Constraints

- In-memory sessions are lost on process restart.
- In-memory sessions do not work reliably across multiple workers or multiple machines.
- Logout only revokes the current process's in-memory session.
- There is no "logout all devices" support until sessions move to Redis or Postgres.
- `routeMap/DATABASE_SCHEMA.md` describes a final MVP schema, but the currently implemented ORM
  still uses the earlier `profiles`, `projects`, `style_profiles`, and related table names.
  Auth implementation should target the existing `profiles` table unless the broader schema is
  intentionally migrated first.
- Existing docs previously mentioned Supabase Auth as an option. The current MVP direction is
  backend-owned email/password auth with bcrypt.

## Verification Checklist

Current tests cover:

- Login with the right password sets the session cookie.
- Register with valid input sets the session cookie.
- Logout without a session returns 401.
- Logout with a session revokes the session and clears the cookie.
- Wrong HTTP method returns 405.

Still useful to add when DB-backed integration tests exist:

- Register creates a profile with a non-plaintext `password_hash`.
- Duplicate email register fails.
- Login with wrong password fails with a generic error.
- Expired sessions are rejected and removed from the store.
