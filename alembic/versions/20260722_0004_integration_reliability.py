"""Persist style metadata, sessions, upload hashes, and training outbox.

Revision ID: 20260722_0004
Revises: 20260714_0003
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "20260722_0004"
down_revision: str | Sequence[str] | None = "20260714_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE loras
          ADD COLUMN IF NOT EXISTS based_on_lora_id uuid NULL,
          ADD COLUMN IF NOT EXISTS constraints text NULL,
          ADD COLUMN IF NOT EXISTS remarks text NULL
        """,
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint WHERE conname = 'loras_based_on_lora_id_fkey'
          ) THEN
            ALTER TABLE loras
              ADD CONSTRAINT loras_based_on_lora_id_fkey
              FOREIGN KEY (based_on_lora_id) REFERENCES loras(id) ON DELETE SET NULL;
          END IF;
        END
        $$
        """,
    )
    op.execute("ALTER TABLE source_files ADD COLUMN IF NOT EXISTS content_sha256 text NULL")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_source_files_active_content
        ON source_files(file_list_id, content_sha256)
        WHERE file_status = 'uploaded' AND content_sha256 IS NOT NULL
        """,
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_sessions (
          token_hash text PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
          expires_at timestamptz NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        )
        """,
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_sessions_user_id ON user_sessions(user_id)",
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_sessions_expires_at ON user_sessions(expires_at)",
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS training_outbox (
          id uuid PRIMARY KEY,
          job_id uuid NOT NULL UNIQUE REFERENCES training_jobs(id) ON DELETE CASCADE,
          message_body jsonb NOT NULL,
          published_at timestamptz NULL,
          attempt_count integer NOT NULL DEFAULT 0,
          last_error text NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        )
        """,
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_training_outbox_published_at "
        "ON training_outbox(published_at)",
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS training_outbox")
    op.execute("DROP TABLE IF EXISTS user_sessions")
    op.execute("DROP INDEX IF EXISTS uq_source_files_active_content")
    op.execute("ALTER TABLE source_files DROP COLUMN IF EXISTS content_sha256")
    op.execute("ALTER TABLE loras DROP CONSTRAINT IF EXISTS loras_based_on_lora_id_fkey")
    op.execute(
        """
        ALTER TABLE loras
          DROP COLUMN IF EXISTS remarks,
          DROP COLUMN IF EXISTS constraints,
          DROP COLUMN IF EXISTS based_on_lora_id
        """,
    )
