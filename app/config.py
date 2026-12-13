import os
import socket


class Settings:
    """Application configuration loaded strictly from environment variables."""

    @property
    def app_port(self) -> int:
        return int(os.getenv("APP_PORT", "8000"))

    @property
    def database_url(self) -> str:
        raw_url = os.getenv(
            "DATABASE_URL", "postgresql+psycopg://studi:studi@db:5432/studifoto"
        )
        if raw_url.startswith("postgresql://"):
            return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
        return raw_url

    @property
    def session_secret(self) -> str:
        return os.getenv("SESSION_SECRET", "studifoto-dev-secret-change-in-prod")

    @property
    def session_backend(self) -> str:
        return os.getenv("SESSION_BACKEND", "memory").strip().lower()

    @property
    def redis_url(self) -> str:
        return os.getenv("REDIS_URL", "redis://localhost:6379/0")

    @property
    def session_ttl_seconds(self) -> int:
        return int(os.getenv("SESSION_TTL_SECONDS", str(86400 * 7)))

    @property
    def instance_id(self) -> str:
        return os.getenv("INSTANCE_ID", socket.gethostname())

    @property
    def git_sha(self) -> str:
        return os.getenv("GIT_SHA", "dev")

    @property
    def max_upload_bytes(self) -> int:
        return int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))

    @property
    def storage_account_url(self) -> str:
        return os.getenv("STORAGE_ACCOUNT_URL", "").strip().rstrip("/")

    @property
    def storage_container_name(self) -> str:
        return os.getenv("STORAGE_CONTAINER_NAME", "photos").strip() or "photos"

    @property
    def blob_serve_mode(self) -> str:
        return os.getenv("BLOB_SERVE_MODE", "sas").strip().lower()

    @property
    def blob_sas_ttl_minutes(self) -> int:
        return int(os.getenv("BLOB_SAS_TTL_MINUTES", "5"))

    @property
    def feed_cache_enabled(self) -> bool:
        raw = os.getenv("FEED_CACHE_ENABLED", "auto").strip().lower()
        if raw in ("1", "true", "yes", "on"):
            return True
        if raw in ("0", "false", "no", "off"):
            return False
        return self.session_backend == "redis"

    @property
    def feed_cache_ttl_seconds(self) -> int:
        return int(os.getenv("FEED_CACHE_TTL_SECONDS", "60"))


settings = Settings()
