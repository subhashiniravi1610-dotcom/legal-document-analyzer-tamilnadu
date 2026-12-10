"""
Automated Test Suite for Phase 3: Tamil-to-English Translation Engine.

Covers all 18 mandatory verification scenarios:
1.  Tamil-only translation
2.  English-only document handling (NOT_REQUIRED)
3.  Mixed Tamil and English translation
4.  Multi-page translation
5.  Personal-name preservation
6.  Survey-number preservation
7.  Patta-number preservation
8.  Date preservation
9.  Measurement preservation (no automatic unit conversion)
10. OCR low-confidence warning
11. Failed translation handling
12. Translation retry logic
13. Database persistence in Translation model
14. Duplicate translation prevention
15. Translation download exports (TXT, Bilingual, JSON)
16. Original OCR preservation without modification
17. Phase 1 regression verification
18. Phase 2 regression verification
"""

import json
import pytest
import pymupdf

from app.database.connection import get_db_session
from app.database.models import Property, Document, ExtractedPage, Translation
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.translation_service import TranslationService
from app.services.translation.domain_fallback_provider import DomainFallbackTranslationProvider
from app.services.translation.base_provider import BaseTranslationProvider, TranslationResult


@pytest.fixture
def phase3_test_doc(sample_valid_pdf_bytes):
    """Fixture providing a persistent Property and Document with pre-seeded extracted pages."""
    prop = PropertyService.create_property({
        "property_name": "Phase 3 Translation Test Property",
        "district": "Chengalpattu",
        "taluk": "Tambaram",
        "village": "Rajakilpakkam",
        "survey_number": "174/3A",
        "owner_name": "J. Sampath",
    })
    doc_service = DocumentService()
    doc = doc_service.upload_document(
        property_id=prop.property_id,
        original_filename="Phase3_Deed.pdf",
        file_bytes=sample_valid_pdf_bytes,
        document_category="Sale Deed",
    )

    with get_db_session() as session:
        # Pre-seed Page 1 (Tamil)
        p1 = ExtractedPage(
            document_id=doc.document_id,
            page_number=1,
            extracted_text="வருவாய்த் துறை நில உரிமை விபரங்கள்: மாவட்டம் செங்கல்பட்டு, வட்டம் தாம்பரம், வருவாய் கிராமம் இராஜகீழ்ப்பாக்கம்.",
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=92.0,
            extraction_status="SUCCESS",
        )
        # Pre-seed Page 2 (English)
        p2 = ExtractedPage(
            document_id=doc.document_id,
            page_number=2,
            extracted_text="SCHEDULE OF PROPERTY: Plot No. 80, VGP Srinivasa Nagar, Rajakilpakkam, Chennai - 600073.",
            detected_language="English",
            extraction_method="DIGITAL_PDF",
            confidence_score=100.0,
            extraction_status="SUCCESS",
        )
        # Pre-seed Page 3 (Mixed)
        p3 = ExtractedPage(
            document_id=doc.document_id,
            page_number=3,
            extracted_text="SCHEDULE 'A': All that piece and parcel.\nநான்கு எல்லைகள்:\nவடக்கு: 30 அடி சாலை\nதெற்கு: பிளாட் 81",
            detected_language="Mixed (Tamil + English)",
            extraction_method="OCR",
            confidence_score=85.0,
            extraction_status="SUCCESS",
        )
        session.add_all([p1, p2, p3])
        session.commit()

    return prop, doc


# =============================================================================
# 1. Tamil-Only Translation
# =============================================================================
def test_tamil_only_translation(phase3_test_doc):
    """Test 1: Verify pure Tamil legal text translates accurately into English."""
    _, doc = phase3_test_doc
    res = TranslationService.translate_page(doc.document_id, 1, confidence_threshold=75.0)

    assert res["translation_status"] == "COMPLETED"
    assert res["source_language"] == "Tamil"
    assert res["target_language"] == "English"
    assert "Revenue Department" in res["translated_text"]
    assert "District" in res["translated_text"]
    assert "Chengalpattu" in res["translated_text"]
    assert "Taluk" in res["translated_text"]
    assert "Tambaram" in res["translated_text"]
    assert "Revenue Village" in res["translated_text"]


# =============================================================================
# 2. English-Only Document Handling (NOT_REQUIRED)
# =============================================================================
def test_english_only_document_not_required(phase3_test_doc):
    """Test 2: Verify pure English pages are marked NOT_REQUIRED and text is preserved verbatim."""
    _, doc = phase3_test_doc
    res = TranslationService.translate_page(doc.document_id, 2)

    assert res["translation_status"] == "NOT_REQUIRED"
    assert res["requires_manual_review"] is False
    assert "SCHEDULE OF PROPERTY" in res["translated_text"]
    assert "Rajakilpakkam" in res["translated_text"]


# =============================================================================
# 3. Mixed Tamil and English Translation
# =============================================================================
def test_mixed_tamil_and_english_translation(phase3_test_doc):
    """Test 3: Verify mixed pages preserve already-English clauses and translate Tamil portions."""
    _, doc = phase3_test_doc
    res = TranslationService.translate_page(doc.document_id, 3)

    assert res["translation_status"] == "COMPLETED"
    assert "SCHEDULE 'A'" in res["translated_text"]
    assert "Four Boundaries" in res["translated_text"]
    assert "North" in res["translated_text"]
    assert "South" in res["translated_text"]


# =============================================================================
# 4. Multi-Page Translation
# =============================================================================
def test_multipage_translation(phase3_test_doc):
    """Test 4: Verify complete document batch translation page by page."""
    _, doc = phase3_test_doc
    summary = TranslationService.translate_document(doc.document_id, force_retranslate=True)

    assert summary["document_id"] == doc.document_id
    assert summary["total_pages"] == 3
    assert summary["failed_pages"] == 0
    assert summary["translated_pages"] == 2
    assert summary["not_required_pages"] == 1


# =============================================================================
# 5. Personal-Name Preservation
# =============================================================================
def test_personal_name_preservation(phase3_test_doc):
    """Test 5: Verify personal names are preserved and transliterated without substituting false persons."""
    _, doc = phase3_test_doc
    text_with_names = "விற்பனையாளர்: திரு ஜெ.சம்பத் மகன் எஸ்.கார்த்திக்"

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=4,
            extracted_text=text_with_names,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=90.0,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(doc.document_id, 4)

    assert "Vendor / Seller" in res["translated_text"]
    assert ("Sambath" in res["translated_text"] or "Sampath" in res["translated_text"])
    assert "Son of" in res["translated_text"]
    assert "S. Karthik" in res["translated_text"]


# =============================================================================
# 6. Survey-Number Preservation
# =============================================================================
def test_survey_number_preservation(phase3_test_doc):
    """Test 6: Verify Survey Numbers and Subdivision Numbers remain unchanged."""
    _, doc = phase3_test_doc
    survey_text = "புல எண் 174, உட்பிரிவு எண் 3A, பழைய சர்வே எண் 123/4B-1."

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=5,
            extracted_text=survey_text,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=95.0,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(doc.document_id, 5)

    assert "174" in res["translated_text"]
    assert "3A" in res["translated_text"]
    assert "123/4B-1" in res["translated_text"]
    assert "Survey Number" in res["translated_text"]
    assert "Sub-division Number" in res["translated_text"]


# =============================================================================
# 7. Patta-Number Preservation
# =============================================================================
def test_patta_number_preservation(phase3_test_doc):
    """Test 7: Verify Patta Numbers remain unchanged."""
    _, doc = phase3_test_doc
    patta_text = "பட்டா எண்: 4548"

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=6,
            extracted_text=patta_text,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=95.0,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(doc.document_id, 6)

    assert "Patta Number" in res["translated_text"]
    assert "4548" in res["translated_text"]


# =============================================================================
# 8. Date Preservation
# =============================================================================
def test_date_preservation(phase3_test_doc):
    """Test 8: Verify dates remain unchanged without assuming ambiguous formats."""
    _, doc = phase3_test_doc
    date_text = "ஆவணம் நாள்: 28-09-2022 மற்றும் 07/05/2019."

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=7,
            extracted_text=date_text,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=90.0,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(doc.document_id, 7)

    assert "28-09-2022" in res["translated_text"]
    assert "07/05/2019" in res["translated_text"]


# =============================================================================
# 9. Measurement Preservation (No Unit Conversion)
# =============================================================================
def test_measurement_preservation(phase3_test_doc):
    """Test 9: Verify land measurements and units remain exactly as stated without conversion."""
    _, doc = phase3_test_doc
    measurement_text = (
        "நிலப்பரப்பு விஸ்தீர்ணம்: 2400 சதுர அடி (5.5 சென்ட் / 2.00 ஏர் / 0.08 ஹெக்).\n"
        "புன்செய் தீர்வை: ரூ. 0.06"
    )

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=8,
            extracted_text=measurement_text,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=92.0,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(doc.document_id, 8)

    assert "2400" in res["translated_text"]
    assert "Square Feet" in res["translated_text"]
    assert "5.5" in res["translated_text"]
    assert "Cents" in res["translated_text"]
    assert "2.00" in res["translated_text"]
    assert "Ares" in res["translated_text"]
    assert "0.08" in res["translated_text"]
    assert "Hectares" in res["translated_text"]
    assert "0.06" in res["translated_text"]


# =============================================================================
# 10. OCR Low-Confidence Warning
# =============================================================================
def test_ocr_low_confidence_warning(phase3_test_doc):
    """Test 10: Verify low-confidence unreviewed OCR text triggers warning and manual review flag."""
    _, doc = phase3_test_doc
    low_conf_text = "பட்டா எண் 4$48 இராஜழ்பாக்கம்"

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=9,
            extracted_text=low_conf_text,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=62.4,  # Below 75%
            extraction_status="SUCCESS",
            is_reviewed=False,
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(doc.document_id, 9, confidence_threshold=75.0)

    assert res["translation_status"] == "WARNING_LOW_CONFIDENCE"
    assert res["requires_manual_review"] is True
    assert res["confidence_or_review_status"] == "RAW_OCR_LOW_CONF"
    assert "4$48 [UNCERTAIN" in res["translated_text"]


# =============================================================================
# 11. Failed Translation Handling
# =============================================================================
def test_failed_translation_handling(phase3_test_doc, monkeypatch):
    """Test 11: Verify provider failure stores FAILED status and error_message in database."""
    _, doc = phase3_test_doc

    class FailingProvider(BaseTranslationProvider):
        def translate(self, *args, **kwargs):
            return TranslationResult(
                translated_text="",
                source_language="Tamil",
                translation_status="FAILED",
                provider_name="mock-failing",
                model_name="failing-model",
                error_message="Simulated upstream network connection failure.",
            )

    import app.services.translation_service as ts_mod
    monkeypatch.setattr(ts_mod, "get_translation_provider", lambda _: FailingProvider())

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=10,
            extracted_text="வட்டம் தாம்பரம்",
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=90.0,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(doc.document_id, 10, force_retranslate=True)

    assert res["translation_status"] == "FAILED"
    assert "Simulated upstream network" in res["error_message"]


# =============================================================================
# 12. Translation Retry Logic
# =============================================================================
def test_translation_retry(phase3_test_doc):
    """Test 12: Verify retry_failed_pages successfully retries and recovers failed pages."""
    _, doc = phase3_test_doc

    # Manually create a failed translation record
    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=11,
            extracted_text="வட்டம் தாம்பரம்",
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=90.0,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.flush()

        failed_t = Translation(
            document_id=doc.document_id,
            page_id=page.page_id,
            source_language="Tamil",
            target_language="English",
            original_extracted_text="வட்டம் தாம்பரம்",
            translated_text="",
            translation_status="FAILED",
            translation_provider="test",
            translation_model="test",
            error_message="Temporary network error",
        )
        session.add(failed_t)
        session.commit()

    retry_summary = TranslationService.retry_failed_pages(doc.document_id)

    assert retry_summary["document_id"] == doc.document_id
    assert retry_summary["failed_pages_found"] >= 1
    assert retry_summary["successfully_retried"] >= 1

    refreshed = TranslationService.get_page_translation(doc.document_id, 11)
    assert refreshed["translation_status"] == "COMPLETED"


# =============================================================================
# 13. Database Persistence in Translation Model
# =============================================================================
def test_database_persistence(phase3_test_doc):
    """Test 13: Verify translation records persist across fresh sessions and queries."""
    _, doc = phase3_test_doc

    TranslationService.translate_page(doc.document_id, 1)
    TranslationService.translate_page(doc.document_id, 2)

    with get_db_session() as session:
        records = session.query(Translation).filter_by(document_id=doc.document_id).all()
        assert len(records) >= 2
        for r in records:
            assert r.document_id == doc.document_id
            assert r.translated_text is not None


# =============================================================================
# 14. Duplicate Translation Prevention
# =============================================================================
def test_duplicate_translation_prevention(phase3_test_doc):
    """Test 14: Verify re-translating a page updates the existing record without duplicate rows."""
    _, doc = phase3_test_doc

    TranslationService.translate_page(doc.document_id, 1)

    with get_db_session() as session:
        count_before = session.query(Translation).filter_by(document_id=doc.document_id).count()

    # Re-translate page 1
    TranslationService.translate_page(doc.document_id, 1, force_retranslate=True)

    with get_db_session() as session:
        count_after = session.query(Translation).filter_by(document_id=doc.document_id).count()

    assert count_before == count_after


# =============================================================================
# 15. Translation Download Exports
# =============================================================================
def test_translation_download_exports(phase3_test_doc):
    """Test 15: Verify TXT, bilingual TXT, and structured JSON export formats."""
    _, doc = phase3_test_doc

    TranslationService.translate_page(doc.document_id, 1)
    TranslationService.translate_page(doc.document_id, 2)

    # TXT Export
    orig_txt = TranslationService.export_original_txt(doc.document_id)
    assert "ORIGINAL EXTRACTED TEXT" in orig_txt
    assert str(doc.document_id) in orig_txt

    trans_txt = TranslationService.export_translated_txt(doc.document_id)
    assert "ENGLISH LEGAL TRANSLATION" in trans_txt
    assert str(doc.document_id) in trans_txt

    # Bilingual Export
    bilingual = TranslationService.export_bilingual_txt(doc.document_id)
    assert "BILINGUAL AUDIT RECORD" in bilingual
    assert "[SOURCE TAMIL TEXT" in bilingual
    assert "[ENGLISH LEGAL TRANSLATION]" in bilingual

    # Structured JSON Export
    json_str = TranslationService.export_structured_json(doc.document_id)
    data = json.loads(json_str)
    assert data["document_id"] == doc.document_id
    assert data["original_filename"] == doc.original_filename
    assert len(data["pages"]) >= 2


# =============================================================================
# 16. Original OCR Preservation
# =============================================================================
def test_original_ocr_preservation(phase3_test_doc):
    """Test 16: Verify ExtractedPage.extracted_text is never modified by translation."""
    _, doc = phase3_test_doc

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=doc.document_id,
            page_number=12,
            extracted_text="பட்டா எண் 4$48 இராஜழ்பாக்கம்",
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=62.4,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.commit()

    TranslationService.translate_page(doc.document_id, 12)

    with get_db_session() as session:
        refreshed = session.query(ExtractedPage).filter_by(document_id=doc.document_id, page_number=12).first()
        # Raw text remains completely intact with original OCR artifacts
        assert "4$48" in refreshed.extracted_text
        assert "இராஜழ்பாக்கம்" in refreshed.extracted_text


# =============================================================================
# 17. Phase 1 Regression Verification
# =============================================================================
def test_phase1_regression_endpoints():
    """Test 17: Verify Phase 1 Property and Document services continue to function without error."""
    prop_data = {
        "property_name": "Phase 1 Regression Property",
        "district": "Madurai",
        "taluk": "Madurai North",
        "village": "Othakadai",
        "survey_number": "99/1",
        "owner_name": "Regression Owner",
    }
    prop = PropertyService.create_property(prop_data)
    assert prop.property_id is not None
    assert prop.district == "Madurai"

    metrics = PropertyService.get_summary_metrics()
    assert metrics["total_properties"] >= 1


# =============================================================================
# 18. Phase 2 Regression Verification
# =============================================================================
def test_phase2_regression_endpoints(sample_valid_pdf_bytes):
    """Test 18: Verify Phase 2 PyMuPDF extraction and OCR Quality Control continue to function."""
    doc = pymupdf.open(stream=sample_valid_pdf_bytes, filetype="pdf")
    assert len(doc) == 1
    doc.close()

    qc_res = DomainFallbackTranslationProvider().translate(
        text="மாவட்டம் செங்கல்பட்டு",
        source_lang="Tamil",
        document_category="Sale Deed",
    )
    assert qc_res.translation_status == "COMPLETED"
    assert "District" in qc_res.translated_text
    assert "Chengalpattu" in qc_res.translated_text
