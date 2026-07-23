# API Contract

- Response fields: camelCase, everywhere.
- API paths are organized by business domain. Do not introduce public paths
  grouped only by technical mechanism, such as `/auth/*`, when the feature is
  actually part of a business domain. User account lifecycle endpoints use
  `/user/*`, for example `/user/login`, `/user/register`, and `/user/logout`.
- Training source upload uses `multipart/form-data` through
  `POST /api/v1/source/upload`. FastAPI converts supported Word files to
  Markdown, writes the bytes to AWS S3 using environment-scoped AWS settings,
  and persists the S3 object key. The browser must not receive AWS credentials.
- Training sources accept only `.txt`, `.md`, `.doc`, and `.docx`; require at
  least 3 active uploaded files; allow at most 5 MiB per source and 100 MiB per
  active training source set. The backend is authoritative for these limits.
- A terminal training callback deletes temporary S3 source objects and marks
  their database metadata `deleted`. It does not delete metadata rows or the
  durable paired dataset. Retrying a failed version requires explicit re-upload.
- Generation memory strategy is fixed as `summary + last N messages`.
  Do not switch to full history or another strategy unless the task
  explicitly asks to change this strategy itself.
- Any change to a field or path already defined in API.md must be called
  out explicitly in the PR description.
