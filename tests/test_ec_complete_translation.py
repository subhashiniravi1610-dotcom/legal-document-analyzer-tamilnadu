"""
Phase 3 Complete EC Translation & Layout Validation Tests.
Covers:
- Complete TNREGINET CMap repair & bilingual structured block translation (offline domain fallback + mocked OpenAI)
- Exact layout preservation (page count, landscape dimensions, grid preservation, banner)
- Retention of all document numbers, survey numbers, monetary values, party names
- Zero hardcoded fake sample rows
- Quality validation checks (overlaps, out-of-bounds, missing IDs, [UNREADABLE IN SOURCE], low OCR confidence)
- Persistence & safe retrieval of validation JSON via LayoutReconstructionService
"""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import fitz
import pytest

from app.database.connection import get_db_session
from app.database.models import ExtractedPage, Translation
from app.services.document_generator.ec_layout_generator import ECLayoutGenerator
from app.services.document_generator.ec_validation import ECTranslationValidator
from app.services.document_generator.layout_reconstruction_service import LayoutReconstructionService
from app.services.document_service import DocumentService
from app.services.property_service import PropertyService
from app.services.translation.domain_fallback_provider import DomainFallbackTranslationProvider
from app.services.translation.openai_provider import OpenAITranslationProvider


import os

OPTIONAL_REAL_EC_PATH = Path(os.getenv("TEST_REAL_EC_PATH", "")) if os.getenv("TEST_REAL_EC_PATH") else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def test_domain_fallback_structured_blocks_and_cmap_repair():
    provider = DomainFallbackTranslationProvider()
    blocks = [
        {"id": "b1", "text": "சொாத்து விவரம்"},
        {"id": "b2", "text": "ஆவண எண்: 1101/2025"},
        {"id": "b3", "text": "மனை எண்: A12"},
        {"id": "b4", "text": "ரூ. 4500000/-"},
        {"id": "b5", "text": "R. Anand"},
    ]
    res = provider.translate_structured_blocks(blocks, document_category="Encumbrance Certificate (EC)", page_num=1)

    assert set(res.keys()) == {"b1", "b2", "b3", "b4", "b5"}
    assert "property" in res["b1"].lower() or "detail" in res["b1"].lower()
    assert "1101/2025" in res["b2"]
    assert "A12" in res["b3"]
    assert "4500000" in res["b4"]
    assert res["b5"] == "R. Anand"


def test_openai_structured_blocks_mocked_no_summary():
    provider = OpenAITranslationProvider(api_key="test-key-mocked")
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps({
                        "translations": {
                            "b1": "Document No. 1101/2025 Receipt",
                            "b2": "[UNREADABLE IN SOURCE]",
                        }
                    })
                )
            )
        ]
    )
    provider._client = mock_client

    blocks = [
        {"id": "b1", "text": "ஆவண எண் 1101/2025 ரசீது"},
        {"id": "b2", "text": "???"},
    ]
    res = provider.translate_structured_blocks(blocks, document_category="Encumbrance Certificate (EC)", page_num=1)
    assert res is not None
    assert res["b1"] == "Document No. 1101/2025 Receipt"
    assert res["b2"] == "[UNREADABLE IN SOURCE]"


def test_ec_complete_layout_preservation_on_synthetic_multi_page_ec(tmp_path):
    """Verify multi-page landscape EC coordinate preservation without hardcoded placeholder rows."""
    src_pdf = tmp_path / "synthetic_bilingual_ec.pdf"
    doc_in = fitz.open()
    for pno, lines in [
        (
            1,
            [
                "GOVERNMENT OF TAMILNADU - REGISTRATION DEPARTMENT",
                "S.R.O: Tambaram | Date: 15-Jun-2025 | Survey Details: 112/4A",
                "Document No./Year: 1101/2025 | Nature: Receipt | Executant: Indian Bank | Claimant: R. Anand",
                "Consideration Value: Rs. 45,00,000/- | PR Number: 3103/2020 | Plot No.: A12",
            ],
        ),
        (
            2,
            [
                "Document No./Year: 2202/2025 | Nature: Sale Deed | Executant: R. Anand | Claimant: A. Priya",
                "Consideration Value: Rs. 60,00,000/- | Market Value: Rs. 60,00,000/- | Survey: 112/4A",
            ],
        ),
        (
            3,
            [
                "Toll-free helpline: 1800 102 5174 | Mail: helpdesk@tnreginet.net",
            ],
        ),
    ]:
        pg = doc_in.new_page(width=842, height=595)
        y = 55
        for ln in lines:
            pg.insert_text((40, y), ln, fontsize=9)
            y += 22
    doc_in.save(str(src_pdf))
    doc_in.close()

    fixture_path = OPTIONAL_REAL_EC_PATH if (OPTIONAL_REAL_EC_PATH and OPTIONAL_REAL_EC_PATH.exists()) else src_pdf
    before_hash = _sha256(fixture_path)
    out_pdf = tmp_path / "ec_english_out.pdf"

    gen = ECLayoutGenerator(original_pdf_path=str(fixture_path))
    result_path = gen.generate(
        output_pdf_path=str(out_pdf),
        pages_data=[],
        document_category="Encumbrance Certificate (EC)",
        provider_name="domain",
    )

    assert _sha256(fixture_path) == before_hash, "Original EC PDF must remain completely untouched!"
    assert Path(result_path).exists()

    val_report = gen.last_validation_report
    assert val_report is not None
    assert val_report["source_page_count"] == 3
    assert val_report["translated_page_count"] == 3
    assert val_report["page_count_match"] is True
    assert len(val_report["per_page"]) == 3

    with fitz.open(result_path) as out_doc:
        assert len(out_doc) == 3
        full_text = []
        for page in out_doc:
            assert 835 <= page.rect.width <= 850
            assert 588 <= page.rect.height <= 605
            ptxt = page.get_text("text")
            assert "UNOFFICIAL ENGLISH TRANSLATION" in ptxt
            full_text.append(ptxt)

        joined = "\n".join(full_text)
        # No hardcoded legacy placeholder sample
        assert "J. Sampath" not in joined
        assert "Plot No. 80" not in joined

        if fixture_path == src_pdf:
            for required_token in ("1101/2025", "2202/2025", "3103/2020", "112/4A", "60,00,000", "45,00,000", "1800 102 5174", "Indian Bank", "A12"):
                assert required_token in joined, f"Missing expected EC content: {required_token}"

    for p_rep in val_report["per_page"]:
        assert p_rep["remaining_tamil_blocks"] == []
        assert p_rep["missing_doc_numbers"] == []


def test_ec_fallback_unreadable_and_low_confidence_flagging(tmp_path):
    out_pdf = tmp_path / "ec_fallback_low_conf.pdf"
    gen = ECLayoutGenerator(original_pdf_path=None)

    pages_data = [
        {
            "page_number": 1,
            "source_text": "Doc 100/2020 Survey 12/1 Rs. 500000/- ???",
            "translated_text": "Document No: 100/2020\nSurvey No: 12/1\nMarket Value: Rs. 500000/-\n[UNREADABLE IN SOURCE]",
            "confidence_score": 48.5,
        },
        {
            "page_number": 2,
            "source_text": "Page 2 Remark: Verified Copy",
            "translated_text": "Page 2 Remark: Verified Copy",
            "confidence_score": 96.0,
        },
    ]

    out_path = gen.generate(output_pdf_path=str(out_pdf), pages_data=pages_data)
    assert Path(out_path).exists()
    with fitz.open(out_path) as pdf_doc:
        assert len(pdf_doc) == 2
        txt_p1 = pdf_doc[0].get_text("text")
        assert "[UNREADABLE IN SOURCE]" in txt_p1
        assert "100/2020" in txt_p1

    val = gen.last_validation_report
    assert val["overall_status"] == "WARNINGS_REVIEW_REQUIRED"
    assert len(val["unreadable_or_low_confidence_blocks"]) >= 1


def test_ec_validator_detects_overlap_and_missing_identifier(tmp_path):
    src_pdf = tmp_path / "src_tiny.pdf"
    out_pdf = tmp_path / "out_tiny.pdf"

    d1 = fitz.open()
    p1 = d1.new_page(width=842, height=595)
    p1.insert_text((50, 50), "Document 9999/2025 Survey 55/2B Rs. 250000/- Date 10-05-2025")
    d1.save(str(src_pdf))
    d1.close()

    d2 = fitz.open()
    p2 = d2.new_page(width=842, height=595)
    p2.insert_text((50, 50), "Translated Header Only")
    d2.save(str(out_pdf))
    d2.close()

    metrics = [
        {
            "page_number": 1,
            "ocr_confidence": 92.0,
            "translation_confidence": 90.0,
            "inserted_boxes": [
                {"id": "a", "rect": [10.0, 10.0, 120.0, 50.0], "text": "Translated Header", "overflow": False},
                {"id": "b", "rect": [20.0, 20.0, 130.0, 60.0], "text": "Only", "overflow": True},
            ],
            "low_confidence_blocks": [],
        }
    ]
    report = ECTranslationValidator.validate(str(src_pdf), str(out_pdf), metrics)
    assert report["overall_status"] == "WARNINGS_REVIEW_REQUIRED"
    pg = report["per_page"][0]
    assert pg["page_status"] == "NEEDS_HUMAN_REVIEW"
    assert "9999/2025" in pg["missing_doc_numbers"]
    assert len(pg["overlapping_blocks"]) == 1
    assert len(pg["overflow_blocks"]) == 1


def test_layout_reconstruction_service_ec_pipeline_and_validation_json():
    prop = PropertyService.create_property({
        "property_name": "EC Validation Pipeline Test",
        "district": "Coimbatore",
        "taluk": "Coimbatore North",
        "village": "Kalapatti",
        "survey_number": "112/4A",
        "owner_name": "K. Sundaram",
    })
    doc_service = DocumentService()

    # Build a 2-page digital EC PDF
    pdf = fitz.open()
    page1 = pdf.new_page(width=842, height=595)
    page1.insert_text((40, 60), "Document No./Year: 2202/2025 | Date: 18-Feb-2025 | Plot No. A12")
    page2 = pdf.new_page(width=842, height=595)
    page2.insert_text((40, 60), "Helpline: 1800 102 5174 | Mail: helpdesk@tnreginet.net")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    doc = doc_service.upload_document(
        property_id=prop.property_id,
        original_filename="EC_Test_Pipeline.pdf",
        file_bytes=pdf_bytes,
        document_category="Encumbrance Certificate (EC)",
    )

    with get_db_session() as session:
        for pno, txt in [
            (1, "Document No./Year: 2202/2025 | Date: 18-Feb-2025 | Plot No. A12"),
            (2, "Helpline: 1800 102 5174 | Mail: helpdesk@tnreginet.net"),
        ]:
            ep = ExtractedPage(
                document_id=doc.document_id,
                page_number=pno,
                extracted_text=txt,
                detected_language="English",
                extraction_method="DIGITAL_PDF",
                confidence_score=99.0,
                extraction_status="SUCCESS",
            )
            session.add(ep)
            session.flush()
            session.add(
                Translation(
                    document_id=doc.document_id,
                    page_id=ep.page_id,
                    source_language="English",
                    target_language="English",
                    original_extracted_text=txt,
                    translated_text=txt,
                    translation_status="NOT_REQUIRED",
                    translation_provider="system",
                    translation_model="passthrough",
                )
            )
        session.commit()

    out_pdf = LayoutReconstructionService.generate_translated_pdf(
        doc.document_id,
        force_regenerate=True,
        provider_name="domain",
    )
    assert Path(out_pdf).exists()

    val_report = LayoutReconstructionService.get_validation_report(doc.document_id)
    assert val_report is not None
    assert val_report["source_page_count"] == 2
    assert val_report["translated_page_count"] == 2
    assert val_report["page_count_match"] is True
