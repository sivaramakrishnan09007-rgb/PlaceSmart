"""Configuration objects for Place Smart.

The active configuration is selected by the ``FLASK_CONFIG`` environment
variable (``development`` | ``testing`` | ``production``).

Database selection order:
  1. ``DATABASE_URL``                -> used verbatim (MySQL 8 / PyMySQL preferred)
  2. ``USE_SQLITE=1``                -> local SQLite file (development convenience)
  3. individual ``MYSQL_*`` values   -> assembled into a mysql+pymysql URL
"""

import os
from datetime import timedelta
from urllib.parse import quote_plus

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _resolve_upload_dir(raw: str) -> str:
    """Uploads must be an absolute path outside ``static/``."""
    path = raw or "uploads"
    if not os.path.isabs(path):
        path = os.path.join(BASE_DIR, path)
    return os.path.abspath(path)


def build_database_uri() -> str:
    url = (os.environ.get("DATABASE_URL") or "").strip()
    if url:
        return url
    mysql_host = (os.environ.get("MYSQL_HOST") or "").strip()
    if _env_bool("USE_SQLITE", False) or not mysql_host:
        os.makedirs(INSTANCE_DIR, exist_ok=True)
        return "sqlite:///" + os.path.join(INSTANCE_DIR, "place_smart_dev.db").replace("\\", "/")

    user = quote_plus(os.environ.get("MYSQL_USER", "root"))
    password = quote_plus(os.environ.get("MYSQL_PASSWORD", ""))
    host = mysql_host
    port = os.environ.get("MYSQL_PORT", "3306")
    name = os.environ.get("MYSQL_DATABASE", "place_smart")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4"


class BaseConfig:
    # --- Core -------------------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY", "insecure-development-key-change-me")
    JSON_SORT_KEYS = False

    # --- Database ---------------------------------------------------------
    SQLALCHEMY_DATABASE_URI = None  # filled by subclasses
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}

    # --- Session / auth ---------------------------------------------------
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_NAME = "place_smart_session"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_DURATION = timedelta(days=7)

    LOGIN_MAX_ATTEMPTS = _env_int("LOGIN_MAX_ATTEMPTS", 5)
    LOGIN_LOCKOUT_MINUTES = _env_int("LOGIN_LOCKOUT_MINUTES", 15)
    PASSWORD_RESET_TOKEN_TTL_MINUTES = _env_int("PASSWORD_RESET_TOKEN_TTL_MINUTES", 30)
    MIN_PASSWORD_LENGTH = 8
    # When True the password-reset link is shown on screen instead of emailed.
    # Only ever enabled for development/testing; production must use real mail.
    EXPOSE_RESET_LINKS = False

    # --- CSRF -------------------------------------------------------------
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = None  # tie the token lifetime to the session

    # --- Uploads ----------------------------------------------------------
    MAX_UPLOAD_MB = _env_int("MAX_UPLOAD_MB", 5)
    MAX_CONTENT_LENGTH = _env_int("MAX_UPLOAD_MB", 5) * 1024 * 1024
    UPLOAD_DIR = _resolve_upload_dir(os.environ.get("UPLOAD_DIR", "uploads"))
    RESUME_EXTENSIONS = {"pdf", "docx"}
    PROOF_EXTENSIONS = {"pdf", "docx", "png", "jpg", "jpeg"}
    # MIME types accepted per upload bucket (extension AND mime are checked).
    ALLOWED_MIME_TYPES = {
        "pdf": {"application/pdf"},
        "docx": {
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/zip",
            "application/octet-stream",
        },
        "png": {"image/png"},
        "jpg": {"image/jpeg"},
        "jpeg": {"image/jpeg"},
    }

    # --- Pagination / UI --------------------------------------------------
    ITEMS_PER_PAGE = 20
    MAX_ITEMS_PER_PAGE = 100

    # --- Scoring (defaults; the live values come from ScoreWeightVersion) --
    SCORE_COMPONENTS = ("academic", "test", "resume", "certificate", "activity")


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = build_database_uri()
    TEMPLATES_AUTO_RELOAD = True
    EXPOSE_RESET_LINKS = True  # no SMTP in local dev — surface the link instead


class TestingConfig(BaseConfig):
    TESTING = True
    DEBUG = False
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    # Werkzeug hashing is made cheap so the suite stays fast.
    PASSWORD_HASH_METHOD = "pbkdf2:sha256:1000"
    UPLOAD_DIR = os.path.join(INSTANCE_DIR, "test_uploads")
    SERVER_NAME = "localhost"
    EXPOSE_RESET_LINKS = True


class ProductionConfig(BaseConfig):
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = build_database_uri()
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    # ``app.create_app`` refuses to boot production without an explicit SECRET_KEY.


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}
