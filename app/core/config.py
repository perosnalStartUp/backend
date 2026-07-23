from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "personal-lora-backend"
    app_env: str = "dev"
    api_v1_prefix: str = "/api/v1"

    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/personal_lora",
    )

    frontend_origin: str = "http://localhost:3000"
    cors_allowed_origins: str | None = None

    session_cookie_name: str = "personal_lora_session"
    session_expire_days: int = 7
    remember_me_expire_days: int = 30
    session_cookie_secure: bool = False

    # Reserved compatibility settings.  The current backend does not call
    # Supabase: auth/session/profile data is stored through SQLAlchemy in the
    # configured PostgreSQL database.  Wire these into a dedicated adapter only
    # if Supabase becomes an explicit provider requirement.
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None

    # Live inference resource.  HttpVllmClient appends vLLM's
    # /v1/load_lora_adapter and /v1/chat/completions paths to this base URL.
    vllm_base_url: str | None = None
    vllm_api_key: str | None = None
    vllm_timeout_seconds: float = Field(default=60.0, gt=0)
    vllm_runtime_lora_loading: bool = True
    generation_recent_message_limit: int = Field(default=20, ge=1, le=100)
    generation_max_tokens: int = Field(default=1024, ge=1)
    generation_temperature: float = Field(default=0.7, ge=0)

    # Legacy/inert names retained for env-file compatibility.  boto3 clients do
    # not use them; use the scoped access-key fields below or the IAM credential
    # chain instead.
    aws_account: str | None = None
    aws_pwd: str | None = None

    # S3 source/adapter storage and SQS training orchestration resources.
    aws_s3_bucket: str | None = None
    aws_region: str = "us-east-1"
    aws_dev_region: str | None = None
    aws_dev_s3_bucket: str | None = None
    aws_dev_access_key_id: str | None = None
    aws_dev_secret_access_key: str | None = None
    aws_dev_session_token: str | None = None
    aws_dev_training_queue_url: str | None = None
    aws_demo_region: str | None = None
    aws_demo_s3_bucket: str | None = None
    aws_demo_access_key_id: str | None = None
    aws_demo_secret_access_key: str | None = None
    aws_demo_session_token: str | None = None
    aws_demo_training_queue_url: str | None = None
    training_queue_url: str | None = None
    training_callback_token: str | None = None
    # Future worker bootstrap hook.  SQS currently carries a relative
    # callbackPath and workers must already know the backend origin.  If that is
    # not true in deployment, combine this base URL with callbackPath in
    # TrainingService._training_message_body and emit an absolute callbackUrl.
    backend_callback_base_url: str | None = None

    # Optional external legacy-.doc converter command.  See
    # SourceUploadService._doc_to_markdown_bytes for its placeholder contract.
    source_doc_converter_command: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        allowed_prefixes = ("postgresql+asyncpg://", "postgresql://", "postgres://")
        if not value.startswith(allowed_prefixes):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL.")
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+asyncpg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value

    @property
    def cors_origins(self) -> list[str]:
        if self.cors_allowed_origins:
            return [
                origin.strip()
                for origin in self.cors_allowed_origins.split(",")
                if origin.strip()
            ]
        return [self.frontend_origin]

    @staticmethod
    def _first_nonblank(*values: str | None) -> str | None:
        for value in values:
            if value is None:
                continue
            normalized = value.strip()
            if normalized:
                return normalized
        return None

    @property
    def normalized_app_env(self) -> str:
        return self.app_env.strip().lower()

    def _scoped_aws_value(
        self,
        *,
        dev: str | None,
        demo: str | None,
        default: str | None,
    ) -> str | None:
        if self.normalized_app_env in {"dev", "development", "local", "test"}:
            return self._first_nonblank(dev, demo, default)
        if self.normalized_app_env == "demo":
            return self._first_nonblank(demo, dev, default)
        return self._first_nonblank(default, demo, dev)

    @property
    def effective_aws_region(self) -> str:
        return (
            self._scoped_aws_value(
                dev=self.aws_dev_region,
                demo=self.aws_demo_region,
                default=self.aws_region,
            )
            or "us-east-1"
        )

    @property
    def effective_s3_bucket(self) -> str | None:
        return self._scoped_aws_value(
            dev=self.aws_dev_s3_bucket,
            demo=self.aws_demo_s3_bucket,
            default=self.aws_s3_bucket,
        )

    @property
    def effective_training_queue_url(self) -> str | None:
        return self._scoped_aws_value(
            dev=self.aws_dev_training_queue_url,
            demo=self.aws_demo_training_queue_url,
            default=self.training_queue_url,
        )

    @property
    def effective_aws_access_key_id(self) -> str | None:
        return self._scoped_aws_value(
            dev=self.aws_dev_access_key_id,
            demo=self.aws_demo_access_key_id,
            default=None,
        )

    @property
    def effective_aws_secret_access_key(self) -> str | None:
        return self._scoped_aws_value(
            dev=self.aws_dev_secret_access_key,
            demo=self.aws_demo_secret_access_key,
            default=None,
        )

    @property
    def effective_aws_session_token(self) -> str | None:
        return self._scoped_aws_value(
            dev=self.aws_dev_session_token,
            demo=self.aws_demo_session_token,
            default=None,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
