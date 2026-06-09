"""
Configuration for Clinic Genius AI voice agent orchestration platform.

Loads from environment variables with sensible defaults for local dev.
In production, all secrets MUST come from AWS Secrets Manager or SSM Parameter Store.
"""
import os
from typing import List
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # App
    app_name: str = "Clinic Genius AI"
    app_version: str = "1.0.0"
    environment: str = os.getenv("ENVIRONMENT", "development")
    debug: bool = os.getenv("DEBUG", "false").lower() == "true"
    api_prefix: str = "/api/v1"

    # Database — PostgreSQL via SQLAlchemy
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://clinic:clinic@localhost:5432/clinic_genius",
    )

    # JWT auth
    jwt_secret: str = os.getenv("JWT_SECRET", "change-me-in-production")
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60 * 24  # 24h

    # CORS
    cors_origins: List[str] = [
        "http://localhost:3000",
        "http://localhost:8000",
        "https://astreonaigroup.com",
        "https://clinicgenius.ai",
    ]

    # VAPI
    vapi_api_key: str = os.getenv("VAPI_API_KEY", "")
    vapi_base_url: str = os.getenv("VAPI_BASE_URL", "https://api.vapi.ai")
    vapi_webhook_secret: str = os.getenv("VAPI_WEBHOOK_SECRET", "")
    vapi_assistant_id: str = os.getenv("VAPI_ASSISTANT_ID", "")

    # Voice AI providers — selectable per call
    elevenlabs_api_key: str = os.getenv("ELEVENLABS_API_KEY", "")
    elevenlabs_voice_id: str = os.getenv(
        "ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"  # Rachel — neutral UK-friendly
    )
    playht_api_key: str = os.getenv("PLAYHT_API_KEY", "")
    playht_user_id: str = os.getenv("PLAYHT_USER_ID", "")
    deepgram_api_key: str = os.getenv("DEEPGRAM_API_KEY", "")

    # AWS (production)
    aws_region: str = os.getenv("AWS_REGION", "eu-west-2")  # London
    s3_recordings_bucket: str = os.getenv("S3_RECORDINGS_BUCKET", "clinic-genius-recordings")

    # LLM — for workflow audits
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4o-mini")

    # UK GDPR
    data_retention_days: int = int(os.getenv("DATA_RETENTION_DAYS", "365"))
    consent_version: str = "v1.0-2026-06"

    # Logging
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
