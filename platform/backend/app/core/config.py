"""Application settings, read from the environment (see docs/configuration.md)."""

import base64
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    env: Literal["development", "test", "production"] = "production"
    app_name: str = "nexusHome"
    # Set by the image build (`APP_VERSION` build arg) and reported by /api/health.
    app_version: str = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Built frontend served by the API (the production image copies it here); absent in development.
    static_dir: str = "/app/static"
    database_url: str = "postgresql+asyncpg://app:app@db:5432/app"

    # Sessions
    # Signs access tokens. Production refuses this default (T010).
    secret_key: str = "change-me"  # noqa: S105 - placeholder, not a credential
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    # A refresh token presented again within this window after its rotation (parallel requests
    # from two tabs) is refused without revoking the session; later reuse revokes the family.
    refresh_reuse_grace_seconds: int = 10
    cookie_secure: bool = True  # false only for deployments served over plain HTTP
    bcrypt_rounds: int = 12

    # Public address of the app, used in emails
    site_url: str = "http://localhost:15173"

    # Email. The server is set in Settings (table email_settings, app/emails/settings.py);
    # these SMTP_* / EMAIL_FROM values are legacy: they only seed an empty table (an upgrade, a
    # fresh dev or e2e database). EMAIL_BACKEND=memory keeps messages in memory (tests).
    email_backend: Literal["smtp", "memory"] = "smtp"
    email_from: str = "nexusHome <no-reply@example.com>"
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_tls: Literal["none", "starttls", "ssl"] = "starttls"
    smtp_timeout_seconds: float = 10

    # Login
    allow_self_signup: bool = False  # anyone can create an account (it starts without permissions)
    otp_minutes: int = 10
    otp_max_attempts: int = 5
    lockout_attempts: int = 5  # failed passwords within lockout_minutes lock password login
    lockout_minutes: int = 15
    unverified_signup_days: int = 7  # sign-ups never confirmed with a code are deleted after this
    block_disposable_email: bool = True
    disposable_email_extra_domains: str = ""  # comma-separated
    disposable_email_allow_domains: str = ""  # comma-separated

    # Rate limits (in memory, per process) and the proxies whose X-Forwarded-For is trusted
    rate_limit_enabled: bool = True
    trusted_proxies: str = ""  # comma-separated IPs or CIDRs

    # First administrator, created at start-up when no admin exists
    admin_email: str | None = None
    admin_password: str | None = None

    # Devices
    # Fernet key for the device tokens at rest (url-safe base64 of 32 bytes). Production refuses
    # this development default; losing the key means re-entering every device token.
    device_token_key: str = "w8okSphRDml6-rycgRvw2UAF5b4bdrWFKXFg4HpCNl8="  # noqa: S105 - dev key
    device_timeout_s: float = 3.0  # per request to a board
    # Discovery: comma-separated IPv4 CIDRs (at most 1024 addresses in all), probes at once, timeout
    scan_ranges: str = "10.1.2.0/23"
    scan_concurrency: int = Field(default=64, ge=1, le=256)
    scan_timeout_s: float = Field(default=1.5, gt=0, le=10)
    # Polling: GET /state this often; offline after this many failed polls, then polled more slowly
    poll_interval_s: float = Field(default=2.0, ge=0.5, le=60)
    poll_offline_after: int = Field(default=3, ge=1, le=100)
    poll_offline_interval_s: float = Field(default=5.0, ge=0.5, le=600)
    # A board that pushes its state to this platform (firmware 2.1.0+) is only read this often
    heartbeat_s: float = Field(default=60.0, ge=10, le=600)
    # History: days events are kept, and how often each online device's log is read at least
    event_retention_days: int = Field(default=365, ge=1, le=3650)
    log_read_every_s: float = Field(default=60.0, ge=5, le=3600)

    # Firmware: the repository whose `<type>-v<version>` releases the app installs (public: no
    # token), how often it is checked, and where the files are kept (a volume).
    github_repo: str = "cibrandocampo/nexus-home"
    github_api_url: str = "https://api.github.com"
    firmware_check_hours: float = Field(default=6, ge=1, le=168)  # the scheduler turns hourly
    firmware_dir: str = "/data/firmware"
    firmware_max_bytes: int = 1_048_576  # a .ota or .bin upload; the UNO R4 has 256 KB of flash
    # The app's address as the boards reach it (`http://10.1.1.20:8000`): they download updates from
    # it. Empty: updates are refused (409 device_base_url_missing); nothing else needs it.
    device_base_url: str = Field(
        default="", max_length=48, pattern=r"^(http://[A-Za-z0-9.-]+(:[0-9]{1,5})?)?$"
    )


DEFAULT_SECRET_KEY = Settings.model_fields["secret_key"].default
DEFAULT_DEVICE_TOKEN_KEY = Settings.model_fields["device_token_key"].default
MIN_SECRET_BYTES = 32


def production_problems(settings: Settings) -> list[str]:
    """What makes these settings unsafe to run in production (empty outside production)."""
    if settings.env != "production":
        return []
    problems = []
    if settings.secret_key == DEFAULT_SECRET_KEY:
        problems.append("SECRET_KEY is the default placeholder")
    elif len(settings.secret_key.encode()) < MIN_SECRET_BYTES:
        problems.append(f"SECRET_KEY is shorter than {MIN_SECRET_BYTES} bytes")
    if settings.device_token_key == DEFAULT_DEVICE_TOKEN_KEY:
        problems.append("DEVICE_TOKEN_KEY is the development key")
    elif not _valid_fernet_key(settings.device_token_key):
        problems.append("DEVICE_TOKEN_KEY is not a Fernet key (url-safe base64 of 32 bytes)")
    return problems


def _valid_fernet_key(key: str) -> bool:
    try:
        return len(base64.urlsafe_b64decode(key.encode())) == 32 and len(key) == 44
    except ValueError:
        return False


def ensure_production_ready(settings: Settings) -> None:
    problems = production_problems(settings)
    if problems:
        raise RuntimeError(
            "Refusing to start in production: "
            + "; ".join(problems)
            + ". Set a long random SECRET_KEY (for example: openssl rand -hex 32) and a new"
            + " DEVICE_TOKEN_KEY (openssl rand -base64 32 | tr '+/' '-_');"
            + " see docs/configuration.md."
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
