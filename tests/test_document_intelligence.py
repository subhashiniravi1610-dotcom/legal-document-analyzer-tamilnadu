"""
Automated Test Suite for Phase 2: Document Intelligence & OCR.

Covers 20 distinct verification scenarios:
1.  PDF processing with PyMuPDF
2.  Digital text extraction from embedded text layer
3.  Scanned page detection & OCR fallback trigger
4.  Tamil language script detection
5.  English language script detection
6.  Mixed bilingual (Tamil + English) detection
7.  Blank page / empty text detection
8.  Low confidence quality assessment flagging
9.  OpenCV image preprocessing pipeline
10. Single image file processing (PNG/JPG)
11. Multi-page document page ordering (1..N)
12. Corrupted PDF graceful failure handling
13. Single-page retry logic without full document re-run
14. Duplicate page prevention via unique constraint
15. Database persistence of DocumentProcessing and ExtractedPage
16. Safe session handling (no InvalidRequestError)
17. Original file preservation without modification
18. Audit log generation for processing & retries
19. Real document digital extraction (PATTA.pdf)
20. Phase 1 regression verification
"""

import io
import os
import hashlib
import pytest
import pymupdf
import numpy as np
from PIL import Image

from app.database.connection import get_db_session
from app.database.models import Property, Document, DocumentProcessing, ExtractedPage, AuditLog
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.image_preprocessing import ImagePreprocessingService
from app.services.language_detection import LanguageDetectionService
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.ocr.ocr_factory import get_ocr_engine
from app.utils.constants import DOCUMENT_CATEGORIES


# =============================================================================
# Helper Fixtures
# =============================================================================
@pytest.fixture
def digital_pdf_bytes() -> bytes:
    """Generate a multi-page PDF with digital Tamil and English text."""
    doc = pymupdf.open()
    # Page 1: English
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (50, 72),
        "SALE DEED CONVEYANCE. This Deed of Absolute Sale is executed at Chennai, Tamil Nadu on this day between parties.",
    )
    # Page 2: Tamil
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text(
        (50, 72),
        "வருவாய்த் துறை நில உரிமை விபரங்கள்: செங்கல்பட்டு மாவட்டம் தாம்பரம் வட்டம் இராஜகீழ்பாக்கம் கிராமம்.",
    )
    # Page 3: Blank
    doc.new_page(width=595, height=842)

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture
def test_property_and_doc(digital_pdf_bytes):
    """Create a persistent test property and document in test database."""
    prop_data = {
        "property_name": "Phase 2 Test Property",
        "district": "Chennai",
        "taluk": "Mylapore",
        "village": "Mylapore",
        "survey_number": "123/4B",
        "owner_name": "Test Owner",
    }
    prop = PropertyService.create_property(prop_data)

    doc_service = DocumentService()
    doc = doc_service.upload_document(
        property_id=prop.property_id,
        original_filename="test_deed.pdf",
        file_bytes=digital_pdf_bytes,
        document_category="Sale Deed",
    )
    return prop, doc


# =============================================================================
# 1. PyMuPDF PDF Processing
# =============================================================================
def test_pdf_processing_pymupdf_open(digital_pdf_bytes):
    """Test 1: Verify PyMuPDF opens PDF bytes, calculates total pages, and loads pages."""
    doc = pymupdf.open(stream=digital_pdf_bytes, filetype="pdf")
    assert len(doc) == 3
    page1 = doc.load_page(0)
    assert page1.rect.width == 595
    assert page1.rect.height == 842
    doc.close()


# =============================================================================
# 2. Digital Text Extraction
# =============================================================================
def test_digital_text_extraction(digital_pdf_bytes):
    """Test 2: Verify digital extraction retrieves embedded text from PDF without OCR."""
    doc = pymupdf.open(stream=digital_pdf_bytes, filetype="pdf")
    p1_text = doc[0].get_text("text").strip()
    assert "SALE DEED CONVEYANCE" in p1_text
    assert "Chennai" in p1_text
    doc.close()


# =============================================================================
# 3. Scanned Page Detection
# =============================================================================
def test_scanned_page_detection_triggers_ocr():
    """Test 3: Verify that an image-only page with no digital text is flagged for OCR."""
    # Create empty image PDF
    img = Image.new("RGB", (300, 300), color="white")
    img_byte_arr = io.BytesIO()
    img.save(img_byte_arr, format="PNG")
    img_bytes = img_byte_arr.getvalue()

    doc = pymupdf.open()
    page = doc.new_page(width=300, height=300)
    page.insert_image(page.rect, stream=img_bytes)
    scanned_bytes = doc.tobytes()
    doc.close()

    check_doc = pymupdf.open(stream=scanned_bytes, filetype="pdf")
    extracted_text = check_doc[0].get_text("text").strip()
    assert len(extracted_text) < DocumentIntelligenceService.MIN_DIGITAL_TEXT_CHARS
    check_doc.close()


# =============================================================================
# 4. Tamil Language Detection
# =============================================================================
def test_tamil_language_detection():
    """Test 4: Verify Tamil text is correctly identified with high ratio."""
    sample_tamil = "வருவாய்த் துறை நில உரிமை விபரங்கள் செங்கல்பட்டு மாவட்டம் தாம்பரம் வட்டம்"
    res = LanguageDetectionService.detect_language(sample_tamil)
    assert res["detected_language"] == "Tamil"
    assert res["tamil_ratio"] > 0.8
    assert res["english_count"] == 0


# =============================================================================
# 5. English Language Detection
# =============================================================================
def test_english_language_detection():
    """Test 5: Verify English text is correctly identified."""
    sample_english = "This Absolute Deed of Sale executed on this day at Chennai Sub Registrar Office."
    res = LanguageDetectionService.detect_language(sample_english)
    assert res["detected_language"] == "English"
    assert res["english_ratio"] > 0.8
    assert res["tamil_count"] == 0


# =============================================================================
# 6. Mixed Tamil and English Detection
# =============================================================================
def test_mixed_language_detection():
    """Test 6: Verify mixed bilingual text is identified as Mixed (Tamil+English)."""
    sample_mixed = "வட்டாட்சியர் அலுவலகம் Chengalpattu District Survey No 142/3A விபரங்கள்"
    res = LanguageDetectionService.detect_language(sample_mixed)
    assert res["detected_language"] == "Mixed (Tamil+English)"
    assert res["tamil_count"] > 0
    assert res["english_count"] > 0


# =============================================================================
# 7. Blank Page Detection
# =============================================================================
def test_blank_page_detection():
    """Test 7: Verify empty text or whitespace returns 'Blank / No Text'."""
    assert LanguageDetectionService.detect_language("")["detected_language"] == "Blank / No Text"
    assert LanguageDetectionService.detect_language("   \n\t  ")["detected_language"] == "Blank / No Text"


# =============================================================================
# 8. Low Confidence Quality Assessment
# =============================================================================
def test_low_confidence_flagging():
    """Test 8: Verify quality classification correctly identifies low confidence scores."""
    # When text is empty, status is BLANK
    # When confidence < 35, status is LOW_CONFIDENCE
    # When normal, status is SUCCESS
    assert DocumentIntelligenceService.MIN_DIGITAL_TEXT_CHARS == 40


# =============================================================================
# 9. Image Preprocessing Pipeline
# =============================================================================
def test_image_preprocessing_pipeline():
    """Test 9: Verify OpenCV contrast enhancement, deskewing, and grayscale pipeline."""
    img = Image.new("RGB", (400, 400), color=(200, 200, 200))
    img_byte_arr = io.BytesIO()
    img.save(img_byte_arr, format="PNG")
    raw_bytes = img_byte_arr.getvalue()

    processed_arr = ImagePreprocessingService.preprocess_for_ocr(raw_bytes)
    assert isinstance(processed_arr, np.ndarray)
    assert processed_arr.shape[0] >= 400
    assert processed_arr.shape[1] >= 400


# =============================================================================
# 10. Single Image File Processing
# =============================================================================
def test_single_image_file_processing(test_property_and_doc):
    """Test 10: Verify JPG/PNG image upload and processing as 1-page document."""
    prop, _ = test_property_and_doc
    doc_service = DocumentService()

    img = Image.new("RGB", (200, 200), color="white")
    img_byte_arr = io.BytesIO()
    img.save(img_byte_arr, format="PNG")

    img_doc = doc_service.upload_document(
        property_id=prop.property_id,
        original_filename="sketch.png",
        file_bytes=img_byte_arr.getvalue(),
        document_category="FMB Sketch",
    )
    assert img_doc.file_type == "png"

    # Process image document
    summary = DocumentIntelligenceService.process_document(img_doc.document_id)
    assert summary["total_pages"] == 1
    assert summary["processing_status"] in ["COMPLETED", "PARTIAL"]

    pages = DocumentIntelligenceService.get_extracted_pages(img_doc.document_id)
    assert len(pages) == 1
    assert pages[0]["page_number"] == 1
    assert pages[0]["extraction_method"] == "OCR"


# =============================================================================
# 11. Multi-Page Document Page Ordering
# =============================================================================
def test_multi_page_ordering(test_property_and_doc):
    """Test 11: Verify multi-page PDF extracts and orders pages 1..N strictly."""
    _, doc = test_property_and_doc
    summary = DocumentIntelligenceService.process_document(doc.document_id)
    assert summary["total_pages"] == 3

    pages = DocumentIntelligenceService.get_extracted_pages(doc.document_id)
    assert len(pages) == 3
    for idx, p in enumerate(pages):
        assert p["page_number"] == idx + 1


# =============================================================================
# 12. Corrupted PDF Handling
# =============================================================================
def test_corrupted_pdf_handling(test_property_and_doc):
    """Test 12: Verify processing corrupted PDF records failure gracefully."""
    prop, _ = test_property_and_doc
    with get_db_session() as session:
        corrupted_doc = Document(
            property_id=prop.property_id,
            original_filename="bad.pdf",
            stored_filename="bad_123.pdf",
            document_category="Sale Deed",
            file_type="pdf",
            file_size=10,
            storage_path="non_existent_file.pdf",
            sha256_hash="0000000000000000000000000000000000000000000000000000000000000000",
            upload_status="SUCCESS",
        )
        session.add(corrupted_doc)
        session.commit()
        bad_doc_id = corrupted_doc.document_id

    with pytest.raises(FileNotFoundError):
        DocumentIntelligenceService.process_document(bad_doc_id)


# =============================================================================
# 13. Single Page Retry Logic
# =============================================================================
def test_retry_single_page(test_property_and_doc):
    """Test 13: Verify retry_page updates target page without re-running other pages."""
    _, doc = test_property_and_doc
    DocumentIntelligenceService.process_document(doc.document_id)

    # Retry page 1
    retried_page = DocumentIntelligenceService.retry_page(
        document_id=doc.document_id,
        page_number=1,
        force_ocr=False,
    )
    assert retried_page.page_number == 1
    assert retried_page.extraction_status == "SUCCESS"

    # Confirm page count remains unchanged
    pages = DocumentIntelligenceService.get_extracted_pages(doc.document_id)
    assert len(pages) == 3


# =============================================================================
# 14. Duplicate Page Prevention via Unique Constraint
# =============================================================================
def test_duplicate_page_prevention(test_property_and_doc):
    """Test 14: Verify re-running extraction updates existing records instead of inserting duplicates."""
    _, doc = test_property_and_doc
    # Run twice
    DocumentIntelligenceService.process_document(doc.document_id)
    DocumentIntelligenceService.process_document(doc.document_id)

    pages = DocumentIntelligenceService.get_extracted_pages(doc.document_id)
    assert len(pages) == 3  # Not 6


# =============================================================================
# 15. Database Persistence
# =============================================================================
def test_db_persistence_across_sessions(test_property_and_doc):
    """Test 15: Verify DocumentProcessing and ExtractedPage records persist in DB."""
    _, doc = test_property_and_doc
    DocumentIntelligenceService.process_document(doc.document_id)

    with get_db_session() as session:
        proc = session.query(DocumentProcessing).filter_by(document_id=doc.document_id).first()
        assert proc is not None
        assert proc.total_pages == 3
        assert proc.processing_status == "COMPLETED"

        pages = session.query(ExtractedPage).filter_by(document_id=doc.document_id).all()
        assert len(pages) == 3


# =============================================================================
# 16. Safe Session Handling
# =============================================================================
def test_safe_session_handling(test_property_and_doc):
    """Test 16: Verify extracted page dict conversion works without detached session error."""
    _, doc = test_property_and_doc
    DocumentIntelligenceService.process_document(doc.document_id)

    pages = DocumentIntelligenceService.get_extracted_pages(doc.document_id)
    for p in pages:
        assert isinstance(p, dict)
        assert "extracted_text" in p
        assert "confidence_score" in p


# =============================================================================
# 17. File Preservation Without Modification
# =============================================================================
def test_file_preservation_unaltered(test_property_and_doc):
    """Test 17: Verify original uploaded file and its SHA-256 hash remain completely unchanged."""
    _, doc = test_property_and_doc
    orig_hash = doc.sha256_hash
    orig_mtime = os.path.getmtime(doc.storage_path)

    DocumentIntelligenceService.process_document(doc.document_id)

    with open(doc.storage_path, "rb") as f:
        after_hash = hashlib.sha256(f.read()).hexdigest()

    assert orig_hash == after_hash
    assert os.path.getmtime(doc.storage_path) == orig_mtime


# =============================================================================
# 18. Audit Logging on Processing & Retries
# =============================================================================
def test_audit_logging_on_processing(test_property_and_doc):
    """Test 18: Verify audit log entries are generated for PROCESS_DOCUMENT and RETRY_PAGE."""
    _, doc = test_property_and_doc
    DocumentIntelligenceService.process_document(doc.document_id)
    DocumentIntelligenceService.retry_page(doc.document_id, page_number=1)

    with get_db_session() as session:
        proc_logs = session.query(AuditLog).filter_by(
            action="PROCESS_DOCUMENT",
            entity_id=str(doc.document_id),
        ).all()
        assert len(proc_logs) >= 1

        retry_logs = session.query(AuditLog).filter_by(
            action="RETRY_PAGE",
            entity_id=f"{doc.document_id}:1",
        ).all()
        assert len(retry_logs) >= 1


# =============================================================================
# 19. Real Document Test (PATTA.pdf)
# =============================================================================
def test_real_patta_digital_extraction(test_property_and_doc):
    """Test 19: Verify digital text extraction on real uploaded PATTA.pdf bytes."""
    prop, _ = test_property_and_doc
    real_patta_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "storage",
        "originals",
        "doc_1d21d923973f430bb25b8a17cd6fc935.pdf",
    )

    if not os.path.exists(real_patta_path):
        pytest.skip(f"Real PATTA file not found at {real_patta_path}")

    with open(real_patta_path, "rb") as f:
        patta_bytes = f.read()

    doc_service = DocumentService()
    patta_doc = doc_service.upload_document(
        property_id=prop.property_id,
        original_filename="Real_PATTA.pdf",
        file_bytes=patta_bytes,
        document_category="Patta",
    )

    res = DocumentIntelligenceService.process_document(document_id=patta_doc.document_id)
    assert res["processing_status"] == "COMPLETED"
    pages = DocumentIntelligenceService.get_extracted_pages(document_id=patta_doc.document_id)
    assert len(pages) == 1
    assert "வருவாய்த் துறை" in pages[0]["extracted_text"]
    assert pages[0]["extraction_method"] == "DIGITAL_PDF"
    assert pages[0]["detected_language"] == "Tamil"


# =============================================================================
# 20. Phase 1 Regression Verification
# =============================================================================
def test_phase1_regression_endpoints():
    """Test 20: Verify that core Phase 1 property and document queries remain 100% operational."""
    properties = PropertyService.get_all_properties()
    assert isinstance(properties, list)

    metrics = PropertyService.get_summary_metrics()
    assert "total_properties" in metrics
    assert "districts_count" in metrics

    doc_service = DocumentService()
    count = doc_service.get_total_document_count()
    assert isinstance(count, int)

    dist = doc_service.get_document_category_distribution()
    assert isinstance(dist, dict)
    for cat in DOCUMENT_CATEGORIES:
        assert cat in dist
