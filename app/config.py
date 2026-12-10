"""Configuration module for AI Legal Property Document Analyzer – Tamil Nadu.
Loads environment variables and sets up centralized application configuration and logging.
"""

import os
import re
import logging
from pathlib import Path
from typing import Any
from dotenv import load_dotenv

# Base directory (project root)
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment-specific .env.<APP_ENV> if present, falling back to root .env
_requested_env = os.getenv("APP_ENV", "").strip().lower()
if _requested_env and (BASE_DIR / f".env.{_requested_env}").exists():
    load_dotenv(dotenv_path=BASE_DIR / f".env.{_requested_env}")
elif (BASE_DIR / ".env").exists():
    load_dotenv(dotenv_path=BASE_DIR / ".env")
else:
    load_dotenv()

_AADHAAR_RE = re.compile(r"\b(\d{4})[\s\-]?(\d{4})[\s\-]?(\d{4})\b")
_PAN_RE = re.compile(r"\b([A-Z]{5})(\d{4})([A-Z])\b")
_SECRET_RE = re.compile(
    r"(?:sk-[A-Za-z0-9\-_]{12,}|AIza[0-9A-Za-z\-_]{20,}|Bearer\s+[A-Za-z0-9\-_.]{12,})"
)


def sanitize_sensitive_text(value: Any) -> Any:
    """Redact API keys/Bearer tokens and mask Aadhaar/PAN numbers in logs, audits, and reports."""
    if not isinstance(value, str):
        return value
    cleaned = _SECRET_RE.sub("[REDACTED_SECRET]", value)
    cleaned = _AADHAAR_RE.sub(r"XXXX-XXXX-\3", cleaned)
    cleaned = _PAN_RE.sub(r"XXXXX\2\3", cleaned)
    return cleaned


class _SensitiveDataFilter(logging.Filter):
    """Logging filter that redacts secrets and PII before records hit console or app.log."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = sanitize_sensitive_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(sanitize_sensitive_text(a) for a in record.args)
            elif isinstance(record.args, dict):
                record.args = {k: sanitize_sensitive_text(v) for k, v in record.args.items()}
        return True


# Application Settings
APP_NAME: str = os.getenv("APP_NAME", "AI Legal Property Document Analyzer – Tamil Nadu")
APP_ENV: str = os.getenv("APP_ENV", "development")
_DEFAULT_DEV_SECRET = "dev-secret-key-tamil-nadu-property-analyzer-2026"
SECRET_KEY: str = os.getenv("SECRET_KEY", _DEFAULT_DEV_SECRET)

# Database Configuration
# Default to SQLite database located in project root if not configured
_default_sqlite_path = BASE_DIR / "tn_legal_property.db"
DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{_default_sqlite_path.as_posix()}")

# File Storage Configuration
_storage_dir_raw = os.getenv("STORAGE_DIR", "./storage/originals")
if os.path.isabs(_storage_dir_raw):
    STORAGE_DIR: Path = Path(_storage_dir_raw).resolve()
else:
    STORAGE_DIR: Path = (BASE_DIR / _storage_dir_raw).resolve()

# Ensure storage directory exists
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

# Legal Knowledge Base & ChromaDB Storage (Phase 7)
LEGAL_KB_DIR: Path = (BASE_DIR / "storage" / "legal_kb").resolve()
LEGAL_KB_DIR.mkdir(parents=True, exist_ok=True)

CHROMA_DB_DIR: Path = (BASE_DIR / "storage" / "chroma_legal_kb").resolve()
CHROMA_DB_DIR.mkdir(parents=True, exist_ok=True)

# Generated Translated PDFs Storage
_trans_storage_raw = os.getenv("TRANSLATED_PDF_STORAGE_DIR", "./storage/translated_pdfs")
if os.path.isabs(_trans_storage_raw):
    TRANSLATED_PDF_STORAGE_DIR: Path = Path(_trans_storage_raw).resolve()
else:
    TRANSLATED_PDF_STORAGE_DIR: Path = (BASE_DIR / _trans_storage_raw).resolve()

TRANSLATED_PDF_STORAGE_DIR.mkdir(parents=True, exist_ok=True)

# Isolated temporary processing workspace (cleaned on completion)
_temp_proc_raw = os.getenv("TEMP_PROCESSING_DIR", "./storage/tmp_isolated")
if os.path.isabs(_temp_proc_raw):
    TEMP_PROCESSING_DIR: Path = Path(_temp_proc_raw).resolve()
else:
    TEMP_PROCESSING_DIR: Path = (BASE_DIR / _temp_proc_raw).resolve()
TEMP_PROCESSING_DIR.mkdir(parents=True, exist_ok=True)

# Authentication & Session Hardening (Phase 12)
SESSION_TTL_MINUTES: int = int(os.getenv("SESSION_TTL_MINUTES", "480"))
MAX_LOGIN_ATTEMPTS: int = int(os.getenv("MAX_LOGIN_ATTEMPTS", "5"))
LOGIN_LOCKOUT_MINUTES: int = int(os.getenv("LOGIN_LOCKOUT_MINUTES", "15"))


def get_database_architecture_assessment() -> dict[str, str]:
    """Evaluate active database backend suitability for current APP_ENV."""
    is_sqlite = DATABASE_URL.startswith("sqlite")
    env_l = APP_ENV.lower()
    if is_sqlite and env_l in {"pilot", "production"}:
        return {
            "backend": "SQLite",
            "status": "LIMITED_CONCURRENCY",
            "recommendation": (
                "SQLite supports controlled single-node pilot testing (<=5 concurrent officers) with WAL mode, "
                "but multi-user production deployment MUST migrate to PostgreSQL via DATABASE_URL for row-level "
                "locking, connection pooling, and automated point-in-time backups."
            ),
        }
    if is_sqlite:
        return {
            "backend": "SQLite",
            "status": "SUITABLE_FOR_DEV_AND_SINGLE_NODE_PILOT",
            "recommendation": "Suitable for development, testing, and controlled single-node pilot. Migrate to PostgreSQL before multi-user scaling.",
        }
    return {
        "backend": "PostgreSQL / External RDBMS",
        "status": "PRODUCTION_READY_ENGINE",
        "recommendation": "Multi-user transactional database engine active.",
    }

# Upload Restrictions
MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "25"))
MAX_UPLOAD_SIZE_BYTES: int = MAX_UPLOAD_SIZE_MB * 1024 * 1024
ALLOWED_EXTENSIONS: list[str] = [
    ext.strip().lower().lstrip(".")
    for ext in os.getenv("ALLOWED_EXTENSIONS", "pdf,jpg,jpeg,png").split(",")
    if ext.strip()
]

# Supported MIME types mapping
MIME_TYPE_MAPPING: dict[str, list[str]] = {
    "pdf": ["application/pdf"],
    "jpg": ["image/jpeg"],
    "jpeg": ["image/jpeg"],
    "png": ["image/png"],
}

# OCR Quality Control & Confidence Settings
DEFAULT_OCR_CONFIDENCE_THRESHOLD: float = float(
    os.getenv("OCR_CONFIDENCE_THRESHOLD", "75.0")
)

# Translation Engine Configuration (Phase 3)
TRANSLATION_PROVIDER: str = os.getenv("TRANSLATION_PROVIDER", "openai").lower()
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
TRANSLATION_MODEL: str = os.getenv("TRANSLATION_MODEL", "gpt-4o-mini").strip()
TRANSLATION_TEMPERATURE: float = float(os.getenv("TRANSLATION_TEMPERATURE", "0.0"))
TRANSLATION_TIMEOUT_SECONDS: int = int(os.getenv("TRANSLATION_TIMEOUT_SECONDS", "30"))

_OPENAI_PLACEHOLDERS = {"", "your-openai-api-key-here", "none", "null", "changeme"}


def is_openai_configured() -> bool:
    """Return True when a non-placeholder OpenAI API key is configured in environment/.env."""
    key = (os.getenv("OPENAI_API_KEY") or OPENAI_API_KEY or "").strip()
    return key.lower() not in _OPENAI_PLACEHOLDERS and len(key) >= 12


def get_openai_config() -> dict[str, Any]:
    """Return standardized OpenAI endpoint configuration for service providers."""
    return {
        "api_key": (os.getenv("OPENAI_API_KEY") or OPENAI_API_KEY or "").strip(),
        "base_url": (os.getenv("OPENAI_BASE_URL") or OPENAI_BASE_URL).strip(),
        "model": (os.getenv("TRANSLATION_MODEL") or TRANSLATION_MODEL).strip(),
        "temperature": float(os.getenv("TRANSLATION_TEMPERATURE", str(TRANSLATION_TEMPERATURE))),
        "timeout": int(os.getenv("TRANSLATION_TIMEOUT_SECONDS", str(TRANSLATION_TIMEOUT_SECONDS))),
        "provider": (os.getenv("TRANSLATION_PROVIDER") or TRANSLATION_PROVIDER).strip().lower(),
    }


def get_openai_status_summary() -> dict[str, Any]:
    """Return non-secret OpenAI configuration diagnostics (never includes API key characters)."""
    cfg = get_openai_config()
    return {
        "api_key_configured": is_openai_configured(),
        "translation_provider": cfg["provider"],
        "base_url": cfg["base_url"],
        "model": cfg["model"],
        "temperature": cfg["temperature"],
        "timeout_seconds": cfg["timeout"],
    }



# Logging Configuration
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FILE: str = os.getenv("LOG_FILE", str(BASE_DIR / "app.log"))

def setup_logging() -> logging.Logger:
    """Configure centralized application logging."""
    logger = logging.getLogger("tn_legal_app")
    logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))

    # Prevent duplicate handlers on reloads
    if not logger.handlers:
        sensitive_filter = _SensitiveDataFilter()
        formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] [%(name)s:%(lineno)d] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        # Console Handler
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.addFilter(sensitive_filter)
        logger.addHandler(console_handler)

        # File Handler
        try:
            file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
            file_handler.setFormatter(formatter)
            file_handler.addFilter(sensitive_filter)
            logger.addHandler(file_handler)
        except Exception as e:
            console_handler.setLevel(logging.WARNING)
            logger.warning(f"Could not initialize file logging handler at {LOG_FILE}: {e}")

    return logger

logger = setup_logging()
if APP_ENV.lower() != "development" and SECRET_KEY == _DEFAULT_DEV_SECRET:
    logger.warning("SECURITY WARNING: Default development SECRET_KEY is active outside development environment.")
