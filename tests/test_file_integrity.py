"""Unit tests for Cryptographic File Integrity Verification.
Verifies Requirement 8 (SHA-256 hash calculation) and Requirement 9 (Original file integrity verification).
"""

import hashlib
from pathlib import Path
import pytest
from app.services.file_integrity import FileIntegrityService
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.file_storage import FileStorageService


@pytest.fixture
def sample_property():
    """Create a sample property fixture for integrity tests."""
    payload = {
        "property_name": "Madurai Heritage Land",
        "district": "Madurai",
        "survey_number": "44/3",
        "owner_name": "P. Meenakshisundaram",
    }
    return PropertyService.create_property(payload)


def test_sha256_hash_calculation(sample_valid_pdf_bytes):
    """Test 8: Verify SHA-256 calculation matches standard cryptographic digest."""
    computed_hash = FileIntegrityService.compute_sha256(sample_valid_pdf_bytes)

    # Calculate expected hash using standard hashlib
    expected_hash = hashlib.sha256(sample_valid_pdf_bytes).hexdigest().lower()

    assert computed_hash == expected_hash
    assert len(computed_hash) == 64
    assert all(c in "0123456789abcdef" for c in computed_hash)


def test_original_file_integrity_verification(sample_property, sample_valid_pdf_bytes):
    """Test 9: Verify file integrity verification:
    1. Returns VALID for untampered files.
    2. Detects TAMPERED status when file bytes are altered on disk.
    3. Detects MISSING status when file is removed from disk.
    """
    doc_service = DocumentService()
    storage = FileStorageService()

    # Upload document
    doc = doc_service.upload_document(
        property_id=sample_property.property_id,
        original_filename="Madurai_Deed.pdf",
        file_bytes=sample_valid_pdf_bytes,
        document_category="Sale Deed",
    )

    # 1. Verification of untampered file
    result_valid = doc_service.verify_document_integrity(doc.document_id)
    assert result_valid["is_valid"] is True
    assert result_valid["status"] == "VALID"
    assert result_valid["computed_hash"] == doc.sha256_hash

    # 2. Tampering test: deliberately modify 1 byte on disk
    file_path = storage.resolve_path(doc.storage_path)
    original_bytes = file_path.read_bytes()
    tampered_bytes = original_bytes[:-1] + b"\x00"  # alter last byte
    file_path.write_bytes(tampered_bytes)

    result_tampered = doc_service.verify_document_integrity(doc.document_id)
    assert result_tampered["is_valid"] is False
    assert result_tampered["status"] == "TAMPERED"
    assert "TAMPERED" in result_tampered["status"]
    assert result_tampered["computed_hash"] != doc.sha256_hash

    # 3. Missing file test: delete physical file while record remains in database
    file_path.unlink()
    result_missing = doc_service.verify_document_integrity(doc.document_id)
    assert result_missing["is_valid"] is False
    assert result_missing["status"] == "MISSING"
