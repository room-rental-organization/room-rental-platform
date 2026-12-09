from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    database_url: str
    inventory_lifecycle_enabled: bool = False
    strict_publication_enabled: bool = False
    jwt_secret_key: SecretStr | None = None
    access_token_expire_minutes: int = Field(default=30, gt=0)
    rental_interest_expiry_days: int = Field(default=90, gt=0)
    rental_interest_max_submissions_per_day: int = Field(default=20, gt=0)
    trust_verification_max_submissions_per_day: int = Field(default=5, gt=0)
    verification_pending_expiry_days: int = Field(default=90, gt=0)
    verification_validity_days: int = Field(default=365, gt=0)
    verification_evidence_retention_days: int = Field(default=30, gt=0)
    report_max_submissions_per_day: int = Field(default=10, gt=0)
    abuse_repeated_reports_threshold: int = Field(default=3, gt=1)
    abuse_repeated_reports_window_minutes: int = Field(default=1440, gt=0)
    abuse_listing_activity_threshold: int = Field(default=8, gt=1)
    abuse_listing_activity_window_minutes: int = Field(default=60, gt=0)
    abuse_failed_login_threshold: int = Field(default=5, gt=1)
    abuse_failed_login_window_minutes: int = Field(default=15, gt=0)
    abuse_frequent_enquiries_threshold: int = Field(default=8, gt=1)
    abuse_frequent_enquiries_window_minutes: int = Field(default=60, gt=0)
    abuse_duplicate_enquiries_threshold: int = Field(default=3, gt=1)
    abuse_duplicate_enquiries_window_minutes: int = Field(default=60, gt=0)
    abuse_contact_share_threshold: int = Field(default=3, gt=1)
    abuse_contact_share_window_minutes: int = Field(default=60, gt=0)
    abuse_admin_activity_threshold: int = Field(default=30, gt=1)
    abuse_admin_activity_window_minutes: int = Field(default=15, gt=0)
    support_max_submissions_per_day: int = Field(default=5, gt=0)
    notification_worker_poll_interval_seconds: int = Field(default=5, gt=0)
    notification_max_attempts: int = Field(default=3, gt=0)
    notification_retry_base_delay_seconds: int = Field(default=30, gt=0)
    notification_retry_max_delay_seconds: int = Field(default=900, gt=0)
    notification_processing_timeout_seconds: int = Field(
        default=1800,
        gt=0,
    )
    notification_worker_heartbeat_timeout_seconds: int = Field(
        default=60,
        gt=0,
    )
    cors_allowed_origins: str = (
        "http://127.0.0.1:5173,http://localhost:5173,"
        "http://127.0.0.1:5174,http://localhost:5174"
    )
    cloudinary_cloud_name: str | None = None
    cloudinary_api_key: str | None = None
    cloudinary_api_secret: SecretStr | None = None
    whatsapp_access_token: SecretStr | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_phone_encryption_key: SecretStr | None = None
    whatsapp_phone_lookup_key: SecretStr | None = None
    verification_evidence_encryption_key: SecretStr | None = None
    whatsapp_graph_api_version: str = "v23.0"
    whatsapp_template_language: str = "en_US"
    whatsapp_verification_template_name: str = "rental_phone_verification"
    whatsapp_message_template_name: str = "rental_message_notification"
    whatsapp_room_alert_template_name: str = "room_rental_new_listing_alert"
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    groq_max_tokens: int = Field(default=1024, gt=0)
    google_maps_server_api_key: SecretStr | None = None
    inception_api_key: SecretStr | None = None
    inception_base_url: str = "https://api.inceptionlabs.ai/v1"
    inception_model: str = "mercury-3"
    inception_max_tokens: int = Field(default=1024, gt=0)
    inception_max_retries: int = Field(default=2, ge=0)
    inception_backoff_base_seconds: float = Field(default=1, gt=0)
    inception_backoff_max_seconds: float = Field(default=8, gt=0)
    llm_call_timeout_seconds: float = Field(default=20, gt=0)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()