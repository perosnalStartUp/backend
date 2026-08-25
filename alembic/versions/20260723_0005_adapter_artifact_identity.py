"""Persist immutable adapter identity and durable S3 cleanup work.

Revision ID: 20260723_0005
Revises: 20260722_0004
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "20260723_0005"
down_revision: str | Sequence[str] | None = "20260722_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE loras
          ADD COLUMN IF NOT EXISTS artifact_version text NULL,
          ADD COLUMN IF NOT EXISTS artifact_sha256 text NULL
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
          ADD COLUMN IF NOT EXISTS artifact_version text NULL,
          ADD COLUMN IF NOT EXISTS artifact_sha256 text NULL
        """,
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'loras_artifact_identity_paired'
          ) THEN
            ALTER TABLE loras
              ADD CONSTRAINT loras_artifact_identity_paired
              CHECK ((artifact_version IS NULL) = (artifact_sha256 IS NULL));
          END IF;
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'loras_artifact_sha256_valid'
          ) THEN
            ALTER TABLE loras
              ADD CONSTRAINT loras_artifact_sha256_valid
              CHECK (
                artifact_sha256 IS NULL
                OR artifact_sha256 ~ '^[0-9a-f]{64}$'
              );
          END IF;
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'training_jobs_artifact_identity_paired'
          ) THEN
            ALTER TABLE training_jobs
              ADD CONSTRAINT training_jobs_artifact_identity_paired
              CHECK ((artifact_version IS NULL) = (artifact_sha256 IS NULL));
          END IF;
          IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'training_jobs_artifact_sha256_valid'
          ) THEN
            ALTER TABLE training_jobs
              ADD CONSTRAINT training_jobs_artifact_sha256_valid
              CHECK (
                artifact_sha256 IS NULL
                OR artifact_sha256 ~ '^[0-9a-f]{64}$'
              );
          END IF;
        END
        $$
        """,
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS artifact_cleanup_outbox (
          id uuid PRIMARY KEY,
          lora_id uuid NOT NULL UNIQUE REFERENCES loras(id) ON DELETE CASCADE,
          bucket_name text NOT NULL,
          object_prefix text NOT NULL UNIQUE,
          completed_at timestamptz NULL,
          attempt_count integer NOT NULL DEFAULT 0,
          last_error text NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT artifact_cleanup_outbox_bucket_not_blank
            CHECK (length(trim(bucket_name)) > 0),
          CONSTRAINT artifact_cleanup_outbox_prefix_scoped
            CHECK (object_prefix LIKE 'adapters/%/')
        )
        """,
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_artifact_cleanup_outbox_completed_at "
        "ON artifact_cleanup_outbox(completed_at)",
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS artifact_cleanup_outbox")
    op.execute(
        """
        ALTER TABLE training_jobs
          DROP CONSTRAINT IF EXISTS training_jobs_artifact_sha256_valid,
          DROP CONSTRAINT IF EXISTS training_jobs_artifact_identity_paired,
          DROP COLUMN IF EXISTS artifact_sha256,
          DROP COLUMN IF EXISTS artifact_version
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
          DROP CONSTRAINT IF EXISTS loras_artifact_sha256_valid,
          DROP CONSTRAINT IF EXISTS loras_artifact_identity_paired,
          DROP COLUMN IF EXISTS artifact_sha256,
          DROP COLUMN IF EXISTS artifact_version
        """,
    )
