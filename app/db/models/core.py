from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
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


class Profile(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint("length(trim(email)) > 0", name="user_profiles_email_not_blank"),
        CheckConstraint("length(trim(plan)) > 0", name="user_profiles_plan_not_blank"),
    )

    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    name: Mapped[str | None] = mapped_column(Text)
    password_hash: Mapped[str | None] = mapped_column(Text)
    plan: Mapped[str] = mapped_column(Text, default="free", nullable=False)


class UserSession(Base):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
class Model(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "models"
    __table_args__ = (
        CheckConstraint("length(trim(model_name)) > 0", name="models_name_not_blank"),
        CheckConstraint(
            "model_status IN ('active', 'inactive')",
            name="models_status_valid",
        ),
        CheckConstraint(
            "max_content IS NULL OR max_content > 0",
            name="models_max_content_positive",
        ),
        CheckConstraint(
            "max_output IS NULL OR max_output > 0",
            name="models_max_output_positive",
        ),
    )

    model_name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    provider_model_id: Mapped[str | None] = mapped_column(Text)
    max_content: Mapped[int | None] = mapped_column(Integer)
    max_output: Mapped[int | None] = mapped_column(Integer)
    model_status: Mapped[str] = mapped_column(Text, default="active", nullable=False)


class VoiceLoraSet(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "voice_lora_sets"
    __table_args__ = (
        CheckConstraint(
            "length(trim(set_name)) > 0",
            name="voice_lora_sets_name_not_blank",
        ),
        CheckConstraint(
            "set_status IN ('active', 'inactive', 'deleted')",
            name="voice_lora_sets_status_valid",
        ),
        UniqueConstraint("user_id", "set_name", name="voice_lora_sets_user_name_unique"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    active_lora_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("loras.id", ondelete="SET NULL"),
        nullable=True,
    )
    set_name: Mapped[str] = mapped_column(Text, nullable=False)
    set_status: Mapped[str] = mapped_column(Text, default="active", nullable=False)


class Lora(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "loras"
    __table_args__ = (
        CheckConstraint("version > 0", name="loras_version_positive"),
        CheckConstraint("length(trim(lora_name)) > 0", name="loras_name_not_blank"),
        CheckConstraint(
            "length(trim(display_version)) > 0",
            name="loras_display_version_not_blank",
        ),
        CheckConstraint(
            "lora_status IN "
            "('created', 'queued', 'running', 'succeeded', 'failed', 'canceled', 'deleted')",
            name="loras_status_valid",
        ),
        CheckConstraint(
            "(artifact_version IS NULL) = (artifact_sha256 IS NULL)",
            name="loras_artifact_identity_paired",
        ),
        CheckConstraint(
            "artifact_sha256 IS NULL OR artifact_sha256 ~ '^[0-9a-f]{64}$'",
            name="loras_artifact_sha256_valid",
        ),
        UniqueConstraint("set_id", "version", name="loras_set_version_unique"),
    )

    set_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("voice_lora_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    base_model_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    based_on_lora_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("loras.id", ondelete="SET NULL"),
        nullable=True,
    )
    base_model_name: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    lora_name: Mapped[str] = mapped_column(Text, nullable=False)
    display_version: Mapped[str] = mapped_column(Text, nullable=False)
    lora_status: Mapped[str] = mapped_column(Text, default="created", nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    constraints: Mapped[str | None] = mapped_column(Text)
    remarks: Mapped[str | None] = mapped_column(Text)
    save_path: Mapped[str | None] = mapped_column(Text)
    artifact_version: Mapped[str | None] = mapped_column(Text)
    artifact_sha256: Mapped[str | None] = mapped_column(Text)


class SourceFileList(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "source_file_lists"
    __table_args__ = (
        CheckConstraint(
            "file_count >= 0",
            name="source_file_lists_file_count_nonnegative",
        ),
    )

    lora_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("loras.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    upload_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class SourceFile(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "source_files"
    __table_args__ = (
        CheckConstraint("length(trim(file_name)) > 0", name="source_files_name_not_blank"),
        CheckConstraint(
            "file_size IS NULL OR file_size >= 0",
            name="source_files_size_nonnegative",
        ),
        CheckConstraint(
            "file_status IN ('uploaded', 'deleted', 'error')",
            name="source_files_status_valid",
        ),
        Index(
            "uq_source_files_active_content",
            "file_list_id",
            "content_sha256",
            unique=True,
            postgresql_where=text("file_status = 'uploaded'"),
        ),
    )

    file_list_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("source_file_lists.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_path_local: Mapped[str | None] = mapped_column(Text)
    file_path_server: Mapped[str | None] = mapped_column(Text)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    content_sha256: Mapped[str | None] = mapped_column(Text)
    file_status: Mapped[str] = mapped_column(Text, default="uploaded", nullable=False)
    upload_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourceUploadBatch(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "source_upload_batches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('presigned', 'completed', 'error')",
            name="source_upload_batches_status_valid",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(Text, default="presigned", nullable=False)
    dataset_s3_uri: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourceUploadFile(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "source_upload_files"
    __table_args__ = (
        CheckConstraint(
            "length(trim(file_name)) > 0",
            name="source_upload_files_name_not_blank",
        ),
        CheckConstraint(
            "file_size IS NULL OR file_size >= 0",
            name="source_upload_files_size_nonnegative",
        ),
        CheckConstraint(
            "file_status IN ('presigned', 'uploaded', 'deleted', 'error')",
            name="source_upload_files_status_valid",
        ),
    )

    batch_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("source_upload_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    content_type: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(Text)
    object_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    file_status: Mapped[str] = mapped_column(Text, default="presigned", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TrainingJob(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "training_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'canceled')",
            name="training_jobs_status_valid",
        ),
        CheckConstraint(
            "training_cost IS NULL OR training_cost >= 0",
            name="training_jobs_cost_nonnegative",
        ),
        CheckConstraint(
            "(artifact_version IS NULL) = (artifact_sha256 IS NULL)",
            name="training_jobs_artifact_identity_paired",
        ),
        CheckConstraint(
            "artifact_sha256 IS NULL OR artifact_sha256 ~ '^[0-9a-f]{64}$'",
            name="training_jobs_artifact_sha256_valid",
        ),
    )

    lora_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("loras.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    model_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    gpu_job_id: Mapped[str | None] = mapped_column(Text)
    training_log_path: Mapped[str | None] = mapped_column(Text)
    training_cost: Mapped[float | None] = mapped_column(Numeric(12, 4))
    status: Mapped[str] = mapped_column(Text, default="queued", nullable=False, index=True)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    instance_id: Mapped[str | None] = mapped_column(Text)
    dataset_s3_uri: Mapped[str | None] = mapped_column(Text)
    adapter_s3_uri: Mapped[str | None] = mapped_column(Text)
    artifact_version: Mapped[str | None] = mapped_column(Text)
    artifact_sha256: Mapped[str | None] = mapped_column(Text)
    checkpoint_prefix: Mapped[str | None] = mapped_column(Text)
    metrics_path: Mapped[str | None] = mapped_column(Text)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TrainingOutbox(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "training_outbox"

    job_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("training_jobs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    message_body: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class ArtifactCleanupOutbox(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "artifact_cleanup_outbox"
    __table_args__ = (
        CheckConstraint(
            "length(trim(bucket_name)) > 0",
            name="artifact_cleanup_outbox_bucket_not_blank",
        ),
        CheckConstraint(
            "object_prefix LIKE 'adapters/%/'",
            name="artifact_cleanup_outbox_prefix_scoped",
        ),
    )

    lora_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("loras.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    bucket_name: Mapped[str] = mapped_column(Text, nullable=False)
    object_prefix: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class Workspace(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint("length(trim(workspace_name)) > 0", name="workspaces_name_not_blank"),
        UniqueConstraint("user_id", "workspace_name", name="workspaces_user_name_unique"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    workspace_name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class Chat(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "chats"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="chats_title_not_blank"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    model_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    lora_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("loras.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    summary_text: Mapped[str | None] = mapped_column(Text)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("sequence_number > 0", name="messages_sequence_positive"),
        CheckConstraint(
            "role IN ('system', 'user', 'assistant')",
            name="messages_role_valid",
        ),
        CheckConstraint(
            "token_count IS NULL OR token_count >= 0",
            name="messages_token_count_nonnegative",
        ),
        UniqueConstraint("chat_id", "sequence_number", name="messages_chat_sequence_unique"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chat_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chats.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
