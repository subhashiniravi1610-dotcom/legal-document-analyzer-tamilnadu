"""Secure physical file storage service.
Handles file persistence, retrieval, deletion, and directory confinement.
Guarantees original document bytes remain unchanged.
"""

import shutil
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional, Tuple
import app.config as config
from app.utils.helpers import generate_stored_filename
from app.utils.validators import is_safe_path


class FileStorageService:
    """Manages secure on-disk file storage for property documents."""

    def __init__(self, storage_dir: Optional[Path] = None):
        self.storage_dir = Path(storage_dir or config.STORAGE_DIR).resolve()
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def resolve_path(self, storage_path: str) -> Path:
        """Resolve a stored file path to an absolute Path, preserving traversal cues for strict checking."""
        path = Path(storage_path)
        if not path.is_absolute():
            # Reject or preserve parent directory traversal attempts relative to BASE_DIR so guard catches them
            if ".." in path.parts or len(path.parts) > 1 or (config.BASE_DIR / path).exists():
                return (config.BASE_DIR / path).resolve()
            return (self.storage_dir / path.name).resolve()
        return path.resolve()

    def save_file(self, file_bytes: bytes, original_filename: str) -> Tuple[str, str, int]:
        """Save raw bytes to disk without any alteration.

        Returns:
            Tuple[stored_filename, relative_or_safe_path, file_size_bytes]
        """
        stored_filename = generate_stored_filename(original_filename)
        target_path = (self.storage_dir / stored_filename).resolve()

        # Path traversal guard
        if not is_safe_path(target_path, self.storage_dir):
            raise PermissionError(f"Security error: Path traversal attempt detected for {target_path}")

        # Write exact original bytes
        with open(target_path, "wb") as f:
            f.write(file_bytes)

        file_size = len(file_bytes)
        # Store path relative to BASE_DIR for portability across environments
        try:
            stored_rel_path = str(target_path.relative_to(config.BASE_DIR).as_posix())
        except ValueError:
            stored_rel_path = str(target_path.as_posix())

        config.logger.info(f"Saved file {original_filename} as {stored_filename} ({file_size} bytes)")
        return stored_filename, stored_rel_path, file_size

    def _is_authorized_path(self, full_path: Path) -> bool:
        """Confine file reads and deletes to approved storage directories (never .env, DB, or code)."""
        allowed_roots = [
            self.storage_dir,
            config.STORAGE_DIR,
            config.TRANSLATED_PDF_STORAGE_DIR,
            config.LEGAL_KB_DIR,
            config.TEMP_PROCESSING_DIR,
            (config.BASE_DIR / "storage").resolve(),
        ]
        return any(is_safe_path(full_path, root) for root in allowed_roots)

    @staticmethod
    @contextmanager
    def isolated_temp_workspace(prefix: str = "proc_") -> Iterator[Path]:
        """Provision an isolated temporary directory under TEMP_PROCESSING_DIR and wipe on exit."""
        config.TEMP_PROCESSING_DIR.mkdir(parents=True, exist_ok=True)
        work_dir = (config.TEMP_PROCESSING_DIR / f"{prefix}{uuid.uuid4().hex}").resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            yield work_dir
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def read_file(self, storage_path: str) -> bytes:
        """Read original file bytes from storage."""
        full_path = self.resolve_path(storage_path)

        # Path traversal guard BEFORE checking file existence to prevent filesystem probing
        if not self._is_authorized_path(full_path):
            raise PermissionError(f"Security error: Unauthorized access to {storage_path}")

        if not full_path.is_file():
            raise FileNotFoundError(f"Stored file does not exist at path: {storage_path}")

        with open(full_path, "rb") as f:
            return f.read()

    def delete_file(self, storage_path: str) -> bool:
        """Delete file from disk if present."""
        try:
            full_path = self.resolve_path(storage_path)
            # Path traversal guard BEFORE touching filesystem
            if not self._is_authorized_path(full_path):
                config.logger.warning(f"Security block: Unauthorized deletion attempt for {storage_path}")
                raise PermissionError(f"Security error: Unauthorized deletion of {storage_path}")
            if full_path.is_file():
                full_path.unlink()
                config.logger.info(f"Deleted file at {full_path}")
                return True
            return False
        except PermissionError:
            raise
        except Exception as e:
            config.logger.error(f"Failed to delete stored file {storage_path}: {e}")
            return False

    def file_exists(self, storage_path: str) -> bool:
        """Check if file exists on disk."""
        try:
            return self.resolve_path(storage_path).is_file()
        except Exception:
            return False
