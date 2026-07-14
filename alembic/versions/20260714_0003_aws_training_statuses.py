"""aws training statuses and tracking fields

Revision ID: 20260714_0003
Revises: 20260701_0002
Create Date: 2026-07-14
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20260714_0003"
down_revision: str | Sequence[str] | None = "20260701_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE loras
        DROP CONSTRAINT IF EXISTS loras_status_valid
        """,
    )
    op.execute(
        """
        UPDATE loras
        SET lora_status = CASE lora_status
          WHEN 'training' THEN 'running'
          WHEN 'succeed' THEN 'succeeded'
          WHEN 'error' THEN 'failed'
          ELSE lora_status
        END
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        ADD CONSTRAINT loras_status_valid
        CHECK (
          lora_status IN (
            'created',
            'queued',
            'running',
            'succeeded',
            'failed',
            'canceled',
            'deleted'
          )
        )
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        ALTER COLUMN lora_status SET DEFAULT 'created'
        """,
    )

    op.execute(
        """
        ALTER TABLE training_jobs
        DROP CONSTRAINT IF EXISTS training_jobs_status_valid
        """,
    )
    op.execute(
        """
        UPDATE training_jobs
        SET status = CASE status
          WHEN 'training' THEN 'running'
          WHEN 'succeed' THEN 'succeeded'
          WHEN 'error' THEN 'failed'
          ELSE status
        END
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ALTER COLUMN status SET DEFAULT 'queued'
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS queued_at timestamptz
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS started_at timestamptz
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS last_heartbeat_at timestamptz
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS instance_id text
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS dataset_s3_uri text
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS adapter_s3_uri text
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS checkpoint_prefix text
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS metrics_path text
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD COLUMN IF NOT EXISTS cancel_requested_at timestamptz
        """,
    )
    op.execute(
        """
        UPDATE training_jobs
        SET queued_at = created_at
        WHERE queued_at IS NULL AND status = 'queued'
        """,
    )
    op.execute(
        """
        UPDATE training_jobs
        SET started_at = created_at
        WHERE started_at IS NULL AND status IN ('running', 'succeeded', 'failed')
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD CONSTRAINT training_jobs_status_valid
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'canceled'))
        """,
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_training_jobs_last_heartbeat_at
        ON training_jobs(last_heartbeat_at)
        """,
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS source_upload_batches (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
          status text NOT NULL DEFAULT 'presigned',
          dataset_s3_uri text,
          created_at timestamptz NOT NULL DEFAULT now(),
          completed_at timestamptz,

          CONSTRAINT source_upload_batches_status_valid
            CHECK (status IN ('presigned', 'completed', 'error'))
        )
        """,
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_source_upload_batches_user_id
        ON source_upload_batches(user_id)
        """,
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS source_upload_files (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          batch_id uuid NOT NULL REFERENCES source_upload_batches(id) ON DELETE CASCADE,
          file_name text NOT NULL,
          file_size bigint,
          content_type text,
          sha256 text,
          object_key text NOT NULL UNIQUE,
          file_status text NOT NULL DEFAULT 'presigned',
          created_at timestamptz NOT NULL DEFAULT now(),
          uploaded_at timestamptz,

          CONSTRAINT source_upload_files_name_not_blank CHECK (length(trim(file_name)) > 0),
          CONSTRAINT source_upload_files_size_nonnegative
            CHECK (file_size IS NULL OR file_size >= 0),
          CONSTRAINT source_upload_files_status_valid
            CHECK (file_status IN ('presigned', 'uploaded', 'deleted', 'error'))
        )
        """,
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_source_upload_files_batch_id
        ON source_upload_files(batch_id)
        """,
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS source_upload_files
        """,
    )
    op.execute(
        """
        DROP TABLE IF EXISTS source_upload_batches
        """,
    )
    op.execute(
        """
        DROP INDEX IF EXISTS idx_training_jobs_last_heartbeat_at
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP CONSTRAINT IF EXISTS training_jobs_status_valid
        """,
    )
    op.execute(
        """
        UPDATE training_jobs
        SET status = CASE status
          WHEN 'queued' THEN 'training'
          WHEN 'running' THEN 'training'
          WHEN 'succeeded' THEN 'succeed'
          WHEN 'failed' THEN 'error'
          ELSE status
        END
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ADD CONSTRAINT training_jobs_status_valid
        CHECK (status IN ('training', 'succeed', 'error', 'canceled'))
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        ALTER COLUMN status SET DEFAULT 'training'
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS cancel_requested_at
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS metrics_path
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS checkpoint_prefix
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS adapter_s3_uri
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS dataset_s3_uri
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS instance_id
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS last_heartbeat_at
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS started_at
        """,
    )
    op.execute(
        """
        ALTER TABLE training_jobs
        DROP COLUMN IF EXISTS queued_at
        """,
    )

    op.execute(
        """
        ALTER TABLE loras
        DROP CONSTRAINT IF EXISTS loras_status_valid
        """,
    )
    op.execute(
        """
        UPDATE loras
        SET lora_status = CASE lora_status
          WHEN 'queued' THEN 'training'
          WHEN 'running' THEN 'training'
          WHEN 'succeeded' THEN 'succeed'
          WHEN 'failed' THEN 'error'
          ELSE lora_status
        END
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        ADD CONSTRAINT loras_status_valid
        CHECK (lora_status IN ('created', 'training', 'succeed', 'error', 'canceled', 'deleted'))
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        ALTER COLUMN lora_status SET DEFAULT 'created'
        """,
    )
