"""Unit tests for Document Upload, File Validation, and Property Association.
Verifies Requirement 5 (Document upload), Requirement 6 (Invalid file rejection),
Requirement 7 (File-size validation), and Requirement 10 (Document-to-property association).
"""

import pytest
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.utils.validators import validate_file_size, validate_file_extension, validate_file_content
from app.config import MAX_UPLOAD_SIZE_BYTES


@pytest.fixture
def created_property():
    """Create a sample property fixture for document testing."""
    payload = {
        "property_name": "Test Property for Documents",
        "district": "Coimbatore",
        "survey_number": "512/1",
        "owner_name": "S. Murugesan",
    }
    return PropertyService.create_property(payload)


def test_document_upload_success(created_property, sample_valid_pdf_bytes, sample_valid_png_bytes):
    """Test 5: Verify successful upload of valid PDF and PNG documents with metadata and SHA-256."""
    doc_service = DocumentService()

    # 1. Upload PDF
    pdf_doc = doc_service.upload_document(
        property_id=created_property.property_id,
        original_filename="Sale_Deed_Doc_1420_2020.pdf",
        file_bytes=sample_valid_pdf_bytes,
        document_category="Sale Deed",
    )

    assert pdf_doc is not None
    assert pdf_doc.document_id is not None
    assert pdf_doc.document_category == "Sale Deed"
    assert pdf_doc.file_type == "pdf"
    assert pdf_doc.file_size == len(sample_valid_pdf_bytes)
    assert len(pdf_doc.sha256_hash) == 64
    assert pdf_doc.upload_status == "COMPLETED"

    # 2. Upload PNG
    png_doc = doc_service.upload_document(
        property_id=created_property.property_id,
        original_filename="FMB_Sketch_Survey_512.png",
        file_bytes=sample_valid_png_bytes,
        document_category="FMB Sketch",
    )

    assert png_doc is not None
    assert png_doc.document_category == "FMB Sketch"
    assert png_doc.file_type == "png"
    assert len(png_doc.sha256_hash) == 64


def test_invalid_file_rejection(created_property, sample_corrupted_pdf_bytes, sample_executable_bytes):
    """Test 6: Verify rejection of invalid extensions, dangerous executables, empty files, and spoofed contents."""
    doc_service = DocumentService()

    # Test 6a: Dangerous executable rejection
    is_valid, ext, err = validate_file_extension("malicious_script.pdf.exe")
    assert is_valid is False
    assert "prohibited" in err.lower()

    # Test 6b: Unsupported extension rejection
    is_valid, ext, err = validate_file_extension("property_contract.docx")
    assert is_valid is False
    assert "unsupported" in err.lower()

    # Test 6c: Empty file rejection
    is_valid, err = validate_file_size(b"")
    assert is_valid is False
    assert "empty" in err.lower()

    # Test 6d: Spoofed/corrupted file content rejection (text renamed to .pdf)
    is_valid, err = validate_file_content(sample_corrupted_pdf_bytes, "pdf")
    assert is_valid is False
    assert "magic byte" in err.lower() or "invalid" in err.lower()

    # Attempting to upload corrupted file via service must raise ValueError
    with pytest.raises(ValueError, match="security validation failed"):
        doc_service.upload_document(
            property_id=created_property.property_id,
            original_filename="fake_deed.pdf",
            file_bytes=sample_corrupted_pdf_bytes,
            document_category="Sale Deed",
        )


def test_file_size_validation():
    """Test 7: Verify rejection of files exceeding the maximum allowed size."""
    # Create synthetic byte sequence 1 byte larger than maximum limit
    oversized_bytes = b"0" * (MAX_UPLOAD_SIZE_BYTES + 1024)

    is_valid, err = validate_file_size(oversized_bytes)
    assert is_valid is False
    assert "exceeds maximum allowed limit" in err


def test_document_to_property_association(created_property, sample_valid_pdf_bytes):
    """Test 10: Verify documents are strictly associated with their property and cascade delete."""
    doc_service = DocumentService()

    # Upload document for created_property
    doc = doc_service.upload_document(
        property_id=created_property.property_id,
        original_filename="Patta_Passbook.pdf",
        file_bytes=sample_valid_pdf_bytes,
        document_category="Patta",
    )

    # Check association query
    prop_docs = doc_service.get_documents_by_property(created_property.property_id)
    doc_ids = [d.document_id for d in prop_docs]
    assert doc.document_id in doc_ids

    # Delete property and verify cascading deletion of associated document
    PropertyService.delete_property(created_property.property_id)
    deleted_doc = doc_service.get_document_by_id(doc.document_id)
    assert deleted_doc is None, "Document was not cascade-deleted with property"
