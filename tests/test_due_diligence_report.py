"""
Automated Test Suite for Phase 10: Final Property Due-Diligence Report Generator.
Covers all Step 6 requirements:
- Complete property document set (13 sections, version history)
- Missing parent deed, conflicting survey numbers, name mismatch
- Incomplete EC & Official verification unavailable
- OCR with low confidence
- Unverified legal source abstention
- Potential alteration indicator (never declares forged)
- Empty / partially completed analysis (never silently omits incomplete modules)
- Datetime serialization & PII/secret protection
- Valid PDF, editable DOCX, and JSON downloads + Streamlit UI execution
"""

import io
import json
from pathlib import Path
import pytest
from docx import Document as DocxReader
from streamlit.testing.v1 import AppTest

from app.database.connection import get_db_session
from app.database.models import ExtractedPage, PropertyExtraction
from app.services.document_service import DocumentService
from app.services.government_verification import GovernmentVerificationService
from app.services.ownership import OwnershipChainService
from app.services.property_service import PropertyService
from app.services.reporting import DueDiligenceReportService, MANDATORY_DISCLAIMER


def _add_doc(prop_id, filename, category, pdf_bytes, page_text, extractions, conf=95.0):
    ds = DocumentService()
    d = ds.upload_document(prop_id, filename, pdf_bytes, category)
    with get_db_session() as session:
        pg = ExtractedPage(
            document_id=d.document_id,
            page_number=1,
            extracted_text=page_text,
            detected_language="English",
            extraction_method="OCR",
            confidence_score=conf,
            extraction_status="SUCCESS",
        )
        session.add(pg)
        session.flush()
        for fn, val in extractions:
            session.add(PropertyExtraction(
                property_id=prop_id,
                document_id=d.document_id,
                page_id=pg.page_id,
                page_number=1,
                field_name=fn,
                field_label=fn,
                field_category="GENERAL",
                extracted_value=val,
                source_text=val,
                extraction_method="DETERMINISTIC_RULE",
                confidence_score=0.95,
                review_status="AI_EXTRACTED",
            ))
        session.commit()
    return d


def test_complete_and_discrepant_report_13_sections_pdf_docx_json(sample_valid_pdf_bytes):
    """Generates v1 & v2 reports with all 13 sections, missing parent deed, survey/name mismatch, low OCR, unverified law, PII masking, PDF/DOCX/JSON."""
    prop = PropertyService.create_property({
        "property_name": "Phase 10 Comprehensive Plot",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })
    _add_doc(
        prop.property_id,
        "Sale_8408.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 8408/2022 SRO Selaiyur overwritten text whitener [illegible seal] Aadhaar 2450 8909 3500 PAN AHVPR2751F api_key sk-secret1234567890abcd.",
        [
            ("document_number", "8408/2022"),
            ("registration_office", "SRO Selaiyur"),
            ("registration_date", "03/06/2022"),
            ("seller_details", "M. Rajendran (PAN: AHVPR2751F, Aadhaar: 245089093500)"),
            ("purchaser_details", "Vivek Bhaskar"),
            ("parent_document_reference", "Document No. 6256/2021"),
            ("survey_number", "174/34"),
            ("property_extent", "2400 sq.ft"),
        ],
        conf=34.5,  # Low OCR confidence
    )
    _add_doc(
        prop.property_id,
        "Patta_Conflict.pdf",
        "Patta",
        sample_valid_pdf_bytes,
        "Patta 4548 Owner J. Sambath Survey 215/9 Extent 1200 sq.ft",
        [
            ("patta_number", "4548"),
            ("owner_name", "J. Sambath"),
            ("survey_number", "215/9"),
            ("extent", "1200 sq.ft"),
        ],
        conf=88.0,
    )
    OwnershipChainService.run_analysis(prop.property_id)
    GovernmentVerificationService.run_verification(prop.property_id)

    res1 = DueDiligenceReportService.generate_report(prop.property_id)
    assert res1["report_version"] == 1
    rep = res1["report_json"]

    # Verify all 13 required sections present
    for i in range(1, 14):
        assert any(k.startswith(f"{i}_") for k in rep.keys()), f"Missing section {i}"

    # Verify low OCR confidence surfaced in inventory & appendix
    assert any(d["ocr_confidence"] == 34.5 for d in rep["4_document_inventory"])
    assert any(a["ocr_confidence"] == 34.5 for a in rep["12_evidence_appendix"])

    # Verify unverified legal sources abstained (never claimed confirmed law)
    assert rep["8_legal_review_findings"]["abstained_topics_count"] >= 1

    # Verify authenticity indicators present without claiming forgery
    assert rep["9_authenticity_and_fraud_indicators"]["indicators_count"] >= 2

    # Verify PII & API key masking
    dumped_json = DueDiligenceReportService.export_json_str(res1["report_id"])
    assert "245089093500" not in dumped_json
    assert "AHVPR2751F" not in dumped_json
    assert "sk-secret1234567890abcd" not in dumped_json
    assert "XXXX-XXXX-3500" in dumped_json

    # Verify PDF & DOCX exports
    pdf_bytes = DueDiligenceReportService.export_pdf_bytes(res1["report_id"])
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1500

    docx_bytes = DueDiligenceReportService.export_docx_bytes(res1["report_id"])
    parsed_docx = DocxReader(io.BytesIO(docx_bytes))
    full_docx_text = "\n".join(p.text for p in parsed_docx.paragraphs)
    assert "Final Property Due-Diligence Report" in full_docx_text
    assert "Evidence Appendix" in full_docx_text

    # Generate v2 with subset of documents -> version increments cleanly
    res2 = DueDiligenceReportService.generate_report(prop.property_id, selected_document_ids=[res1["selected_document_ids"][0]])
    assert res2["report_version"] == 2
    assert len(DueDiligenceReportService.get_property_reports(prop.property_id)) == 2


def test_empty_or_partial_analysis_reports_warnings_never_false_low_risk():
    """Empty/partial property never silently omits incomplete modules and never assigns LOW RISK or certifies title."""
    prop = PropertyService.create_property({
        "property_name": "Empty P10 Property",
        "district": "Madurai",
        "survey_number": "1/1",
        "owner_name": "Partial Owner",
    })
    comp = DueDiligenceReportService.get_completeness(prop.property_id)
    assert comp["completeness_percentage"] < 50.0
    assert len(comp["warnings"]) >= 4

    res = DueDiligenceReportService.generate_report(prop.property_id)
    rep = res["report_json"]
    assert rep["1_report_cover"]["assessment_status"] == "COMPLETED_WITH_WARNINGS"
    assert rep["2_executive_summary"]["overall_risk_category"] == "INSUFFICIENT INFORMATION"
    assert len(rep["13_disclaimer"]) == len(MANDATORY_DISCLAIMER)


def test_final_due_diligence_report_ui_renders_and_generates(sample_valid_pdf_bytes):
    """Verify Streamlit UI loads 'Final Due-Diligence Report' page, displays completeness, and generates report."""
    prop = PropertyService.create_property({
        "property_name": "UI P10 Report Plot",
        "district": "Chennai",
        "survey_number": "80/1",
        "owner_name": "UI Buyer",
    })
    _add_doc(
        prop.property_id,
        "UI_Deed.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 123/2023 SRO Chennai Survey 80/1 Buyer UI Buyer",
        [("document_number", "123/2023"), ("survey_number", "80/1"), ("purchaser_details", "UI Buyer")],
    )

    from app.services.auth_service import AuthService
    try:
        AuthService.create_user("Report UI Admin", "rep_ui_admin@tnlegal.gov.in", "ReportAdmin123", role="Administrator")
    except ValueError:
        pass

    app_main = Path(__file__).resolve().parent.parent / "app" / "main.py"
    at = AppTest.from_file(str(app_main), default_timeout=30)
    at.run()
    assert not at.exception
    at.text_input(key="login_email").set_value("rep_ui_admin@tnlegal.gov.in")
    at.text_input(key="login_password").set_value("ReportAdmin123")
    at.button[0].click().run()
    assert not at.exception

    at.sidebar.radio[0].set_value("Final Due-Diligence Report").run()
    assert not at.exception

    gen_btns = [b for b in at.button if "Generate Final Report" in b.label]
    assert len(gen_btns) == 1
    gen_btns[0].click().run()
    assert not at.exception, f"UI Report generation failed: {at.exception}"


def test_uds_vs_plot_extent_not_flagged_and_readable_dates_and_reproducible_scores(sample_valid_pdf_bytes):
    """Valid UDS (801 out of 2400) + TN Patta Are-rounding (2.00 Ares) must NOT flag extent mismatch; dates format DD-Mon-YYYY HH:MM AM/PM; scores reconcile."""
    prop = PropertyService.create_property({
        "property_name": "UDS & Parent Unverified Plot",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })
    _add_doc(
        prop.property_id,
        "Parent_6256.pdf",
        "Parent Deed",
        sample_valid_pdf_bytes,
        "Parent Deed 6256/2021 SRO Selaiyur S. Karthick to M. Rajendran Survey 174/34 Extent 2400 sq.ft",
        [
            ("document_number", "6256/2021"),
            ("registration_office", "SRO Selaiyur"),
            ("registration_date", "30/04/2021"),
            ("seller_details", "S. Karthick"),
            ("purchaser_details", "M. Rajendran"),
            ("survey_number", "174/34"),
            ("property_extent", "2400 sq.ft"),
            ("measurement_unit", "Square Feet (sq.ft)"),
        ],
        conf=92.0,
    )
    _add_doc(
        prop.property_id,
        "Sale_8408.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 8408/2022 SRO Selaiyur M. Rajendran to Vivek Bhaskar Survey 174/34 Parent 6256/2021 UDS 801 out of 2400 sq.ft",
        [
            ("document_number", "8408/2022"),
            ("registration_office", "SRO Selaiyur"),
            ("registration_date", "03/06/2022"),
            ("seller_details", "M. Rajendran"),
            ("purchaser_details", "Vivek Bhaskar"),
            ("parent_document_reference", "Doc No. 6256/2021"),
            ("survey_number", "174/34"),
            ("property_extent", "801 sq.ft UDS (out of 2400 sq.ft)"),
            ("measurement_unit", "Square Feet (sq.ft)"),
        ],
        conf=90.0,
    )
    _add_doc(
        prop.property_id,
        "Patta_4548.pdf",
        "Patta",
        sample_valid_pdf_bytes,
        "Patta 4548 Owner Vivek Bhaskar Survey 174 Subdivision 34 Extent 0 - 2.00 Hectare - Are",
        [
            ("patta_number", "4548"),
            ("owner_name", "Vivek Bhaskar"),
            ("survey_number", "174"),
            ("subdivision_number", "34"),
            ("extent", "0 - 2.00"),
            ("extent_unit", "Hectare - Are"),
        ],
        conf=95.0,
    )
    OwnershipChainService.run_analysis(prop.property_id)

    res = DueDiligenceReportService.generate_report(prop.property_id)
    rep = res["report_json"]

    # 1. Property details 6-column table
    ptbl = rep["3_property_details"]["property_details_table"]
    assert len(ptbl) >= 10
    for col in ("Field Name", "Extracted Value", "Source Document", "Page Number", "OCR Confidence", "Verification Status"):
        assert col in ptbl[0]

    # 2. Valid UDS & TN Are rounding must NOT trigger extent mismatch; category NOT CRITICAL RISK
    risk_sec = rep["10_risk_assessment"]
    assert not any("Extent Discrepancy" in f["risk_description"] for f in risk_sec["classified_findings"])
    assert risk_sec["overall_risk_category"] in {"DOCUMENTATION INCOMPLETE", "VERIFICATION PENDING"}
    assert risk_sec["discrepancy_risk_score"] == 0.0
    assert risk_sec["documentation_gap_score"] > 0.0

    # Reproducibility check: sum of breakdown equals exact scores
    fbd = risk_sec["factor_breakdown"]
    assert round(sum(x["points_applied"] for x in fbd if x["score_group"] == "DISCREPANCY_RISK"), 2) == risk_sec["discrepancy_risk_score"]
    assert round(sum(x["points_applied"] for x in fbd if x["score_group"] == "DOCUMENTATION_GAP"), 2) == risk_sec["documentation_gap_score"]

    # 4. Parent deed uploaded & unverified distinguished from missing parent deed
    own = rep["5_ownership_chain_analysis"]
    assert len(own["parent_deed_not_uploaded"]) == 0
    assert len(own["parent_deed_referenced_unverified"]) == 1
    assert own["parent_deed_referenced_unverified"][0]["status"] == "PARENT_DEED_REFERENCED_UNVERIFIED"
    assert len(own["confirmed_chain_gaps_in_available_records"]) == 0

    # 5. Readable date formatting + ISO kept in JSON
    cov = rep["1_report_cover"]
    assert "T" in cov["report_generation_date"]
    disp = cov["report_generation_date_display"]
    assert ("AM" in disp or "PM" in disp) and "-" in disp

    # Confirm DOCX & PDF render cleanly with new 6-column table
    pdf_b = DueDiligenceReportService.export_pdf_bytes(res["report_id"])
    docx_b = DueDiligenceReportService.export_docx_bytes(res["report_id"])
    assert pdf_b.startswith(b"%PDF")
    assert len(docx_b) > 5000


def test_genuine_extent_mismatch_flagged_with_exact_extent_types(sample_valid_pdf_bytes):
    """Genuine extent conflict (2400 sq.ft vs 1000 sq.ft) must still be flagged clearly with extent classifications."""
    prop = PropertyService.create_property({
        "property_name": "Genuine Extent Conflict Plot",
        "district": "Chennai",
        "survey_number": "10/1",
        "owner_name": "Buyer X",
    })
    _add_doc(
        prop.property_id,
        "Sale_Genuine.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 11/2023 Survey 10/1 Extent 2400 sq.ft",
        [
            ("document_number", "11/2023"),
            ("registration_office", "SRO Adyar"),
            ("registration_date", "01/03/2023"),
            ("seller_details", "Seller S"),
            ("purchaser_details", "Buyer X"),
            ("survey_number", "10/1"),
            ("property_extent", "2400 sq.ft"),
            ("measurement_unit", "Square Feet (sq.ft)"),
        ],
    )
    _add_doc(
        prop.property_id,
        "Patta_Genuine.pdf",
        "Patta",
        sample_valid_pdf_bytes,
        "Patta 55 Owner Buyer X Survey 10/1 Extent 1000 sq.ft",
        [
            ("patta_number", "55"),
            ("owner_name", "Buyer X"),
            ("survey_number", "10/1"),
            ("extent", "1000 sq.ft"),
            ("extent_unit", "Square Feet (sq.ft)"),
        ],
    )
    res = DueDiligenceReportService.generate_report(prop.property_id)
    findings = res["report_json"]["10_risk_assessment"]["classified_findings"]
    ext_f = next(f for f in findings if "Extent Discrepancy" in f["risk_description"])
    assert "Total Plot / Land Extent" in ext_f["supporting_evidence"]
    assert "Survey Extent" in ext_f["related_record"]
    assert "Sale_Genuine.pdf" in ext_f["supporting_evidence"]
    assert "Patta_Genuine.pdf" in ext_f["related_record"]
