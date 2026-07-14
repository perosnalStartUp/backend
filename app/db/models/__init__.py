"""Import ORM models here so Alembic autogenerate can discover metadata."""

from app.db.models.core import (  # noqa: F401
    Chat,
    Lora,
    Message,
    Model,
    Profile,
    SourceFile,
    SourceFileList,
    SourceUploadBatch,
    SourceUploadFile,
    TrainingJob,
    VoiceLoraSet,
    Workspace,
)
