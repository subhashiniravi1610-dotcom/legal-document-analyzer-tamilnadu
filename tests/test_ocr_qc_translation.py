"""
Automated Test Suite for OCR Quality Control & Legal Translation Layer.

Tests:
1. Configurable OCR confidence threshold (not hardcoded, not treated as verified accuracy).
2. Low-confidence page identification and warning generation.
3. Character-level and token-level anomaly detection.
4. Property entity extraction and uncertainty identification (Patta, Survey, Village, Owner).
5. Non-destructive manual review workflow & immutable preservation of raw OCR.
6. Translation of raw OCR text with prominent uncertainty warning.
7. Translation of manually reviewed text with verified source provenance.
8. Prohibition of character invention (never silently invent missing characters).
9. Demonstration with real PATTA OCR text (~62.1% confidence test case).
"""

import os
import pytest
from app.database.connection import get_db_session
from app.database.models import Document, ExtractedPage
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.ocr_quality_control import OCRQualityControlService
from app.services.translation_service import TranslationService
from app.services.document_intelligence import DocumentIntelligenceService


@pytest.fixture
def test_doc(sample_valid_pdf_bytes):
    """Fixture providing a persistent Property and Document for testing."""
    prop = PropertyService.create_property({
        "property_name": "QC Test Property",
        "district": "Chengalpattu",
        "taluk": "Tambaram",
        "village": "Rajakilpakkam",
        "survey_number": "174",
        "owner_name": "J. Sampath",
    })
    doc_service = DocumentService()
    doc = doc_service.upload_document(
        property_id=prop.property_id,
        original_filename="QC_Test_Doc.pdf",
        file_bytes=sample_valid_pdf_bytes,
        document_category="Patta",
    )
    return doc


def test_configurable_ocr_threshold():
    """Verify that OCR confidence threshold is fully configurable and not hardcoded."""
    sample_page = {
        "page_number": 1,
        "confidence_score": 72.0,
        "extracted_text": "வட்டம் தாம்பரம்",
        "extraction_method": "OCR",
        "is_reviewed": False,
    }

    # At 70.0% threshold, 72.0% meets threshold
    res_70 = OCRQualityControlService.assess_page_quality(sample_page, threshold=70.0)
    assert res_70["is_below_threshold"] is False
    assert res_70["threshold_used"] == 70.0

    # At 75.0% threshold, 72.0% is flagged below threshold
    res_75 = OCRQualityControlService.assess_page_quality(sample_page, threshold=75.0)
    assert res_75["is_below_threshold"] is True
    assert res_75["threshold_used"] == 75.0
    assert "below the recommended threshold" in res_75["warning_message"]

    # At 85.0% threshold, 72.0% is flagged with higher confidence gap
    res_85 = OCRQualityControlService.assess_page_quality(sample_page, threshold=85.0)
    assert res_85["is_below_threshold"] is True
    assert res_85["confidence_gap"] == 13.0


def test_anomaly_and_symbol_detection():
    """Verify detection of OCR scan noise, suspicious symbols, and corrupted numeric sequences."""
    text_with_noise = "பட்டா எண் 4$48\n00!9/0103/03/!43!49\nவட்டம் தாம்பரம் ^.1\n9|2822"
    anomalies = OCRQualityControlService.detect_anomalies(text_with_noise)

    assert len(anomalies) >= 3
    types_found = {a["type"] for a in anomalies}
    assert "SUSPICIOUS_SYMBOL" in types_found

    # Specifically check that symbol '$' was flagged
    dollar_anomaly = next((a for a in anomalies if a["character"] == "$"), None)
    assert dollar_anomaly is not None
    assert dollar_anomaly["line_number"] == 1


def test_property_entity_extraction_and_corruption_flagging():
    """Verify extraction and uncertainty flagging for key Tamil Nadu property entities."""
    sample_patta_text = (
        "மாவட்டம் செங்கல்பட்டு\n"
        "வட்டம் தாம்பரம்\n"
        "வருவாய் கிராமம் இராஜழ்பாக்கம்\n"
        "பட்டா எண் 4$48\n"
        "உரிமையாளர்கள் பெயர் ஜெசம்பத மகன் எஸ்கார்த்திக\n"
        "174\n"
        "34\n"
        "2.00\n"
        "0.06\n"
        "35/05/140/04548/40031"
    )
    entities = OCRQualityControlService.extract_property_entities(sample_patta_text)
    entity_map = {e["entity_type"]: e for e in entities}

    # 1. Patta Number corrupted with '$'
    assert "PATTA_NUMBER" in entity_map
    assert entity_map["PATTA_NUMBER"]["raw_value"] == "4$48"
    assert entity_map["PATTA_NUMBER"]["status"] == "CORRUPTED_VALUE"

    # 2. District & Taluk verified
    assert entity_map["DISTRICT"]["raw_value"] == "செங்கல்பட்டு"
    assert entity_map["DISTRICT"]["status"] == "VERIFIED"
    assert entity_map["TALUK"]["raw_value"] == "தாம்பரம்"
    assert entity_map["TALUK"]["status"] == "VERIFIED"

    # 3. Village corrupted with garbled 'ழ்பாக்கம்'
    assert entity_map["VILLAGE"]["raw_value"] == "இராஜழ்பாக்கம்"
    assert entity_map["VILLAGE"]["status"] == "CORRUPTED_VALUE"

    # 4. Survey & Subdivision
    assert entity_map["SURVEY_NUMBER"]["raw_value"] == "174"
    assert entity_map["SUBDIVISION_NUMBER"]["raw_value"] == "34"

    # 5. Owner name flagged for missing pulli
    assert "OWNER_NAME" in entity_map
    assert "ஜெசம்பத" in entity_map["OWNER_NAME"]["raw_value"]
    assert entity_map["OWNER_NAME"]["status"] == "UNCERTAIN"


def test_manual_review_preserves_original_ocr(test_doc):
    """Verify manual review workflow saves reviewed_text without modifying original extracted_text."""
    orig_text = "வட்டம் தாம்பரம் பட்டா எண் 4$48"

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=test_doc.document_id,
            page_number=1,
            extracted_text=orig_text,
            detected_language="Tamil",
            extraction_method="OCR",
            ocr_engine="EasyOCR",
            confidence_score=62.4,
            extraction_status="SUCCESS",
            is_reviewed=False,
        )
        session.add(page)
        session.commit()

    # User reviews and corrects the text
    corrected_text = "வட்டம் தாம்பரம் பட்டா எண் 4548"
    review_res = DocumentIntelligenceService.save_page_review(
        document_id=test_doc.document_id,
        page_number=1,
        reviewed_text=corrected_text,
        review_notes="Corrected Patta number from 4$48 to 4548",
    )

    assert review_res["is_reviewed"] is True
    assert review_res["reviewed_text"] == corrected_text
    # CRITICAL: Original extracted_text must remain 100% unaltered
    assert review_res["extracted_text"] == orig_text

    # Verify directly from database
    with get_db_session() as session:
        refreshed_page = (
            session.query(ExtractedPage)
            .filter_by(document_id=test_doc.document_id, page_number=1)
            .first()
        )
        assert refreshed_page.extracted_text == orig_text
        assert refreshed_page.reviewed_text == corrected_text
        assert refreshed_page.is_reviewed is True

    # Test reset review
    reset_res = DocumentIntelligenceService.reset_page_review(test_doc.document_id, 1)
    assert reset_res["is_reviewed"] is False
    assert reset_res["reviewed_text"] is None
    assert reset_res["extracted_text"] == orig_text


def test_translate_raw_ocr_with_prominent_warning(test_doc):
    """Verify translating unreviewed low-confidence OCR produces prominent warning and records provenance."""
    raw_ocr = "வருவாய் கிராமம் இராஜழ்பாக்கம் பட்டா எண் 4$48"

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=test_doc.document_id,
            page_number=2,
            extracted_text=raw_ocr,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=62.1,  # Below 75% threshold
            extraction_status="SUCCESS",
            is_reviewed=False,
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(
        document_id=test_doc.document_id,
        page_number=2,
        confidence_threshold=75.0,
    )

    # Verify Provenance and Warning
    assert res["translation_source"] == "RAW_OCR_TEXT"
    assert res["translation_status"] == "WARNING_LOW_CONFIDENCE"
    assert res["translation_warning"] is not None
    assert "PROMINENT OCR UNCERTAINTY WARNING" in res["translation_warning"]
    assert "62.1%" in res["translation_warning"]

    # Verify Requirement 9: Never silently invent characters
    assert "4$48 [UNCERTAIN" in res["translated_text"]
    assert "Rajazhpakkam [UNCERTAIN" in res["translated_text"]


def test_translate_reviewed_text_provenance(test_doc):
    """Verify translating reviewed text records MANUALLY_REVIEWED_TEXT and has no unreviewed warning."""
    raw_ocr = "வருவாய் கிராமம் இராஜழ்பாக்கம் பட்டா எண் 4$48"
    corrected = "வருவாய் கிராமம் ராஜகீழ்ப்பாக்கம் பட்டா எண் 4548"

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=test_doc.document_id,
            page_number=3,
            extracted_text=raw_ocr,
            reviewed_text=corrected,
            detected_language="Tamil",
            extraction_method="OCR",
            is_reviewed=True,
            confidence_score=62.1,
            extraction_status="SUCCESS",
        )
        session.add(page)
        session.commit()

    res = TranslationService.translate_page(
        document_id=test_doc.document_id,
        page_number=3,
        confidence_threshold=75.0,
    )

    # Verify Provenance
    assert res["translation_source"] == "MANUALLY_REVIEWED_TEXT"
    assert res["translation_status"] == "COMPLETED"
    assert res["translation_warning"] is None

    # Verify output uses corrected entities
    assert "Revenue Village" in res["translated_text"]
    assert "Rajakilpakkam" in res["translated_text"]
    assert "Patta Number" in res["translated_text"]
    assert "4548" in res["translated_text"]
    assert "4$48" not in res["translated_text"]


def test_patta_pdf_qc_and_translation_demonstration(test_doc):
    """
    Demonstrate the complete warning, review, and translation workflow on PATTA OCR text.
    Uses its reported ~62.1% confidence as the initial test case.
    """
    patta_raw_ocr = (
        "9|2822. 11.32 ^.1\n"
        "வட்டாட்சியர் அலவலக்\n"
        "இணையசேவை * நில உரிமை விபரங்கள்\n"
        "தமிழக அரசு வருவாய்த் துறை\n"
        "10(1) பிரிவு\n"
        "மாவட்டம் செங்கல்பட்டு\n"
        "வட்டம் தாம்பரம்\n"
        "வருவாய் கிராமம் இராஜழ்பாக்கம்\n"
        "பட்டா எண் 4$48\n"
        "உரிமையாளர்கள் பெயர் ஜெசம்பத மகன் எஸ்கார்த்திக\n"
        "174\n"
        "34\n"
        "2.00\n"
        "0.06\n"
        "35/05/140/04548/40031"
    )

    with get_db_session() as session:
        page = ExtractedPage(
            document_id=test_doc.document_id,
            page_number=10,
            extracted_text=patta_raw_ocr,
            detected_language="Tamil",
            extraction_method="OCR",
            confidence_score=62.1,  # 62.1% test case
            extraction_status="SUCCESS",
            is_reviewed=False,
        )
        session.add(page)
        session.commit()

    # Step 1: Quality Control Evaluation at 75% threshold
    qc_res = OCRQualityControlService.assess_page_quality(page.to_dict(), threshold=75.0)

    assert qc_res["is_below_threshold"] is True
    assert qc_res["confidence_score"] == 62.1
    assert qc_res["severity"] in ("HIGH", "WARNING")
    assert qc_res["requires_review"] is True

    # Confirm corrupt Patta '4$48' is identified
    patta_ent = next((e for e in qc_res["entities"] if e["entity_type"] == "PATTA_NUMBER"), None)
    assert patta_ent is not None
    assert patta_ent["raw_value"] == "4$48"
    assert patta_ent["status"] == "CORRUPTED_VALUE"

    # Step 2: Translate Raw OCR -> Triggers prominent uncertainty warning
    raw_trans = TranslationService.translate_page(test_doc.document_id, 10, confidence_threshold=75.0)
    assert raw_trans["translation_source"] == "RAW_OCR_TEXT"
    assert raw_trans["translation_status"] == "WARNING_LOW_CONFIDENCE"
    assert raw_trans["translation_warning"] is not None
    assert "PROMINENT OCR UNCERTAINTY WARNING" in raw_trans["translation_warning"]
    assert "4$48 [UNCERTAIN" in raw_trans["translated_text"]

    # Step 3: User Manual Review
    reviewed_patta = patta_raw_ocr.replace("4$48", "4548").replace("இராஜழ்பாக்கம்", "இராஜகீழ்ப்பாக்கம்").replace("ஜெசம்பத", "ஜெ.சம்பத்").replace("எஸ்கார்த்திக", "எஸ்.கார்த்திக்")
    DocumentIntelligenceService.save_page_review(
        document_id=test_doc.document_id,
        page_number=10,
        reviewed_text=reviewed_patta,
        review_notes="Verified Patta No 4548 from e-Services reference and corrected village name.",
    )

    # Step 4: Translate Reviewed Text -> High Integrity
    reviewed_trans = TranslationService.translate_page(test_doc.document_id, 10, confidence_threshold=75.0)
    assert reviewed_trans["translation_source"] == "MANUALLY_REVIEWED_TEXT"
    assert reviewed_trans["translation_status"] == "COMPLETED"
    assert reviewed_trans["translation_warning"] is None
    assert "4548" in reviewed_trans["translated_text"]
    assert "Rajakilpakkam" in reviewed_trans["translated_text"]

    # Step 5: Verify Original OCR remains untouched in database
    with get_db_session() as session:
        final_page = session.query(ExtractedPage).filter_by(document_id=test_doc.document_id, page_number=10).first()
        assert "4$48" in final_page.extracted_text, "Original OCR must be preserved permanently!"
        assert final_page.is_reviewed is True
