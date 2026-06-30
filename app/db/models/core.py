from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base import Base


class UUIDPrimaryKeyMixin:
    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class Profile(Base, TimestampMixin):
    __tablename__ = "profiles"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(120))
    avatar_url: Mapped[str | None] = mapped_column(Text)


class SubscriptionPlan(Base, TimestampMixin):
    __tablename__ = "subscription_plans"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    disabled_reason: Mapped[str | None] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class UserSubscription(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "user_subscriptions"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    plan_id: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("subscription_plans.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(30), default="active", nullable=False)
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BaseModel(Base, TimestampMixin):
    __tablename__ = "base_models"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    model_family: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_model_id: Mapped[str | None] = mapped_column(String(200))
    capabilities: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    max_tokens: Mapped[int | None] = mapped_column(Integer)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class StyleProfile(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "style_profiles"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str | None] = mapped_column(String(80))
    active_version_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class StyleVersion(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "style_versions"
    __table_args__ = (
        UniqueConstraint("id", "base_model_id", name="uq_style_versions_id_base_model"),
    )

    style_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    base_model_id: Mapped[str] = mapped_column(
        String(80),
        ForeignKey("base_models.id", ondelete="RESTRICT"),
        nullable=False,
    )
    generated_version: Mapped[str] = mapped_column(String(40), nullable=False)
    short_description: Mapped[str | None] = mapped_column(String(200))
    based_on_version_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_versions.id", ondelete="SET NULL"),
    )
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    constraints: Mapped[str | None] = mapped_column(Text)
    remarks: Mapped[str | None] = mapped_column(Text)
    adapter_id: Mapped[str | None] = mapped_column(String(160))
    adapter_storage_uri: Mapped[str | None] = mapped_column(Text)
    current_training_job_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class TrainingPromptArtifact(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "training_prompt_artifacts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["style_version_id", "base_model_id"],
            ["style_versions.id", "style_versions.base_model_id"],
            ondelete="CASCADE",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    style_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    style_version_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    base_model_id: Mapped[str] = mapped_column(
        String(80),
        ForeignKey("base_models.id", ondelete="RESTRICT"),
        nullable=False,
    )
    prompt_kind: Mapped[str] = mapped_column(String(40), default="lora_training", nullable=False)
    prompt_format: Mapped[str] = mapped_column(String(40), nullable=False)
    rendered_prompt: Mapped[str | None] = mapped_column(Text)
    prompt_manifest: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    dataset_storage_uri: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(128))
    gpu_upload_id: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourceFile(Base):
    __tablename__ = "source_files"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_bucket: Mapped[str | None] = mapped_column(String(120))
    storage_path: Mapped[str | None] = mapped_column(Text)
    fingerprint: Mapped[str | None] = mapped_column(String(128))
    word_count: Mapped[int | None] = mapped_column(Integer)
    token_count: Mapped[int | None] = mapped_column(Integer)
    processing_status: Mapped[str] = mapped_column(String(30), default="uploaded", nullable=False)
    retention_policy: Mapped[str] = mapped_column(
        String(40),
        default="raw_uploaded",
        nullable=False,
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class StyleVersionSource(Base):
    __tablename__ = "style_version_sources"

    style_version_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_versions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    source_file_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("source_files.id", ondelete="CASCADE"),
        primary_key=True,
    )


class PairedDatasetItem(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "paired_dataset_items"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    style_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    style_version_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_versions.id", ondelete="SET NULL"),
    )
    source_file_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("source_files.id", ondelete="SET NULL"),
    )
    neutral_text: Mapped[str] = mapped_column(Text, nullable=False)
    target_text: Mapped[str] = mapped_column(Text, nullable=False)
    item_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        nullable=False,
    )
    quality_score: Mapped[float | None] = mapped_column(Numeric(4, 3))
    split: Mapped[str] = mapped_column(String(20), default="train", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class TrainingJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "training_jobs"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    style_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    style_version_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    base_model_id: Mapped[str] = mapped_column(
        String(80),
        ForeignKey("base_models.id", ondelete="RESTRICT"),
        nullable=False,
    )
    training_prompt_artifact_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("training_prompt_artifacts.id", ondelete="SET NULL"),
    )
    status: Mapped[str] = mapped_column(String(30), default="queued", nullable=False)
    gpu_job_id: Mapped[str | None] = mapped_column(String(160))
    error_message: Mapped[str | None] = mapped_column(Text)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Project(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "projects"
    __table_args__ = (
        ForeignKeyConstraint(
            ["default_style_version_id", "default_base_model_id"],
            ["style_versions.id", "style_versions.base_model_id"],
            ondelete="RESTRICT",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    default_base_model_id: Mapped[str] = mapped_column(
        String(80),
        ForeignKey("base_models.id", ondelete="RESTRICT"),
        nullable=False,
    )
    default_style_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    default_style_version_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_versions.id", ondelete="SET NULL"),
    )


class Chat(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "chats"
    __table_args__ = (
        ForeignKeyConstraint(
            ["style_version_id", "model_id"],
            ["style_versions.id", "style_versions.base_model_id"],
            ondelete="RESTRICT",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    model_id: Mapped[str] = mapped_column(
        String(80),
        ForeignKey("base_models.id", ondelete="RESTRICT"),
        nullable=False,
    )
    style_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    style_version_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_versions.id", ondelete="SET NULL"),
    )


class ChatAgentPrompt(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "chat_agent_prompts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["style_version_id", "base_model_id"],
            ["style_versions.id", "style_versions.base_model_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("chat_id", name="uq_chat_agent_prompts_chat_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    chat_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chats.id", ondelete="CASCADE"),
        nullable=False,
    )
    base_model_id: Mapped[str] = mapped_column(
        String(80),
        ForeignKey("base_models.id", ondelete="RESTRICT"),
        nullable=False,
    )
    style_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("style_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    style_version_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    developer_prompt: Mapped[str | None] = mapped_column(Text)
    prompt_variables: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    memory_policy: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    tool_policy: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    prompt_hash: Mapped[str | None] = mapped_column(String(128))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    chat_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chats.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class ChatSummary(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "chat_summaries"

    chat_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chats.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    summary_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    covered_until_sequence: Mapped[int] = mapped_column(Integer, nullable=False)


class Output(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "outputs"

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    chat_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chats.id", ondelete="SET NULL"),
    )
    source_message_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
    )
    title: Mapped[str | None] = mapped_column(String(240))
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="completed", nullable=False)
    is_saved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    content_size_bytes: Mapped[int | None] = mapped_column(Integer)
    generation_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
    )
