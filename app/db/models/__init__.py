"""Import ORM models here so Alembic autogenerate can discover metadata."""

from app.db.models.core import (  # noqa: F401
    BaseModel,
    Chat,
    ChatAgentPrompt,
    ChatSummary,
    Message,
    Output,
    PairedDatasetItem,
    Profile,
    Project,
    SourceFile,
    StyleProfile,
    StyleVersion,
    StyleVersionSource,
    SubscriptionPlan,
    TrainingJob,
    TrainingPromptArtifact,
    UserSubscription,
)
