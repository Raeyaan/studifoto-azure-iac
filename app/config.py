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


settings = Settings()
