"""Input and file validation utilities.
Ensures file safety, format integrity, and form data validation.
"""

import io
import re
from pathlib import Path
from typing import Tuple
from PIL import Image
import pymupdf

from app.config import (
    ALLOWED_EXTENSIONS,
    MAX_UPLOAD_SIZE_BYTES,
    MAX_UPLOAD_SIZE_MB,
    STORAGE_DIR,
)

# Known magic bytes signatures for allowed file formats
MAGIC_SIGNATURES: dict[str, list[bytes]] = {
    "pdf": [b"%PDF-"],
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "png": [b"\x89PNG\r\n\x1a\n"],
}

# Dangerous executable extensions to explicitly block
DANGEROUS_EXTENSIONS = {
    "exe", "bat", "cmd", "sh", "ps1", "vbs", "js", "jar", "py", "php",
    "dll", "so", "msi", "scr", "com", "pif", "hta", "cpl", "wsf"
}


def sanitize_filename(filename: str) -> str:
    """Sanitize original filename to remove path traversal or unsafe characters."""
    # Strip any directory paths (Windows or Unix)
    filename = Path(filename).name
    # Remove null bytes
    filename = filename.replace("\x00", "")
    # Remove any characters other than alphanumeric, dots, underscores, dashes, and spaces
    clean_name = re.sub(r"[^\w\s\.-]", "_", filename, flags=re.UNICODE)
    # Collapse multiple spaces or dots
    clean_name = re.sub(r"\s+", " ", clean_name).strip()
    return clean_name or "document"


def validate_file_extension(filename: str) -> Tuple[bool, str, str]:
    """Validate that the file extension is allowed and not dangerous.

    Returns:
        (is_valid, extension, error_message)
    """
    clean_name = sanitize_filename(filename)
    parts = clean_name.lower().split(".")

    if len(parts) < 2:
        return False, "", "File has no extension. Please upload a file with .pdf, .jpg, .jpeg, or .png."

    # Check for suspicious double extensions (e.g., file.pdf.exe)
    for ext_part in parts[1:]:
        if ext_part in DANGEROUS_EXTENSIONS:
            return False, "", f"File extension '{ext_part}' is prohibited for security reasons."

    extension = parts[-1]
    if extension not in ALLOWED_EXTENSIONS:
        return (
            False,
            extension,
            f"Unsupported file type '.{extension}'. Allowed types: {', '.join(ALLOWED_EXTENSIONS).upper()}.",
        )

    return True, extension, ""


def validate_file_size(file_bytes: bytes) -> Tuple[bool, str]:
    """Validate that the uploaded file size does not exceed the configured limit."""
    size_bytes = len(file_bytes)
    if size_bytes == 0:
        return False, "The uploaded file is empty (0 bytes)."

    if size_bytes > MAX_UPLOAD_SIZE_BYTES:
        size_mb = size_bytes / (1024 * 1024)
        return (
            False,
            f"File size ({size_mb:.2f} MB) exceeds maximum allowed limit of {MAX_UPLOAD_SIZE_MB} MB.",
        )

    return True, ""


def validate_file_content(file_bytes: bytes, extension: str) -> Tuple[bool, str]:
    """Inspect file content (magic bytes and parsability) to confirm actual file type."""
    ext = extension.lower()

    # Check magic byte signature
    expected_signatures = MAGIC_SIGNATURES.get(ext, [])
    has_valid_signature = False
    for sig in expected_signatures:
        if file_bytes.startswith(sig):
            has_valid_signature = True
            break

    if not has_valid_signature:
        return (
            False,
            f"File content does not match expected format for '.{ext}'. Magic byte verification failed.",
        )

    # Deep verification by attempting to parse header/stream
    if ext == "pdf":
        try:
            doc = pymupdf.open(stream=file_bytes, filetype="pdf")
            needs_pass = getattr(doc, "needs_pass", False)
            page_count = len(doc)
            # Active script / launch action check across PDF catalog & annotations
            has_dangerous_action = False
            if not needs_pass and page_count >= 1:
                max_xrefs = min(doc.xref_length(), 500)
                for xref in range(1, max_xrefs):
                    try:
                        obj_str = doc.xref_object(xref, compressed=True) or ""
                        if "/Launch" in obj_str or "/JavaScript" in obj_str or "/JS " in obj_str or "/JS(" in obj_str:
                            has_dangerous_action = True
                            break
                    except Exception:
                        continue
            doc.close()
            if needs_pass:
                return False, "Password-protected or encrypted PDF files cannot be processed. Please upload an unlocked PDF."
            if has_dangerous_action:
                return False, "PDF contains prohibited active script or launch action (/JavaScript or /Launch)."
            if page_count < 1:
                return False, "PDF file has no pages or is corrupted."
        except Exception as e:
            return False, f"Invalid or corrupted PDF file: {str(e)}"

    elif ext in ("jpg", "jpeg", "png"):
        try:
            image = Image.open(io.BytesIO(file_bytes))
            image.verify()  # Verifies image header and integrity
            format_name = (image.format or "").upper()
            if ext in ("jpg", "jpeg") and format_name != "JPEG":
                return False, f"Claimed JPG/JPEG file is actually '{format_name}'."
            if ext == "png" and format_name != "PNG":
                return False, f"Claimed PNG file is actually '{format_name}'."
        except Exception as e:
            return False, f"Invalid or corrupted image file: {str(e)}"

    return True, ""


def is_safe_path(target_path: Path, base_dir: Path | None = None) -> bool:
    """Verify that a target path resolves safely inside the allowed base directory.
    Prevents path traversal vulnerabilities.
    """
    try:
        resolved_target = target_path.resolve()
        resolved_base = Path(base_dir or STORAGE_DIR).resolve()
        return resolved_target.is_relative_to(resolved_base)
    except (ValueError, RuntimeError):
        return False


def validate_property_data(data: dict) -> Tuple[bool, list[str]]:
    """Validate property profile creation or update payload."""
    errors = []

    property_name = str(data.get("property_name", "")).strip()
    if not property_name:
        errors.append("Property Name / Title is required.")
    elif len(property_name) < 3:
        errors.append("Property Name must be at least 3 characters.")

    district = str(data.get("district", "")).strip()
    if not district:
        errors.append("District is required.")

    survey_number = str(data.get("survey_number", "")).strip()
    if not survey_number:
        errors.append("Survey Number is required (essential for Tamil Nadu revenue records).")

    owner_name = str(data.get("owner_name", "")).strip()
    if not owner_name:
        errors.append("Owner Name is required.")

    extent = data.get("extent")
    if extent is not None and extent != "":
        try:
            val = float(extent)
            if val <= 0:
                errors.append("Property extent must be a positive number.")
        except ValueError:
            errors.append("Property extent must be a valid numeric value.")

    return len(errors) == 0, errors
