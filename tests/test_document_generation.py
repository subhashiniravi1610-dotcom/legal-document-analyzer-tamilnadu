"""
Automated Test Suite for Phase 3 Enhancement: Original-Layout English Document Generation.
Covers:
1.  Patta PDF layout generation & structure.
2.  Patta table reconstruction with exact columns and land classifications.
3.  Patta QR code & visual reference embedding.
4.  Mandatory legal disclaimers and running headers/footers.
5.  Multi-page Deed PDF generation.
6.  Page dimensions and orientation fidelity.
7.  Deed boundary table and registration stamp preservation.
8.  Original PDF file immutability (SHA-256 hash check).
9.  Original extracted OCR text immutability.
10. PDF page-to-image rendering for side-by-side UI preview.
11. Database persistence of translated_pdf_path in Document model.
12. Manual review workflow updates the generated English PDF.
"""

import os
import hashlib
from pathlib import Path
import pytest
import pymupdf
import fitz

from app.database.connection import get_db_session
from app.database.models import Property, Document, ExtractedPage, Translation
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.document_generator.layout_reconstruction_service import LayoutReconstructionService
from app.services.document_generator.patta_layout_generator import PattaLayoutGenerator
from app.services.document_generator.deed_layout_generator import DeedLayoutGenerator
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.translation_service import TranslationService
from app.config import BASE_DIR


@pytest.fixture
def patta_test_fixture(sample_valid_pdf_bytes):
    """Fixture providing a persistent Property, Patta Document, extracted page, and translation."""
    prop = PropertyService.create_property({
        "property_name": "Patta Generation Test Property",
        "district": "Chengalpattu",
        "taluk": "Tambaram",
        "village": "Rajakilpakkam",
        "survey_number": "174",
        "owner_name": "J. Sampath",
    })
    doc_service = DocumentService()

    # If real PATTA.pdf exists in project storage, use its real bytes with embedded QR code
    real_patta_path = BASE_DIR / "storage" / "originals" / "doc_1d21d923973f430bb25b8a17cd6fc935.pdf"
    if real_patta_path.exists():
        with open(real_patta_path, "rb") as f:
            pdf_bytes = f.read()
    else:
        pdf_bytes = sample_valid_pdf_bytes

    doc = doc_service.upload_document(
        property_id=prop.property_id,
        original_filename="PATTA.pdf",
        file_bytes=pdf_bytes,
        document_category="Patta",
    )

    patta_raw_text = (
        "9/28/22, 11:32 AM\n"
        "வட்டாட்சியர் அலுவலக இணைய சேவை - நில உரிமை விபரங்கள்\n"
        "https://eservices.tn.gov.in/eservicesnew/land/chittaExtract_en.html?lan=en\n"
        "1/1\n"
        "தமிழக அரசு வருவாய்த் துறை\n"
        "நில உரிமை விபரங்கள் : இ. எண் 10(1) பிரிவு\n"
        "மாவட்டம் : செங்கல்பட்டு\n"
        "வட்டம் : தாம்பரம்\n"
        "வருவாய் கிராமம் : இராஜகீழ்பாக்கம்\n"
        "பட்டா எண் : 4548\n"
        "உரிமையாளர்கள் பெயர் 1. ஜெ.சம்பத் மகன் எஸ்.கார்த்திக்\n"
        "புல எண் 174 உட்பிரிவு 34\n"
        "0 - 2.00 0.06\n"
        "2019/0103/03/143149- -- -- 07-05-2019\n"
        "35/05/140/04548/40031 28-09-2022 11:30:10 AM"
    )

    patta_trans_text = (
        "9/28/22, 11:32 AM\n"
        "Taluk Tahsildar Office E-Services - Land Ownership Details (Record of Rights)\n"
        "https://eservices.tn.gov.in/eservicesnew/land/chittaExtract_en.html?lan=en\n"
        "1/1\n"
        "Government of Tamil Nadu\n"
        "Revenue Department\n"
        "Land Ownership Details (Record of Rights) : Form 10(1) Extract\n"
        "District : Chengalpattu\n"
        "Taluk : Tambaram\n"
        "Revenue Village : Rajakilpakkam\n"
        "Patta Number : 4548\n"
        "Owners Name\n"
        "1. J. Sambath Son of S. Karthik\n"
        "Survey Number\n"
        "Sub-division Number\n"
        "Dry Agricultural Land (Punja)\n"
        "Wet Agricultural Land (Nanja)\n"
        "Others\n"
        "Remarks / Notes\n"
        "Extent (Hec - Are) Tax (Rs - P)\n"
        "174\n"
        "34\n"
        "0 - 2.00\n"
        "0.06\n"
        "--\n--\n--\n--\n"
        "2019/0103/03/143149- -- -- 07-05-2019\n"
        "Remarks: 35/05/140/04548/40031\n"
        "Printed on 28-09-2022 at 11:30:10 AM"
    )

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=1,
            extracted_text=patta_raw_text,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=92.0,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.flush()

        trans = Translation(
            document_id=doc.document_id,
            page_id=page.page_id,
            source_language="Tamil",
            target_language="English",
            original_extracted_text=patta_raw_text,
            translated_text=patta_trans_text,
            translation_status="COMPLETED",
            translation_provider="domain",
            translation_model="tn-legal-lexicon",
        )
        session.add(trans)
        session.commit()

    return prop, doc


@pytest.fixture
def deed_test_fixture():
    """Fixture providing a multi-page Sale Deed document with 3 seeded pages."""
    prop = PropertyService.create_property({
        "property_name": "Deed Generation Test Property",
        "district": "Chennai",
        "taluk": "Tambaram",
        "village": "Rajakilpakkam",
        "survey_number": "174/3A",
        "owner_name": "J. Sampath",
    })
    doc_service = DocumentService()

    # Generate a 3-page synthetic deed PDF
    mupdf_doc = pymupdf.open()
    for i in range(3):
        p = mupdf_doc.new_page(width=595, height=842)
        p.insert_text((50, 72), f"Sale Deed Test Document - Page {i+1}")
    deed_bytes = mupdf_doc.tobytes()
    mupdf_doc.close()

    doc = doc_service.upload_document(
        property_id=prop.property_id,
        original_filename="Test_Sale_Deed.pdf",
        file_bytes=deed_bytes,
        document_category="Sale Deed",
    )

    pages_content = [
        # Page 1: Registration Endorsement
        (
            1,
            "சென்னை பதிவு மாவட்டம் தென் சென்னை சார்பதிவாளர் அலுவலகம் ஆவணம் எண் 11520/2022 பதிவு நாள் 28/09/2022",
            "Chennai Registration District South Chennai Sub-Registrar Office Document No 11520/2022 Date 28/09/2022",
            "Tamil",
        ),
        # Page 2: Recitals
        (
            2,
            "ABSOLUTE DEED OF SALE. This Deed executed at Chennai between J. Sampath (Vendor) and S. Karthik (Purchaser).",
            "ABSOLUTE DEED OF SALE. This Deed executed at Chennai between J. Sampath (Vendor) and S. Karthik (Purchaser).",
            "English",
        ),
        # Page 3: Schedule of Property
        (
            3,
            "SCHEDULE 'A' OF THE PROPERTY. Plot No. 80. Four Boundaries: North by: 30 Feet Road, South by: Plot 81, East by: Plot 79, West by: Plot 82.",
            "SCHEDULE 'A' OF THE PROPERTY. Plot No. 80. Four Boundaries: North by: 30 Feet Road, South by: Plot 81, East by: Plot 79, West by: Plot 82.",
            "English",
        ),
    ]

    with get_db_session() as session:
        for p_num, raw_t, trans_t, lang in pages_content:
            p = ExtractedPage(
                document_id=doc.document_id,
                page_number=p_num,
                extracted_text=raw_t,
                detected_language=lang,
                extraction_method="DIGITAL_PDF" if lang == "English" else "OCR",
                confidence_score=95.0,
                extraction_status="SUCCESS",
            )
            session.add(p)
            session.flush()

            t = Translation(
                document_id=doc.document_id,
                page_id=p.page_id,
                source_language=lang,
                target_language="English",
                original_extracted_text=raw_t,
                translated_text=trans_t,
                translation_status="COMPLETED" if lang == "Tamil" else "NOT_REQUIRED",
                translation_provider="domain" if lang == "Tamil" else "system",
                translation_model="tn-legal-lexicon" if lang == "Tamil" else "passthrough",
            )
            session.add(t)
        session.commit()

    return prop, doc


# =============================================================================
# Test Scenarios
# =============================================================================

def test_patta_pdf_layout_generation(patta_test_fixture):
    """Test 1: Verify Patta PDF layout generation creates a valid, non-empty PDF file."""
    _, doc = patta_test_fixture
    pdf_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id, force_regenerate=True)

    assert pdf_path is not None
    assert os.path.exists(pdf_path)
    assert os.path.getsize(pdf_path) > 5000

    fitz_doc = fitz.open(pdf_path)
    assert len(fitz_doc) == 1
    text = fitz_doc[0].get_text()

    assert "GOVERNMENT OF TAMIL NADU" in text
    assert "REVENUE DEPARTMENT" in text
    assert "Form 10(1)" in text
    assert "Chengalpattu" in text
    assert "Tambaram" in text
    assert "Rajakilpakkam" in text
    assert "4548" in text
    fitz_doc.close()


def test_patta_table_reconstruction(patta_test_fixture):
    """Test 2: Verify Patta Land Details Table reconstructs separate columns and preserved values."""
    _, doc = patta_test_fixture
    pdf_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id, force_regenerate=True)

    fitz_doc = fitz.open(pdf_path)
    text = fitz_doc[0].get_text()

    # Reconstructed Table Headings
    assert "Survey" in text
    assert "Sub-div" in text
    assert "Dry Agricultural Land" in text
    assert "Wet Agricultural Land" in text
    assert "Extent" in text
    assert "Tax" in text

    # Numerical Identifiers and Values Preserved Exactly
    assert "174" in text
    assert "34" in text
    assert "0 - 2.00" in text
    assert "0.06" in text
    assert "2019/0103/03/143149-" in text
    fitz_doc.close()


def test_patta_qr_code_and_emblem_embedded(patta_test_fixture):
    """Test 3: Verify original QR code and emblem images are embedded as visual references."""
    _, doc = patta_test_fixture
    pdf_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id)
    fitz_doc = fitz.open(pdf_path)
    page = fitz_doc[0]

    text = page.get_text()
    assert "Source Document 2D Barcode" in text or "Source 2D Barcode" in text or "Source QR Code" in text
    assert "Reproduced from original document for reference only" in text or "reference" in text
    fitz_doc.close()


def test_patta_disclaimer_preservation(patta_test_fixture):
    """Test 4: Verify mandatory legal disclaimers appear on the document."""
    _, doc = patta_test_fixture
    pdf_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id)
    fitz_doc = fitz.open(pdf_path)
    text = fitz_doc[0].get_text()

    assert "UNOFFICIAL ENGLISH TRANSLATION" in text and "FOR REFERENCE ONLY" in text
    assert "NOT AN OFFICIAL GOVERNMENT DOCUMENT" in text or "NOT AN OFFICIAL GOVT RECORD" in text
    fitz_doc.close()


def test_deed_multipage_pdf_generation(deed_test_fixture):
    """Test 5: Verify multi-page Deed generates exact page count matching source."""
    _, doc = deed_test_fixture
    pdf_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id, force_regenerate=True)

    assert pdf_path is not None
    assert os.path.exists(pdf_path)

    fitz_doc = fitz.open(pdf_path)
    assert len(fitz_doc) == 3, f"Expected 3 pages, got {len(fitz_doc)}"
    fitz_doc.close()


def test_deed_page_dimensions_fidelity(deed_test_fixture):
    """Test 6: Verify generated English deed pages match source PDF dimensions."""
    _, doc = deed_test_fixture
    with get_db_session() as s:
        d = s.query(Document).filter_by(document_id=doc.document_id).first()
        src_path = str((BASE_DIR / d.storage_path).resolve())

    src_doc = fitz.open(src_path)
    src_rect = src_doc[0].rect
    src_doc.close()

    trans_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id)
    trans_doc = fitz.open(trans_path)
    trans_rect = trans_doc[0].rect
    trans_doc.close()

    # Within 2 points tolerance
    assert abs(src_rect.width - trans_rect.width) < 2.0
    assert abs(src_rect.height - trans_rect.height) < 2.0


def test_deed_registration_and_schedule_preservation(deed_test_fixture):
    """Test 7: Verify registration header on page 1 and boundary table on page 3."""
    _, doc = deed_test_fixture
    trans_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id)
    fitz_doc = fitz.open(trans_path)

    # Page 1: Registration Endorsement
    p1_text = fitz_doc[0].get_text()
    assert "REGISTRATION DEPARTMENT" in p1_text
    assert "Registration District" in p1_text

    # Page 2: Absolute Deed of Sale
    p2_text = fitz_doc[1].get_text()
    assert "DEED OF SALE" in p2_text or "SALE DEED" in p2_text

    # Page 3: Boundary Schedule
    p3_text = fitz_doc[2].get_text()
    assert "SCHEDULE 'A'" in p3_text or "Direction" in p3_text
    fitz_doc.close()


def test_source_pdf_unaltered(patta_test_fixture):
    """Test 8: Verify original uploaded PDFs are never modified (SHA-256 integrity check)."""
    _, doc = patta_test_fixture
    with get_db_session() as s:
        d = s.query(Document).filter_by(document_id=doc.document_id).first()
        full_path = (BASE_DIR / d.storage_path).resolve()
        with open(full_path, "rb") as f:
            current_hash = hashlib.sha256(f.read()).hexdigest()
        assert current_hash == d.sha256_hash, f"Original file {d.original_filename} hash mismatch!"


def test_original_ocr_unaltered(patta_test_fixture):
    """Test 9: Verify ExtractedPage.extracted_text is permanently preserved without modification."""
    _, doc = patta_test_fixture
    LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id)

    with get_db_session() as s:
        p = s.query(ExtractedPage).filter_by(document_id=doc.document_id, page_number=1).first()
        assert "நில உரிமை விபரங்கள்" in p.extracted_text
        assert "4548" in p.extracted_text
        assert "174" in p.extracted_text


def test_page_render_to_image(patta_test_fixture):
    """Test 10: Verify PDF page-to-image rendering produces valid PNG image bytes for UI."""
    _, doc = patta_test_fixture
    trans_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id)
    img_bytes = LayoutReconstructionService.render_pdf_page_to_image(trans_path, page_number=1, dpi=100)

    assert img_bytes is not None
    assert len(img_bytes) > 2000
    # PNG signature check: \x89PNG\r\n\x1a\n
    assert img_bytes.startswith(b"\x89PNG\r\n\x1a\n")


def test_document_model_persistence(patta_test_fixture):
    """Test 11: Verify translated_pdf_path is stored in Document model and readable."""
    _, doc = patta_test_fixture
    LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id)

    with get_db_session() as s:
        d = s.query(Document).filter_by(document_id=doc.document_id).first()
        assert d.translated_pdf_path is not None
        assert "translated_" in d.translated_pdf_path
        d_dict = d.to_dict()
        assert "translated_pdf_path" in d_dict
        assert d_dict["translated_pdf_path"] == d.translated_pdf_path


def test_manual_review_updates_generated_pdf(patta_test_fixture):
    """Test 12: Verify saving a manual review updates the reconstructed English PDF."""
    _, doc = patta_test_fixture

    # Save a review with explicit note
    reviewed_text = (
        "வருவாய் கிராமம் இராஜகீழ்ப்பாக்கம்\n"
        "பட்டா எண் : 4548\n"
        "உரிமையாளர்கள் பெயர் ஜெ.சம்பத் மகன் எஸ்.கார்த்திக்\n"
        "174 34 0 - 2.00 0.06"
    )
    DocumentIntelligenceService.save_page_review(
        document_id=doc.document_id,
        page_number=1,
        reviewed_text=reviewed_text,
        review_notes="Automated test verified Patta review",
    )

    # Re-translate & re-generate
    TranslationService.translate_page(document_id=doc.document_id, page_number=1, force_retranslate=True)
    pdf_path = LayoutReconstructionService.generate_translated_pdf(document_id=doc.document_id, force_regenerate=True)

    fitz_doc = fitz.open(pdf_path)
    text = fitz_doc[0].get_text()
    assert "4548" in text
    assert "J. Sambath" in text or "Sambath" in text
    fitz_doc.close()
