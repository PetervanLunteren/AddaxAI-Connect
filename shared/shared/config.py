"""
Configuration management using Pydantic Settings

Loads configuration from environment variables with validation.
Crashes if required variables are missing (explicit configuration principle).
"""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.

    All settings are required unless explicitly marked Optional.
    System will crash on startup if required settings are missing.
    """

    # Database
    database_url: str

    # Redis
    redis_url: str

    # MinIO
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_secure: bool = False

    # JWT (API only)
    jwt_secret: Optional[str] = None
    jwt_algorithm: str = "HS256"
    jwt_expiration_hours: int = 24

    # CORS (API only). Comma-separated origins. Unset means no cross-origin
    # access at all: the browser reaches the API on the same origin through
    # nginx, and local vite goes through its own proxy.
    cors_origins: Optional[str] = None

    # ML Models
    detection_model_path: Optional[str] = None     # workers only

    # FTPS (ingestion only)
    ftps_upload_dir: Optional[str] = None

    # Email (API only)
    mail_server: Optional[str] = None
    mail_port: Optional[int] = None
    mail_username: Optional[str] = None
    mail_password: Optional[str] = None
    mail_from: Optional[str] = None
    domain_name: Optional[str] = None  # For constructing verification links
    # False on a server deployed with enable_ssl: false. Decides http or
    # https in every link the server sends. See app_url.
    enable_ssl: bool = True
    # The address of a separate app for project viewers, "https://..." without
    # a path. Empty on a normal server, where viewers use the web app too.
    # See viewer_url.
    viewer_app_url: str = ""

    # Sensing Clues (API and notifications-sensingclues). One address per
    # server; the posting account and group stay per project. Dev overrides
    # this to central-test.
    sensingclues_base_url: str = "https://central.sensingclues.org/v1/"

    # WildlifeNL (API and notifications-wildlifenl). One address per server,
    # the account stays per project. Dev, and a server in a WildlifeNL
    # pilot, override this to their test API.
    wildlifenl_base_url: str = "https://live-api-wildlifenl.uu.nl"

    # API (for internal service-to-service communication)
    api_host: Optional[str] = "api:8000"  # Internal API endpoint for workers

    # Logging
    log_level: str = "INFO"
    log_format: str = "json"  # "json" or "text" (text for human-readable dev logs)
    # "production" or "development". Defaults to production on purpose: a
    # server that never sets it must keep notifying, because a silent
    # production server is worse than a chatty dev one. See shared/notify_guard.
    environment: str = "production"

    # Who a development server is still allowed to notify. Comma separated.
    # Ignored entirely on production. See shared/notify_guard.py.
    dev_notify_emails: str = ""
    dev_notify_chat_ids: str = ""

    # Demo
    demo_mode: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        """CORS_ORIGINS as a list, without blanks. Empty when unset."""
        return [o.strip() for o in (self.cors_origins or "").split(",") if o.strip()]

    def app_url(self, path: str = "") -> str:
        """Address of a page in the web app, for emails and messages.
        The one place that builds such a link."""
        if not self.domain_name:
            raise ValueError("DOMAIN_NAME is not set, cannot build a link to the web app")
        scheme = "https" if self.enable_ssl else "http"
        return f"{scheme}://{self.domain_name}{path}"

    def viewer_url(self, path: str = "") -> str:
        """Address of a page for a project viewer: in the viewer app when the
        server has one (VIEWER_APP_URL), else in the web app. Only for pages
        the viewer app has too: /login, /register and /reset-password."""
        if self.viewer_app_url:
            return f"{self.viewer_app_url.rstrip('/')}{path}"
        return self.app_url(path)

    class Config:
        env_file = ".env"
        case_sensitive = False


def get_settings() -> Settings:
    """
    Get application settings.

    Crashes loudly if required configuration is missing.
    """
    return Settings()
