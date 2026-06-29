"""core product schema

Revision ID: 20260618_0002
Revises: 20260618_0001
Create Date: 2026-06-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260618_0002"
down_revision: str | Sequence[str] | None = "20260618_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def uuid_pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        server_default=sa.text("gen_random_uuid()"),
        primary_key=True,
    )


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    op.create_table(
        "profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=120)),
        sa.Column("avatar_url", sa.Text()),
        *timestamps(),
        sa.UniqueConstraint("email", name="uq_profiles_email"),
    )

    op.create_table(
        "subscription_plans",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("is_available", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("disabled_reason", sa.String(length=200)),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        *timestamps(),
    )

    op.create_table(
        "base_models",
        sa.Column("id", sa.String(length=80), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("model_family", sa.String(length=80), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("provider_model_id", sa.String(length=200)),
        sa.Column(
            "capabilities",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("max_tokens", sa.Integer()),
        sa.Column("is_available", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *timestamps(),
    )

    op.create_table(
        "user_subscriptions",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=30), server_default="active", nullable=False),
        sa.Column("current_period_end", sa.DateTime(timezone=True)),
        *timestamps(),
        sa.ForeignKeyConstraint(["plan_id"], ["subscription_plans.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", name="uq_user_subscriptions_user_id"),
    )

    op.create_table(
        "style_profiles",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=80)),
        sa.Column("active_version_id", postgresql.UUID(as_uuid=True)),
        *timestamps(),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "slug", name="uq_style_profiles_user_slug"),
        sa.UniqueConstraint("user_id", "name", name="uq_style_profiles_user_name"),
    )

    op.create_table(
        "style_versions",
        uuid_pk(),
        sa.Column("style_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("base_model_id", sa.String(length=80), nullable=False),
        sa.Column("generated_version", sa.String(length=40), nullable=False),
        sa.Column("short_description", sa.String(length=200)),
        sa.Column("based_on_version_id", postgresql.UUID(as_uuid=True)),
        sa.Column("status", sa.String(length=30), server_default="pending", nullable=False),
        sa.Column("constraints", sa.Text()),
        sa.Column("remarks", sa.Text()),
        sa.Column("adapter_id", sa.String(length=160)),
        sa.Column("adapter_storage_uri", sa.Text()),
        sa.Column("current_training_job_id", postgresql.UUID(as_uuid=True)),
        *timestamps(),
        sa.ForeignKeyConstraint(["base_model_id"], ["base_models.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["based_on_version_id"],
            ["style_versions.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["style_profile_id"], ["style_profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("id", "base_model_id", name="uq_style_versions_id_base_model"),
        sa.UniqueConstraint(
            "style_profile_id",
            "generated_version",
            name="uq_style_versions_profile_generated_version",
        ),
    )

    op.create_table(
        "training_prompt_artifacts",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("style_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("style_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("base_model_id", sa.String(length=80), nullable=False),
        sa.Column(
            "prompt_kind",
            sa.String(length=40),
            server_default="lora_training",
            nullable=False,
        ),
        sa.Column("prompt_format", sa.String(length=40), nullable=False),
        sa.Column("rendered_prompt", sa.Text()),
        sa.Column(
            "prompt_manifest",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("dataset_storage_uri", sa.Text()),
        sa.Column("content_hash", sa.String(length=128)),
        sa.Column("gpu_upload_id", sa.String(length=160)),
        sa.Column("status", sa.String(length=30), server_default="pending", nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True)),
        *timestamps(),
        sa.ForeignKeyConstraint(["base_model_id"], ["base_models.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["style_profile_id"], ["style_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["style_version_id", "base_model_id"],
            ["style_versions.id", "style_versions.base_model_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "source_files",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120)),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_bucket", sa.String(length=120)),
        sa.Column("storage_path", sa.Text()),
        sa.Column("fingerprint", sa.String(length=128)),
        sa.Column("word_count", sa.Integer()),
        sa.Column("token_count", sa.Integer()),
        sa.Column(
            "processing_status",
            sa.String(length=30),
            server_default="uploaded",
            nullable=False,
        ),
        sa.Column(
            "retention_policy",
            sa.String(length=40),
            server_default="raw_uploaded",
            nullable=False,
        ),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "fingerprint", name="uq_source_files_user_fingerprint"),
    )

    op.create_table(
        "style_version_sources",
        sa.Column("style_version_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source_file_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.ForeignKeyConstraint(["source_file_id"], ["source_files.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["style_version_id"], ["style_versions.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "paired_dataset_items",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("style_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("style_version_id", postgresql.UUID(as_uuid=True)),
        sa.Column("source_file_id", postgresql.UUID(as_uuid=True)),
        sa.Column("neutral_text", sa.Text(), nullable=False),
        sa.Column("target_text", sa.Text(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("quality_score", sa.Numeric(precision=4, scale=3)),
        sa.Column("split", sa.String(length=20), server_default="train", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["source_file_id"], ["source_files.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["style_profile_id"], ["style_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["style_version_id"], ["style_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "training_jobs",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("style_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("style_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("base_model_id", sa.String(length=80), nullable=False),
        sa.Column("training_prompt_artifact_id", postgresql.UUID(as_uuid=True)),
        sa.Column("status", sa.String(length=30), server_default="queued", nullable=False),
        sa.Column("gpu_job_id", sa.String(length=160)),
        sa.Column("error_message", sa.Text()),
        sa.Column(
            "metrics",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        *timestamps(),
        sa.ForeignKeyConstraint(["base_model_id"], ["base_models.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["style_profile_id"], ["style_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["style_version_id"], ["style_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["training_prompt_artifact_id"],
            ["training_prompt_artifacts.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "projects",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("default_base_model_id", sa.String(length=80), nullable=False),
        sa.Column("default_style_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("default_style_version_id", postgresql.UUID(as_uuid=True)),
        *timestamps(),
        sa.ForeignKeyConstraint(["default_base_model_id"], ["base_models.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["default_style_version_id", "default_base_model_id"],
            ["style_versions.id", "style_versions.base_model_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["default_style_profile_id"],
            ["style_profiles.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["default_style_version_id"],
            ["style_versions.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "chats",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True)),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("model_id", sa.String(length=80), nullable=False),
        sa.Column("style_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("style_version_id", postgresql.UUID(as_uuid=True)),
        *timestamps(),
        sa.ForeignKeyConstraint(["model_id"], ["base_models.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["style_profile_id"], ["style_profiles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["style_version_id", "model_id"],
            ["style_versions.id", "style_versions.base_model_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["style_version_id"], ["style_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "chat_agent_prompts",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chat_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("base_model_id", sa.String(length=80), nullable=False),
        sa.Column("style_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("style_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("developer_prompt", sa.Text()),
        sa.Column(
            "prompt_variables",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "memory_policy",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "tool_policy",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("prompt_hash", sa.String(length=128)),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *timestamps(),
        sa.ForeignKeyConstraint(["base_model_id"], ["base_models.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["style_profile_id"], ["style_profiles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["style_version_id", "base_model_id"],
            ["style_versions.id", "style_versions.base_model_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("chat_id", name="uq_chat_agent_prompts_chat_id"),
    )

    op.create_table(
        "messages",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chat_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content_markdown", sa.Text(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("chat_id", "sequence_number", name="uq_messages_chat_sequence"),
    )

    op.create_table(
        "chat_summaries",
        uuid_pk(),
        sa.Column("chat_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("summary_markdown", sa.Text(), nullable=False),
        sa.Column("covered_until_sequence", sa.Integer(), nullable=False),
        *timestamps(),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("chat_id", name="uq_chat_summaries_chat_id"),
    )

    op.create_table(
        "outputs",
        uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chat_id", postgresql.UUID(as_uuid=True)),
        sa.Column("source_message_id", postgresql.UUID(as_uuid=True)),
        sa.Column("title", sa.String(length=240)),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("content_markdown", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), server_default="completed", nullable=False),
        sa.Column("is_saved", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("content_size_bytes", sa.Integer()),
        sa.Column(
            "generation_metadata",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        *timestamps(),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_message_id"], ["messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
    )

    for table in (
        "user_subscriptions",
        "style_profiles",
        "source_files",
        "training_prompt_artifacts",
        "paired_dataset_items",
        "training_jobs",
        "projects",
        "chats",
        "chat_agent_prompts",
        "messages",
        "outputs",
    ):
        op.create_index(f"ix_{table}_user_id", table, ["user_id"])

    op.create_index("ix_style_versions_style_profile_id", "style_versions", ["style_profile_id"])
    op.create_index("ix_training_jobs_status", "training_jobs", ["status"])
    op.create_index(
        "ix_training_prompt_artifacts_version",
        "training_prompt_artifacts",
        ["style_version_id"],
    )
    op.create_index("ix_projects_user_updated", "projects", ["user_id", "updated_at"])
    op.create_index("ix_chats_project_id", "chats", ["project_id"])
    op.create_index("ix_chat_agent_prompts_chat_id", "chat_agent_prompts", ["chat_id"])
    op.create_index("ix_messages_chat_sequence", "messages", ["chat_id", "sequence_number"])
    op.create_index("ix_outputs_chat_id", "outputs", ["chat_id"])

    op.bulk_insert(
        sa.table(
            "subscription_plans",
            sa.column("id", sa.String),
            sa.column("name", sa.String),
            sa.column("is_available", sa.Boolean),
            sa.column("disabled_reason", sa.String),
            sa.column("sort_order", sa.Integer),
        ),
        [
            {"id": "free", "name": "Free beta", "is_available": True, "sort_order": 10},
            {
                "id": "light",
                "name": "Light",
                "is_available": False,
                "disabled_reason": "Coming soon",
                "sort_order": 20,
            },
            {
                "id": "heavy",
                "name": "Heavy",
                "is_available": False,
                "disabled_reason": "Coming soon",
                "sort_order": 30,
            },
        ],
    )

    op.execute(
        """
        INSERT INTO base_models (
            id,
            name,
            display_name,
            model_family,
            version,
            provider_model_id,
            capabilities,
            max_tokens,
            is_available,
            is_default
        )
        VALUES
            (
                'standard',
                'Standard',
                'Standard',
                'Qwen7B',
                'workspace-preset',
                'qwen7b-v2',
                '["text-generation", "chat", "instruction-following"]'::jsonb,
                8192,
                true,
                false
            ),
            (
                'creative',
                'Creative',
                'Creative',
                'Qwen7B',
                'workspace-preset',
                'qwen7b-v2',
                '["text-generation", "chat", "instruction-following"]'::jsonb,
                8192,
                true,
                false
            ),
            (
                'precise',
                'Precise',
                'Precise',
                'Qwen7B',
                'workspace-preset',
                'qwen7b-v2',
                '["text-generation", "chat", "instruction-following"]'::jsonb,
                8192,
                true,
                false
            ),
            (
                'qwen7b-v1',
                'Qwen7B V1',
                'Qwen 7B V1',
                'Qwen7B',
                'v1.0',
                'qwen7b-v1',
                '["text-generation", "chat"]'::jsonb,
                8192,
                true,
                true
            ),
            (
                'qwen7b-v2',
                'Qwen7B V2',
                'Qwen 7B V2',
                'Qwen7B',
                'v2.0',
                'qwen7b-v2',
                '["text-generation", "chat", "instruction-following"]'::jsonb,
                8192,
                true,
                false
            ),
            (
                'qwen8b-v1',
                'Qwen8B V1',
                'Qwen 8B V1',
                'Qwen8B',
                'v1.0',
                'qwen8b-v1',
                '["text-generation", "chat", "instruction-following"]'::jsonb,
                32768,
                true,
                false
            )
        """
    )


def downgrade() -> None:
    op.drop_table("outputs")
    op.drop_table("chat_summaries")
    op.drop_table("messages")
    op.drop_table("chat_agent_prompts")
    op.drop_table("chats")
    op.drop_table("projects")
    op.drop_table("training_jobs")
    op.drop_table("paired_dataset_items")
    op.drop_table("style_version_sources")
    op.drop_table("source_files")
    op.drop_table("training_prompt_artifacts")
    op.drop_table("style_versions")
    op.drop_table("style_profiles")
    op.drop_table("user_subscriptions")
    op.drop_table("base_models")
    op.drop_table("subscription_plans")
    op.drop_table("profiles")
