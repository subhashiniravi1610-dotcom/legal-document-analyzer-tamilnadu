"""General helper utilities for AI Legal Property Document Analyzer."""

import os
import json
import uuid
import datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any
import bcrypt
from app.utils.validators import sanitize_filename


def generate_property_reference(district: str = "TN") -> str:
    """Generate a readable, unique property reference code.
    Example: TN-CHE-20261123-7A8B
    """
    clean_dist = "".join([c for c in district if c.isalnum()]).upper()[:3] or "PRP"
    date_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    short_uid = uuid.uuid4().hex[:4].upper()
    return f"TN-{clean_dist}-{date_str}-{short_uid}"


def generate_stored_filename(original_filename: str) -> str:
    """Generate a collision-proof, secure storage filename using UUID4."""
    clean = sanitize_filename(original_filename)
    parts = clean.rsplit(".", 1)
    ext = f".{parts[1].lower()}" if len(parts) > 1 else ""
    unique_token = uuid.uuid4().hex
    return f"doc_{unique_token}{ext}"


def format_file_size(size_bytes: int) -> str:
    """Format file size in bytes to human-readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.2f} MB"


def hash_password(plain_password: str) -> str:
    """Hash password using bcrypt for secure storage."""
    salt = bcrypt.gensalt(rounds=10)
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plain password against bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


def format_timestamp(dt: datetime.datetime | None) -> str:
    """Format datetime object into clean readable string."""
    if not dt:
        return "N/A"
    return dt.strftime("%d-%b-%Y %I:%M %p")


def format_readable_datetime(val: Any) -> str:
    """Convert datetime/date object or ISO-8601 string to 'DD-Mon-YYYY HH:MM AM/PM'."""
    if not val:
        return "N/A"
    if isinstance(val, datetime.datetime):
        return val.strftime("%d-%b-%Y %I:%M %p")
    if isinstance(val, datetime.date):
        return val.strftime("%d-%b-%Y")
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return "N/A"
        try:
            dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt.strftime("%d-%b-%Y %I:%M %p")
        except Exception:
            try:
                d = datetime.date.fromisoformat(s[:10])
                return d.strftime("%d-%b-%Y")
            except Exception:
                return s
    return str(val)


def to_json_serializable(obj: Any) -> Any:
    """Recursively convert Python/SQLAlchemy objects into JSON-serializable structures.

    - datetime / date -> ISO 8601 string
    - SQLAlchemy model -> column/to_dict dictionary (recursively serialized)
    - Decimal -> float
    - Enum -> serialized value
    - Path -> str
    - dict / list / tuple / set -> recursively converted containers
    Raises TypeError for unrelated custom objects without structured representations.
    """
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, Enum):
        return to_json_serializable(obj.value)
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): to_json_serializable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_json_serializable(item) for item in obj]
    if hasattr(obj, "to_dict") and callable(obj.to_dict):
        return to_json_serializable(obj.to_dict())
    if hasattr(obj, "__table__"):
        return {
            col.name: to_json_serializable(getattr(obj, col.name))
            for col in obj.__table__.columns
        }
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def safe_json_dumps(obj: Any, **kwargs) -> str:
    """Serialize obj to JSON after structured conversion of dates and ORM models."""
    return json.dumps(to_json_serializable(obj), **kwargs)
