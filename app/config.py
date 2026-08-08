from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", protected_namespaces=()
    )

    # Replicate
    replicate_api_token: str = ""
    replicate_model: str = "nightmareai/real-esrgan"
    replicate_model_version: str = ""  # empty = resolve latest at startup

    # This backend's public HTTPS URL (used to build the Replicate webhook).
    # Empty in local dev -> webhook disabled, background poller reconciles jobs.
    public_base_url: str = ""

    # Storage (local filesystem for Phase 1)
    storage_dir: str = "./storage"

    # Upload validation
    max_upload_mb: int = 10
    allowed_content_types: str = "image/jpeg,image/png,image/webp"
    max_image_dimension: int = 6000

    # Retention / cleanup
    file_ttl_minutes: int = 60
    cleanup_interval_seconds: int = 300

    # Rate limiting (per client IP)
    rate_limit_per_minute: int = 20

    # Replicate polling + timeouts
    poll_interval_seconds: int = 3
    request_timeout_seconds: int = 60

    # Webhook signature timestamp tolerance
    webhook_tolerance_seconds: int = 300

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    cors_allow_origins: str = "*"

    @property
    def allowed_types(self) -> set[str]:
        return {t.strip() for t in self.allowed_content_types.split(",") if t.strip()}

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
