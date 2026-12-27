from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_env: str = "development"
    log_level: str = "INFO"
    port: int = 8000

    # Database
    database_url: str = "sqlite+aiosqlite:///./dellivery_dev.db"

    # TMS
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    default_tms_api_key: str = ""
    tms_rpm_limit: int = 30
    tms_max_retries: int = 5
    tms_timeout_seconds: float = 12.0
    tms_pincode_cache_ttl_seconds: int = 86400

    # Security
    key_encryption_secret: str = "dev-insecure-change-me-in-production"
    tms_webhook_secret: str = ""  # Optional HMAC-SHA256 secret for X-TMS-Signature on /webhooks/tms

    # LLM (Gemini REST API)
    gemini_api_key: str = ""
    gemini_models: str = "gemini-3.1-flash-lite,gemini-flash-lite-latest,gemini-2.5-flash,gemini-flash-latest"
    llm_timeout_seconds: float = 6.0
    llm_temperature: float = 0.1
    usd_to_inr: float = 86.0

    # Eval hooks & Ops policy
    eval_hooks_enabled: bool = True
    default_ops_contact: str = "support@dellivery.example"
    reminder_after_seconds: int = 7200
    max_reminders: int = 1
    ops_desk_name: str = "Gurugram NDR Desk"
    auto_poll_interval_seconds: int = 0
    outbox_retry_interval_seconds: int = 0
    allow_local_demo_fallback: bool = True

    @property
    def gemini_model_list(self) -> List[str]:
        return [m.strip() for m in self.gemini_models.split(",") if m.strip()]

    @property
    def async_database_url(self) -> str:
        """Normalize postgres:// or postgresql:// URLs to postgresql+asyncpg:// and strip libpq-only params."""
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        url = self.database_url.strip()
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql://") and "+asyncpg" not in url:
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        if url.startswith("postgresql+asyncpg://"):
            parts = urlsplit(url)
            q = parse_qsl(parts.query, keep_blank_values=True)
            new_q = []
            for k, v in q:
                if k == "sslmode":
                    new_q.append(("ssl", v))
                elif k in ("channel_binding", "pgbouncer"):
                    continue
                else:
                    new_q.append((k, v))
            if new_q != q:
                url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(new_q), parts.fragment))
        return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
