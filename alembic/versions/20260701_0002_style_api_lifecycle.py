"""style api lifecycle fields

Revision ID: 20260701_0002
Revises: 20260701_0001
Create Date: 2026-07-01
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20260701_0002"
down_revision: str | Sequence[str] | None = "20260701_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE loras
        ADD COLUMN IF NOT EXISTS display_version text
        """,
    )
    op.execute(
        """
        UPDATE loras
        SET display_version = lora_name
        WHERE display_version IS NULL
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        ALTER COLUMN display_version SET NOT NULL
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        DROP CONSTRAINT IF EXISTS loras_display_version_not_blank
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        ADD CONSTRAINT loras_display_version_not_blank
        CHECK (length(trim(display_version)) > 0)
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
    op.execute(
        """
        ALTER TABLE voice_lora_sets
        ADD COLUMN IF NOT EXISTS active_lora_id uuid
        """,
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1
            FROM pg_constraint
            WHERE conname = 'voice_lora_sets_active_lora_id_fkey'
          ) THEN
            ALTER TABLE voice_lora_sets
            ADD CONSTRAINT voice_lora_sets_active_lora_id_fkey
            FOREIGN KEY (active_lora_id) REFERENCES loras(id) ON DELETE SET NULL;
          END IF;
        END;
        $$;
        """,
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE voice_lora_sets
        DROP CONSTRAINT IF EXISTS voice_lora_sets_active_lora_id_fkey
        """,
    )
    op.execute(
        """
        ALTER TABLE voice_lora_sets
        DROP COLUMN IF EXISTS active_lora_id
        """,
    )
    op.execute(
        """
        UPDATE loras
        SET lora_status = 'error'
        WHERE lora_status IN ('created', 'canceled')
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
        ALTER TABLE loras
        ADD CONSTRAINT loras_status_valid
        CHECK (lora_status IN ('training', 'succeed', 'error', 'deleted'))
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        ALTER COLUMN lora_status SET DEFAULT 'training'
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        DROP CONSTRAINT IF EXISTS loras_display_version_not_blank
        """,
    )
    op.execute(
        """
        ALTER TABLE loras
        DROP COLUMN IF EXISTS display_version
        """,
    )
