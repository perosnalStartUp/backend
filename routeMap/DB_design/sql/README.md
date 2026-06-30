# MVP Database SQL

Date: 2026-06-30

These files define the lightweight MVP schema from `routeMap/DATABASE_SCHEMA.md`.

Run order:

```text
00_extensions.sql
01_identity.sql
02_model_catalog.sql
03_lora_training.sql
04_workspace_chat.sql
```

Naming notes:

- The whiteboard names are normalized to PostgreSQL snake_case plurals.
- `user_profile` -> `user_profiles`
- `work_space sets` -> `workspaces`
- `voice/lora sets` -> `voice_lora_sets`
- `sourceFiles list` -> `source_file_lists`
- `sourceFiles` -> `source_files`
- `training` -> `training_jobs`
- `chats/session` -> `chats`

MVP exclusions:

- No `paired_dataset_items`.
- No `outputs`; generated markdown is stored in `messages.content`.
- No `training_prompt_artifacts`.
- No `chat_agent_prompts`.
- No subscription normalization tables.

