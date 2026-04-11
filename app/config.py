"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Environment
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    secret_key: str = Field(..., min_length=32)
    aes_encryption_key: str = Field(..., min_length=32)

    # API Configuration
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_prefix: str = "/api/v1"
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "*.preto.ai"]

    # CORS
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        # Production
        "https://app.preto.ai",
        "https://api.preto.ai",
        "https://proxy.preto.ai",
        # Development
        "https://dev-app.preto.ai",
        "https://dev-api.preto.ai",
        "https://dev-proxy.preto.ai",
    ]
    cors_allow_credentials: bool = True

    # PostgreSQL
    database_url: str
    database_pool_size: int = 10
    database_max_overflow: int = 5
    database_echo: bool = False

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        """Ensure database URL uses asyncpg driver."""
        if not v.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use postgresql+asyncpg:// scheme")
        return v

    # ClickHouse
    clickhouse_host: str = "localhost"
    clickhouse_port: int = 8123
    clickhouse_user: str = "default"
    clickhouse_password: str = ""
    clickhouse_database: str = "preto_analytics"
    clickhouse_secure: bool = False

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_cache_ttl: int = 3600
    redis_max_connections: int = 50

    # JWT
    jwt_secret_key: str = Field(..., min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 1440  # 24 hours
    jwt_refresh_token_expire_days_short: int = 30  # remember_me=false
    jwt_refresh_token_expire_days_long: int = 90  # remember_me=true

    # Email Verification
    email_verification_grace_period_hours: int = 72
    email_verification_required: bool = True

    # Password Reset
    password_reset_expire_minutes: int = 60

    # Account Lockout (Progressive)
    lockout_threshold_first: int = 5
    lockout_duration_first_minutes: int = 5
    lockout_threshold_second: int = 10
    lockout_duration_second_minutes: int = 30
    lockout_threshold_third: int = 15
    lockout_duration_third_hours: int = 24

    # Rate Limiting
    rate_limit_per_minute: int = 60
    rate_limit_burst: int = 100

    # OAuth - Google
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""

    # OAuth - GitHub
    github_client_id: str = ""
    github_client_secret: str = ""
    github_redirect_uri: str = ""

    # Email Service
    email_provider: Literal["smtp", "sendgrid", "mailgun"] = "sendgrid"
    email_from_address: str = "noreply@preto.ai"
    email_from_name: str = "Preto.ai"

    # SMTP
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_tls: bool = False
    smtp_ssl: bool = False

    # SendGrid
    sendgrid_api_key: str = ""
    # SendGrid Dynamic Template IDs — create these in SendGrid dashboard under Email API → Dynamic Templates
    sendgrid_template_verification: str = ""
    sendgrid_template_welcome: str = ""
    sendgrid_template_password_reset: str = ""
    sendgrid_template_invite: str = ""
    sendgrid_template_contact_request: str = ""

    # Stripe
    stripe_secret_key: str = ""
    stripe_publishable_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_id_pro: str = ""
    stripe_price_id_business: str = ""

    # Razorpay
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    razorpay_plan_id_pro: str = ""
    razorpay_plan_id_business: str = ""
    razorpay_plan_id_scale: str = ""

    # Billing general
    default_payment_provider: str = "razorpay"
    billing_currency: str = "INR"
    frontend_billing_success_url: str = "https://app.preto.ai/settings/billing?status=success"
    frontend_billing_cancel_url: str = "https://app.preto.ai/settings/billing?status=cancelled"

    # Celery
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    celery_task_always_eager: bool = False
    celery_task_track_started: bool = True
    celery_task_time_limit: int = 600
    celery_task_soft_time_limit: int = 300

    # Background Tasks
    recommendation_generation_schedule: str = "0 3 * * *"
    data_retention_days: int = 90
    prompt_retention_when_disabled_hours: int = 24

    # Monitoring
    prometheus_enabled: bool = True
    structured_logging: bool = True
    log_level: str = "INFO"

    # Application Limits
    max_api_keys_per_workspace: int = 10
    invite_link_expiry_days: int = 7
    workspace_deletion_grace_period_hours: int = 72

    # Frontend URL
    frontend_url: str = "http://localhost:3000"

    # Sentry (optional)
    sentry_dsn: str = ""

    # Pricing config
    pricing_yaml_path: str = "../preto-proxy/configs/recommendation_config.yaml"

    # PII Masking (Phase 3.1)
    # "easyocr" — higher quality, ~1-3s/image on CPU; "tesseract" — faster, ~500ms/image
    preto_pii_ocr_engine: Literal["easyocr", "tesseract"] = "easyocr"

    @model_validator(mode="after")
    def derive_celery_urls_from_redis(self) -> "Settings":
        """Derive Celery broker/backend from redis_url when still at localhost defaults."""
        if self.redis_url != "redis://localhost:6379/0":
            base = self.redis_url.rsplit("/", 1)[0]
            if self.celery_broker_url == "redis://localhost:6379/1":
                self.celery_broker_url = f"{base}/1"
            if self.celery_result_backend == "redis://localhost:6379/2":
                self.celery_result_backend = f"{base}/2"
        return self

    @property
    def is_production(self) -> bool:
        """Check if running in production."""
        return self.environment == "production"

    @property
    def is_development(self) -> bool:
        """Check if running in development."""
        return self.environment == "development"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Global settings instance
settings = get_settings()
