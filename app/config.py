from dataclasses import dataclass, field
import os
import re
from pathlib import Path
from urllib.parse import urlsplit


BASE_DIR = Path(__file__).resolve().parent.parent


RESERVED_PREFIXES = ("admin", "api", "assets", "media", "files", "page-media", "payment", "recover",
                     "verify", "support", "health", "login", "favicon")


RESERVED_SEGMENTS = {"c", "video"}


def _admin_path(raw):
    raw = raw.strip()
    return "/" + raw if raw and not raw.startswith("/") else raw


@dataclass(frozen=True)
class Settings:
    app_mode: str = "demo"
    app_url: str = "http://localhost:8000"
    database_path: Path = BASE_DIR / "data/paiddrive.sqlite3"
    content_root: Path = BASE_DIR / "content"
    mail_mode: str = "file"
    mail_file_dir: Path = BASE_DIR / "data/outbox"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = field(default="", repr=False)
    smtp_from: str = ""
    smtp_starttls: bool = True
    zpay_base_url: str = ""
    zpay_pid: str = ""
    zpay_key: str = field(default="", repr=False)
    zpay_pay_type: str = "alipay"
    session_days: int = 90
    support_qr_path: Path | None = None
    run_background_jobs: bool = True
    admin_path: str = ""
    admin_username: str = ""
    admin_password: str = field(default="", repr=False)
    companion_api_url: str = ""
    companion_api_key: str = field(default="", repr=False)
    companion_model: str = ""

    @classmethod
    def from_env(cls):
        mode = os.getenv("APP_MODE", "demo").lower()
        return cls(
            app_mode=mode,
            app_url=os.getenv("APP_URL", "http://localhost:8000").rstrip("/"),
            database_path=Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "data/paiddrive.sqlite3"))),
            content_root=Path(os.getenv("CONTENT_ROOT", str(BASE_DIR / "content"))),
            mail_mode=os.getenv("MAIL_MODE", "file" if mode == "demo" else "disabled").lower(),
            mail_file_dir=Path(os.getenv("MAIL_FILE_DIR", str(BASE_DIR / "data/outbox"))),
            smtp_host=os.getenv("SMTP_HOST", ""),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER", ""),
            smtp_password=os.getenv("SMTP_PASSWORD", ""),
            smtp_from=os.getenv("SMTP_FROM", ""),
            smtp_starttls=os.getenv("SMTP_STARTTLS", "true").lower() == "true",
            zpay_base_url=os.getenv("ZPAY_BASE_URL", "").rstrip("/"),
            zpay_pid=os.getenv("ZPAY_PID", ""),
            zpay_key=os.getenv("ZPAY_KEY", ""),
            zpay_pay_type=os.getenv("ZPAY_PAY_TYPE", "alipay").lower(),
            session_days=int(os.getenv("SESSION_DAYS", "90")),
            support_qr_path=Path(os.environ["SUPPORT_QR_PATH"]) if os.getenv("SUPPORT_QR_PATH") else None,
            admin_path=_admin_path(os.getenv("ADMIN_PATH", "")),
            admin_username=os.getenv("ADMIN_USERNAME", "").strip(),
            admin_password=os.getenv("ADMIN_PASSWORD", ""),
            companion_api_url=os.getenv("COMPANION_API_URL", "").strip().rstrip("/"),
            companion_api_key=os.getenv("COMPANION_API_KEY", "").strip(),
            companion_model=os.getenv("COMPANION_MODEL", "").strip(),
        )

    def validate(self):
        if self.app_mode not in {"demo", "live"}:
            raise ValueError("APP_MODE must be demo or live")
        if self.mail_mode not in {"file", "smtp", "disabled"}:
            raise ValueError("MAIL_MODE must be file, smtp or disabled")
        origin = urlsplit(self.app_url)
        if origin.scheme not in {"http", "https"} or not origin.netloc or origin.username or origin.query or origin.fragment or origin.path not in {"", "/"}:
            raise ValueError("APP_URL must be the site's public origin, without a path or credentials")
        if not 1 <= self.session_days <= 365:
            raise ValueError("SESSION_DAYS must be between 1 and 365")
        if self.app_mode == "live":
            if origin.scheme != "https":
                raise ValueError("Live mode requires an HTTPS APP_URL")
            gateway = urlsplit(self.zpay_base_url)
            if gateway.scheme != "https" or not gateway.netloc or gateway.username or gateway.query or gateway.fragment:
                raise ValueError("Live mode requires your ZPAY_BASE_URL with HTTPS")
            if not self.zpay_pid or not self.zpay_key:
                raise ValueError("Live mode requires ZPAY_PID and ZPAY_KEY")
            # Alipay is the only channel enabled on this merchant (as in soccer-match-analyzer).
            if self.zpay_pay_type != "alipay":
                raise ValueError("ZPAY_PAY_TYPE must be alipay")
            if self.mail_mode == "file":
                raise ValueError("File email is demo-only; use SMTP or disable email in live mode")
        if self.mail_mode == "smtp":
            if not self.smtp_host or not self.smtp_from:
                raise ValueError("SMTP_HOST and SMTP_FROM are required for SMTP email")
            if not self.smtp_starttls and self.smtp_port != 465:
                raise ValueError("SMTP must use STARTTLS, or port 465 for implicit TLS")
        if self.admin_path:
            # Unguessable, and must not shadow or resemble a public route such as /c/{slug} or /api.
            first = self.admin_path[1:].split("/")[0].lower()
            if (not re.fullmatch(r"(/[A-Za-z0-9_-]+)+", self.admin_path) or not 8 <= len(self.admin_path) - 1 <= 64
                    or first in RESERVED_SEGMENTS or first.startswith(RESERVED_PREFIXES)):
                raise ValueError("ADMIN_PATH must be 8-64 letters, digits, '-', '_' (segments split by '/'), "
                                 "and must not start like a public route")
        if bool(self.admin_username) != bool(self.admin_password):
            raise ValueError("Set ADMIN_USERNAME and ADMIN_PASSWORD together")
        if self.admin_username:
            if not self.admin_path:
                raise ValueError("ADMIN_USERNAME/ADMIN_PASSWORD need ADMIN_PATH, or the login page does not exist")
            if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", self.admin_username):
                raise ValueError("ADMIN_USERNAME must be 3-32 letters, digits, '.', '_' or '-'")
            if len(self.admin_password) < 12:
                raise ValueError("ADMIN_PASSWORD must be at least 12 characters")
        companion = (self.companion_api_url, self.companion_api_key, self.companion_model)
        if any(companion):
            if not all(companion):
                raise ValueError("Set COMPANION_API_URL, COMPANION_API_KEY and COMPANION_MODEL together")
            provider = urlsplit(self.companion_api_url)
            if provider.scheme != "https" or not provider.netloc or provider.username or provider.query or provider.fragment:
                raise ValueError("COMPANION_API_URL must be the provider's HTTPS address")
        if self.support_qr_path and not self.support_qr_path.is_file():
            raise ValueError("SUPPORT_QR_PATH does not point to a file")

    @property
    def email_enabled(self):
        return self.mail_mode != "disabled"
