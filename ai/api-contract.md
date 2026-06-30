# API Contract

- Response fields: camelCase, everywhere.
- API paths are organized by business domain. Do not introduce public paths
  grouped only by technical mechanism, such as `/auth/*`, when the feature is
  actually part of a business domain. User account lifecycle endpoints use
  `/user/*`, for example `/user/login`, `/user/register`, and `/user/logout`.
- File upload uses two-step presigned URLs. Do not change to direct
  upload-through-backend.
- Generation memory strategy is fixed as `summary + last N messages`.
  Do not switch to full history or another strategy unless the task
  explicitly asks to change this strategy itself.
- Any change to a field or path already defined in API.md must be called
  out explicitly in the PR description.
