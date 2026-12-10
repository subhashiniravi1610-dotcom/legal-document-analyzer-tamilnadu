"""File integrity verification service.
Calculates SHA-256 cryptographic hashes and verifies document authenticity against tampering.
"""

import hashlib
from pathlib import Path
from typing import Union
from app.config import logger


class FileIntegrityService:
    """Service to compute and verify cryptographic file checksums."""

    @staticmethod
    def compute_sha256(data: bytes) -> str:
        """Compute the SHA-256 hex digest of a byte sequence."""
        hasher = hashlib.sha256()
        hasher.update(data)
        return hasher.hexdigest().lower()

    @staticmethod
    def compute_file_sha256(file_path: Union[str, Path]) -> str:
        """Compute the SHA-256 hex digest of a file on disk in chunks."""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"File not found for hash calculation: {path}")

        hasher = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                hasher.update(chunk)
        return hasher.hexdigest().lower()

    @classmethod
    def verify_file_integrity(
        cls,
        file_path: Union[str, Path],
        expected_hash: str,
    ) -> dict:
        """Verify that the file on disk matches its registered SHA-256 checksum."""
        path = Path(file_path)
        expected = expected_hash.strip().lower()

        if not path.is_file():
            logger.error(f"Integrity check failed: File missing at {path}")
            return {
                "is_valid": False,
                "status": "MISSING",
                "expected_hash": expected,
                "computed_hash": None,
                "message": f"Document file missing from physical storage at: {path.name}",
            }

        try:
            computed = cls.compute_file_sha256(path)
            if computed == expected:
                logger.info(f"Integrity check SUCCESS for {path.name}: Hash verified.")
                return {
                    "is_valid": True,
                    "status": "VALID",
                    "expected_hash": expected,
                    "computed_hash": computed,
                    "message": "File integrity verified. SHA-256 hash matches the original upload.",
                }
            else:
                logger.warning(
                    f"Integrity check MISMATCH for {path.name}! Stored: {expected}, Disk: {computed}"
                )
                return {
                    "is_valid": False,
                    "status": "TAMPERED",
                    "expected_hash": expected,
                    "computed_hash": computed,
                    "message": "SECURITY ALERT: File hash mismatch! The stored file may have been modified or corrupted.",
                }
        except Exception as e:
            logger.error(f"Failed calculating hash for integrity check of {path}: {e}")
            return {
                "is_valid": False,
                "status": "ERROR",
                "expected_hash": expected,
                "computed_hash": None,
                "message": f"Error performing integrity verification: {str(e)}",
            }
