"""Application configuration via environment variables and .env."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings loaded from environment and .env file."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"

    accounting_api_url: str = "http://127.0.0.1:8080"
    accounting_api_key: str = "demo-key-1234"
    accounting_api_timeout_seconds: float = 10.0

    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'invoice_intake.db').as_posix()}"
    database_url_unpooled: str = ""

    neon_branch: str = ""
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_endpoint_url_s3: str = ""
    aws_region: str = "ap-southeast-1"
    neon_storage_bucket: str = "uploads"

    upload_dir: Path = BASE_DIR / "data" / "uploads"
    rendered_dir: Path = BASE_DIR / "data" / "rendered"
    sample_invoices_dir: Path = BASE_DIR / "invoices"
    max_upload_bytes: int = 25 * 1024 * 1024

    host: str = "127.0.0.1"
    port: int = 8000
    auto_start_accounting_api: bool = True

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith(("postgres://", "postgresql://", "postgresql+"))

    @property
    def is_object_storage_configured(self) -> bool:
        return bool(
            self.aws_access_key_id
            and not self.aws_access_key_id.startswith("your-")
            and self.aws_secret_access_key
            and not self.aws_secret_access_key.startswith("your-")
            and self.aws_endpoint_url_s3
            and "br-example" not in self.aws_endpoint_url_s3
        )

    def ensure_directories(self) -> None:
        """Create required local storage directories when using local SQLite/disk storage."""
        if not self.is_object_storage_configured:
            self.upload_dir.mkdir(parents=True, exist_ok=True)
            self.rendered_dir.mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite:///"):
            db_path_str = self.database_url.removeprefix("sqlite:///")
            if db_path_str != ":memory:":
                Path(db_path_str).parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    settings = Settings()
    settings.ensure_directories()
    return settings
