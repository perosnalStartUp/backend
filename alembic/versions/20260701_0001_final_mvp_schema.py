"""final mvp schema

Revision ID: 20260701_0001
Revises:
Create Date: 2026-07-01
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20260701_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')
    op.execute(
        """
        CREATE OR REPLACE FUNCTION set_updated_at()
        RETURNS trigger AS $$
        BEGIN
          NEW.updated_at = now();
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """,
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profiles (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          email text NOT NULL UNIQUE,
          name text,
          password_hash text,
          plan text NOT NULL DEFAULT 'free',
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),

          CONSTRAINT user_profiles_email_not_blank CHECK (length(trim(email)) > 0),
          CONSTRAINT user_profiles_plan_not_blank CHECK (length(trim(plan)) > 0)
        )
        """,
    )
    op.execute("DROP TRIGGER IF EXISTS trg_user_profiles_updated_at ON user_profiles")
    op.execute(
        """
        CREATE TRIGGER trg_user_profiles_updated_at
        BEFORE UPDATE ON user_profiles
        FOR EACH ROW
        EXECUTE FUNCTION set_updated_at()
        """,
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS models (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          model_name text NOT NULL UNIQUE,
          provider_model_id text,
          max_content integer,
          max_output integer,
          model_status text NOT NULL DEFAULT 'active',
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),

          CONSTRAINT models_name_not_blank CHECK (length(trim(model_name)) > 0),
          CONSTRAINT models_status_valid CHECK (model_status IN ('active', 'inactive')),
          CONSTRAINT models_max_content_positive CHECK (max_content IS NULL OR max_content > 0),
          CONSTRAINT models_max_output_positive CHECK (max_output IS NULL OR max_output > 0)
        )
        """,
    )
    op.execute("DROP TRIGGER IF EXISTS trg_models_updated_at ON models")
    op.execute(
        """
        CREATE TRIGGER trg_models_updated_at
        BEFORE UPDATE ON models
        FOR EACH ROW
        EXECUTE FUNCTION set_updated_at()
        """,
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS voice_lora_sets (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
          set_name text NOT NULL,
          set_status text NOT NULL DEFAULT 'active',
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),

          CONSTRAINT voice_lora_sets_name_not_blank CHECK (length(trim(set_name)) > 0),
          CONSTRAINT voice_lora_sets_status_valid
            CHECK (set_status IN ('active', 'inactive', 'deleted')),
          CONSTRAINT voice_lora_sets_user_name_unique UNIQUE (user_id, set_name)
        )
        """,
    )
    op.execute("DROP TRIGGER IF EXISTS trg_voice_lora_sets_updated_at ON voice_lora_sets")
    op.execute(
        """
        CREATE TRIGGER trg_voice_lora_sets_updated_at
        BEFORE UPDATE ON voice_lora_sets
        FOR EACH ROW
        EXECUTE FUNCTION set_updated_at()
        """,
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS loras (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          set_id uuid NOT NULL REFERENCES voice_lora_sets(id) ON DELETE CASCADE,
          base_model_id uuid NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
          base_model_name text,
          version integer NOT NULL,
          lora_name text NOT NULL,
          lora_status text NOT NULL DEFAULT 'training',
          description text,
          save_path text,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),

          CONSTRAINT loras_version_positive CHECK (version > 0),
          CONSTRAINT loras_name_not_blank CHECK (length(trim(lora_name)) > 0),
          CONSTRAINT loras_status_valid
            CHECK (lora_status IN ('training', 'succeed', 'error', 'deleted')),
          CONSTRAINT loras_set_version_unique UNIQUE (set_id, version)
        )
        """,
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_loras_set_id ON loras(set_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_loras_base_model_id ON loras(base_model_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_loras_status ON loras(lora_status)")
    op.execute("DROP TRIGGER IF EXISTS trg_loras_updated_at ON loras")
    op.execute(
        """
        CREATE TRIGGER trg_loras_updated_at
        BEFORE UPDATE ON loras
        FOR EACH ROW
        EXECUTE FUNCTION set_updated_at()
        """,
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS source_file_lists (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          lora_id uuid NOT NULL UNIQUE REFERENCES loras(id) ON DELETE CASCADE,
          upload_time timestamptz NOT NULL DEFAULT now(),
          file_count integer NOT NULL DEFAULT 0,

          CONSTRAINT source_file_lists_file_count_nonnegative CHECK (file_count >= 0)
        )
        """,
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS source_files (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          file_list_id uuid NOT NULL REFERENCES source_file_lists(id) ON DELETE CASCADE,
          file_name text NOT NULL,
          file_path_local text,
          file_path_server text,
          file_size bigint,
          file_status text NOT NULL DEFAULT 'uploaded',
          upload_time timestamptz NOT NULL DEFAULT now(),
          deleted_at timestamptz,

          CONSTRAINT source_files_name_not_blank CHECK (length(trim(file_name)) > 0),
          CONSTRAINT source_files_size_nonnegative CHECK (file_size IS NULL OR file_size >= 0),
          CONSTRAINT source_files_status_valid
            CHECK (file_status IN ('uploaded', 'deleted', 'error'))
        )
        """,
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_source_files_file_list_id "
        "ON source_files(file_list_id)",
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS training_jobs (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          lora_id uuid NOT NULL UNIQUE REFERENCES loras(id) ON DELETE CASCADE,
          model_id uuid NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
          gpu_job_id text,
          training_log_path text,
          training_cost numeric(12, 4),
          status text NOT NULL DEFAULT 'training',
          error_message text,
          created_at timestamptz NOT NULL DEFAULT now(),
          ended_at timestamptz,

          CONSTRAINT training_jobs_status_valid
            CHECK (status IN ('training', 'succeed', 'error', 'canceled')),
          CONSTRAINT training_jobs_cost_nonnegative
            CHECK (training_cost IS NULL OR training_cost >= 0)
        )
        """,
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_training_jobs_model_id ON training_jobs(model_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_training_jobs_status ON training_jobs(status)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS workspaces (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
          workspace_name text NOT NULL,
          description text,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),

          CONSTRAINT workspaces_name_not_blank CHECK (length(trim(workspace_name)) > 0),
          CONSTRAINT workspaces_user_name_unique UNIQUE (user_id, workspace_name)
        )
        """,
    )
    op.execute("DROP TRIGGER IF EXISTS trg_workspaces_updated_at ON workspaces")
    op.execute(
        """
        CREATE TRIGGER trg_workspaces_updated_at
        BEFORE UPDATE ON workspaces
        FOR EACH ROW
        EXECUTE FUNCTION set_updated_at()
        """,
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS chats (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id uuid NOT NULL REFERENCES user_profiles(id) ON DELETE CASCADE,
          workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
          title text NOT NULL,
          model_id uuid NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
          lora_id uuid NOT NULL REFERENCES loras(id) ON DELETE RESTRICT,
          summary_text text,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),

          CONSTRAINT chats_title_not_blank CHECK (length(trim(title)) > 0)
        )
        """,
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_chats_user_id ON chats(user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_chats_workspace_id ON chats(workspace_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_chats_model_id ON chats(model_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_chats_lora_id ON chats(lora_id)")
    op.execute("DROP TRIGGER IF EXISTS trg_chats_updated_at ON chats")
    op.execute(
        """
        CREATE TRIGGER trg_chats_updated_at
        BEFORE UPDATE ON chats
        FOR EACH ROW
        EXECUTE FUNCTION set_updated_at()
        """,
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS messages (
          id bigserial PRIMARY KEY,
          chat_id uuid NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
          sequence_number integer NOT NULL,
          role text NOT NULL,
          content text NOT NULL,
          token_count integer,
          created_at timestamptz NOT NULL DEFAULT now(),

          CONSTRAINT messages_sequence_positive CHECK (sequence_number > 0),
          CONSTRAINT messages_role_valid CHECK (role IN ('system', 'user', 'assistant')),
          CONSTRAINT messages_token_count_nonnegative
            CHECK (token_count IS NULL OR token_count >= 0),
          CONSTRAINT messages_chat_sequence_unique UNIQUE (chat_id, sequence_number)
        )
        """,
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_chat_id_created_at "
        "ON messages(chat_id, created_at)",
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS messages")
    op.execute("DROP TABLE IF EXISTS chats")
    op.execute("DROP TABLE IF EXISTS workspaces")
    op.execute("DROP TABLE IF EXISTS training_jobs")
    op.execute("DROP TABLE IF EXISTS source_files")
    op.execute("DROP TABLE IF EXISTS source_file_lists")
    op.execute("DROP TABLE IF EXISTS loras")
    op.execute("DROP TABLE IF EXISTS voice_lora_sets")
    op.execute("DROP TABLE IF EXISTS models")
    op.execute("DROP TABLE IF EXISTS user_profiles")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at()")
