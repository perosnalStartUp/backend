# Auth Backend Development Doc

Date: 2026-06-30

## Purpose

This document records the current backend user-auth implementation plan, completed schema changes,
and known issues for login, register, and logout.

## Current Decision

The backend owns email/password auth for MVP.

- Passwords are stored only as bcrypt hashes.
- Session state is stored in PostgreSQL `user_sessions` rows.
- Session cookies are HttpOnly and carry an opaque random token.
- The cookie carries the raw token; the database stores only its SHA-256 hash.
- This session design works across backend workers and instances that share the database.

## Implemented Changes

### Database

The final SQL schema uses `user_profiles` for backend-owned password auth:

```text
user_profiles.password_hash text nullable
user_sessions.token_hash text primary key
user_sessions.user_id uuid references user_profiles(id) on delete cascade
user_sessions.expires_at timestamptz not null
user_sessions.created_at timestamptz not null
```

Relevant files:

- Final SQL: `app/migrition/DB_design/sql/01_identity.sql`
- ORM model: `app/db/models/core.py`
- Alembic baseline: `alembic/versions/20260701_0001_final_mvp_schema.py`
- DB session migration: `alembic/versions/20260722_0004_integration_reliability.py`

The column is nullable so profile rows and future external-auth rows can coexist without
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

## Database-Backed Session Design

Session create, lookup, expiry cleanup, and current-session logout use PostgreSQL.

Suggested shape:

```text
raw cookie token -> SHA-256 -> user_sessions.token_hash -> user_profiles.id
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

- Sessions survive process restart and are shared by multiple workers/instances through PostgreSQL.
- Logout revokes only the current cookie's database session row.
- There is no "logout all devices" endpoint yet.
- Final schema docs, ORM, and Alembic target `user_profiles`.
- Existing docs previously mentioned Supabase Auth as an option. The current MVP direction is
  backend-owned email/password auth with bcrypt.

## Verification Checklist

Current tests cover:

- Login with the right password sets the session cookie.
- Register with valid input sets the session cookie.
- Logout without a session returns 401.
- Logout with a session revokes the session and clears the cookie.
- Wrong HTTP method returns 405.
- A session created by one client remains valid through another backend request/client.
- Logout deletes the corresponding `user_sessions` row.

Still useful to add:

- Register creates a `user_profiles` row with a non-plaintext `password_hash`.
- Duplicate email register fails.
- Login with wrong password fails with a generic error.
- Expired sessions are rejected and removed from PostgreSQL.
