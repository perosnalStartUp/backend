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

    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    vllm_base_url: str | None = None
    vllm_api_key: str | None = None

    aws_account: str | None = None
    aws_pwd: str | None = None
    aws_s3_bucket: str | None = None
    aws_region: str = "us-east-1"
    source_upload_local_dir: str = ".uploads/source_files"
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
