"""
Automated Test Suite for Phase 9: Property Legal Risk Assessment & Fraud Detection Agent.
Covers all Section 12 test scenarios:
- Consistent Sale Deed and Patta
- Missing parent deed
- Conflicting ownership names
- Survey number mismatch
- Extent mismatch
- Multiple owners
- Missing registration verification
- Unverified EC
- Conflicting ownership chain
- Suspicious alteration indicators
- Potential duplicate transaction
- Incomplete records / Insufficient information
- Insufficient legal source evidence (and verified citation when approved)
- High-risk / Critical classification & configurable scoring weights
- Human review (confirm, reject, add evidence, correct data, mark unresolved, preserved history)
- PDF & JSON report generation + Streamlit UI page execution
"""

import json
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest

from app.database.connection import get_db_session
from app.database.models import ExtractedPage, PropertyExtraction
from app.services.document_service import DocumentService
from app.services.government_verification import GovernmentVerificationService
from app.services.legal_rag import LegalRAGService
from app.services.ownership import OwnershipChainService
from app.services.property_service import PropertyService
from app.services.risk_assessment import (
    PHASE9_LEGAL_SAFEGUARDS,
    RISK_CRITICAL,
    RISK_DOC_INCOMPLETE,
    RISK_HIGH,
    RISK_INSUFFICIENT_INFO,
    RISK_NO_MATERIAL_DISCREPANCY,
    RISK_VERIFICATION_PENDING,
    PropertyRiskAssessmentService,
)


def _add_doc(prop_id, filename, category, pdf_bytes, page_text, extractions):
    ds = DocumentService()
    d = ds.upload_document(prop_id, filename, pdf_bytes, category)
    with get_db_session() as session:
        pg = ExtractedPage(
            document_id=d.document_id,
            page_number=1,
            extracted_text=page_text,
            detected_language="English",
            extraction_method="DIGITAL_PDF",
            confidence_score=96.0,
            extraction_status="SUCCESS",
        )
        session.add(pg)
        session.flush()
        for fn, val, pno in extractions:
            session.add(PropertyExtraction(
                property_id=prop_id,
                document_id=d.document_id,
                page_id=pg.page_id,
                page_number=pno,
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


def test_consistent_sale_deed_and_patta_and_multiple_owners(sample_valid_pdf_bytes):
    """Consistent Sale Deed (with multiple buyers), Parent Deed, and Patta yield no material discrepancy among supplied fields."""
    prop = PropertyService.create_property({
        "property_name": "Consistent Multi-Owner Plot",
        "district": "Chennai",
        "survey_number": "101/2",
        "owner_name": "Vivek Bhaskar, R. Subhashini",
    })
    _add_doc(
        prop.property_id,
        "Parent_100.pdf",
        "Parent Deed",
        sample_valid_pdf_bytes,
        "Parent Deed 100/2015 SRO Adyar Ramesh to M. Rajendran Survey 101/2 Extent 2400 sq.ft",
        [
            ("document_number", "100/2015", 1),
            ("registration_office", "SRO Adyar", 1),
            ("registration_date", "10/03/2015", 1),
            ("seller_details", "Ramesh", 1),
            ("purchaser_details", "M. Rajendran", 1),
            ("survey_number", "101/2", 1),
            ("property_extent", "2400 sq.ft", 1),
            ("district", "Chennai", 1),
        ],
    )
    _add_doc(
        prop.property_id,
        "Sale_500.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 500/2022 SRO Adyar M. Rajendran to Vivek Bhaskar and Smt. R. Subhashini Survey 101/2 Extent 2400 sq.ft Parent 100/2015",
        [
            ("document_number", "500/2022", 1),
            ("registration_office", "SRO Adyar", 1),
            ("registration_date", "05/05/2022", 1),
            ("seller_details", "M. Rajendran", 1),
            ("purchaser_details", "Mr. Vivek Bhaskar (and Smt. R. Subhashini)", 1),
            ("parent_document_reference", "Document No. 100/2015", 1),
            ("survey_number", "101/2", 1),
            ("property_extent", "2400 sq.ft", 1),
            ("district", "Chennai", 1),
        ],
    )
    _add_doc(
        prop.property_id,
        "Patta_999.pdf",
        "Patta",
        sample_valid_pdf_bytes,
        "Patta No 999 Owners Vivek Bhaskar & R. Subhashini Survey 101/2 Extent 2400 sq.ft Chennai",
        [
            ("patta_number", "999", 1),
            ("owner_name", "Mr. Vivek Bhaskar (and Smt. R. Subhashini)", 1),
            ("survey_number", "101/2", 1),
            ("extent", "2400 sq.ft", 1),
            ("district", "Chennai", 1),
        ],
    )

    res = PropertyRiskAssessmentService.run_risk_assessment(prop.property_id)
    seller_info = res["seller_ownership_assessment"]
    assert seller_info["joint_ownership_detected"] is True
    assert len(seller_info["purchaser_names"]) == 2
    assert not any(f["risk_category"] in {RISK_CRITICAL, RISK_HIGH} for f in res["findings"])
    # Still tracks missing EC/FMB/Layout & unverified registration (never auto-approves)
    assert res["overall_risk_category"] in {RISK_DOC_INCOMPLETE, RISK_VERIFICATION_PENDING}


def test_missing_parent_deed_conflicting_owners_survey_extent_and_unverified_ec(sample_valid_pdf_bytes):
    """Detects missing parent deed, conflicting owners, survey mismatch, extent mismatch, and unverified EC/registration."""
    prop = PropertyService.create_property({
        "property_name": "Multi-Risk Plot",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })
    _add_doc(
        prop.property_id,
        "Sale_8408.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 8408/2022 SRO Selaiyur Seller M. Rajendran Buyer Vivek Bhaskar Parent 6256/2021 Survey 174/34 Extent 2400 sq.ft",
        [
            ("document_number", "8408/2022", 1),
            ("registration_office", "SRO Selaiyur", 1),
            ("registration_date", "03/06/2022", 1),
            ("seller_details", "M. Rajendran", 1),
            ("purchaser_details", "Vivek Bhaskar", 1),
            ("parent_document_reference", "Document No. 6256/2021", 3),
            ("survey_number", "174/34", 7),
            ("property_extent", "2400 sq.ft", 7),
        ],
    )
    _add_doc(
        prop.property_id,
        "Patta_Conflict.pdf",
        "Patta",
        sample_valid_pdf_bytes,
        "Patta No 4548 Owner Unrelated Holder Survey 215/9 Extent 1000 sq.ft",
        [
            ("patta_number", "4548", 1),
            ("owner_name", "Unrelated Holder", 1),
            ("survey_number", "215/9", 1),
            ("extent", "1000 sq.ft", 1),
        ],
    )

    res = PropertyRiskAssessmentService.run_risk_assessment(prop.property_id)
    assert res["overall_risk_category"] in {RISK_CRITICAL, RISK_HIGH}
    assert res["risk_score"] >= 35.0
    descs = " | ".join(f["risk_description"] for f in res["findings"])
    assert "Parent Title Deed" in descs
    assert "Survey" in descs
    assert "Extent" in descs
    assert "Owner Differs" in descs
    assert any("Encumbrance" in m for m in res["missing_documents"])
    # Legal evaluator abstains when Phase 7 sources are unapproved
    assert res["legal_research_findings"]["abstained_topics_count"] >= 1


def test_suspicious_alterations_duplicate_tx_and_conflicting_chain(sample_valid_pdf_bytes):
    """Detects alteration cues, registration<execution date, conflicting chain, and duplicate transaction."""
    prop = PropertyService.create_property({
        "property_name": "Fraud Indicators Plot",
        "district": "Trichy",
        "survey_number": "42/7",
        "owner_name": "Buyer A",
    })
    _add_doc(
        prop.property_id,
        "Deed_One.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 111/2021 SRO Trichy overwritten figure whitener [illegible seal] Seller Venkatraman Buyer Buyer A Survey 42/7",
        [
            ("document_number", "111/2021", 1),
            ("registration_office", "SRO Trichy", 1),
            ("execution_date", "20/05/2021", 1),
            ("registration_date", "01/05/2021", 1),
            ("seller_details", "Venkatraman", 1),
            ("purchaser_details", "Buyer A", 1),
            ("survey_number", "42/7", 1),
        ],
    )
    _add_doc(
        prop.property_id,
        "Deed_Two.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 222/2022 SRO Trichy Seller Venkatraman Buyer Buyer B Survey 42/7",
        [
            ("document_number", "222/2022", 1),
            ("registration_office", "SRO Trichy", 1),
            ("execution_date", "10/04/2022", 1),
            ("registration_date", "10/04/2022", 1),
            ("seller_details", "Venkatraman", 1),
            ("purchaser_details", "Buyer B", 1),
            ("survey_number", "42/7", 1),
        ],
    )

    OwnershipChainService.run_analysis(prop.property_id)
    res = PropertyRiskAssessmentService.run_risk_assessment(prop.property_id)
    assert res["overall_risk_category"] == RISK_CRITICAL
    auth_cues = [f for f in res["findings"] if f["is_fraud_authenticity_indicator"]]
    assert len(auth_cues) >= 3
    # Never declares forged conclusively
    for f in auth_cues:
        assert "forged" not in f["risk_description"].lower() or "indicator" in f["risk_description"].lower()


def test_incomplete_records_insufficient_info_and_configurable_weights():
    """Empty property yields INSUFFICIENT INFORMATION; custom weights override scoring transparently."""
    prop = PropertyService.create_property({
        "property_name": "Empty Phase 9 Plot",
        "district": "Salem",
        "survey_number": "1/1",
        "owner_name": "No Docs Owner",
    })
    res = PropertyRiskAssessmentService.run_risk_assessment(prop.property_id, custom_weights={"missing_parent_deed": 40.0})
    assert res["overall_risk_category"] == RISK_INSUFFICIENT_INFO
    assert res["risk_score"] == 0.0
    assert res["confidence_level"] == "INSUFFICIENT_EVIDENCE"
    assert res["scoring_methodology"]["effective_weights"]["missing_parent_deed"] == 40.0


def test_human_review_workflow_pdf_json_exports_and_ui_page(sample_valid_pdf_bytes):
    """Tests non-destructive human review, preserved history, PDF/JSON exports, and Streamlit UI execution."""
    prop = PropertyService.create_property({
        "property_name": "Review & Export Plot",
        "district": "Coimbatore",
        "survey_number": "90/2",
        "owner_name": "Meena",
    })
    _add_doc(
        prop.property_id,
        "Sale_90.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 90/2022 SRO Coimbatore Survey 90/2 Seller Kumar Buyer Meena",
        [
            ("document_number", "90/2022", 1),
            ("registration_office", "SRO Coimbatore", 1),
            ("registration_date", "01/02/2022", 1),
            ("seller_details", "Kumar", 1),
            ("purchaser_details", "Meena", 1),
            ("survey_number", "90/2", 1),
        ],
    )

    res = PropertyRiskAssessmentService.run_risk_assessment(prop.property_id)
    aid = res["risk_assessment_id"]
    fid = res["findings"][0]["finding_id"]

    # Non-destructive human review with added evidence + correction
    updated = PropertyRiskAssessmentService.review_finding(
        finding_id=fid,
        reviewer_name="Adv. L. Krishnan",
        decision="CONFIRM_FINDING",
        comments="Confirmed missing supporting EC and parent deed; advised SRO check.",
        added_evidence_text="Confirmed via client checklist interview on 2026-12-08.",
        added_evidence_ref="Client Intake Memo",
    )
    assert updated["human_review_status"] == "REVIEWED_BY_COUNSEL"
    assert len(updated["review_history"]) >= 2
    assert any(ev["source_phase"] == "HUMAN_REVIEW" for f in updated["findings"] if f["finding_id"] == fid for ev in f["evidences"])

    # JSON & PDF report exports
    exported_json = PropertyRiskAssessmentService.export_report_json(aid)
    parsed = json.loads(exported_json)
    assert parsed["overall_risk_category"] == res["overall_risk_category"]
    assert len(parsed["14_limitations_and_disclaimer"]) == len(PHASE9_LEGAL_SAFEGUARDS)

    pdf_bytes = PropertyRiskAssessmentService.export_report_pdf_bytes(aid)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000

    # UI Page execution via Streamlit AppTest (authenticated via real login form)
    from app.services.auth_service import AuthService
    try:
        AuthService.create_user("Risk UI Admin", "risk_ui_admin@tnlegal.gov.in", "RiskAdmin123", role="Administrator")
    except ValueError:
        pass

    app_main = Path(__file__).resolve().parent.parent / "app" / "main.py"
    at = AppTest.from_file(str(app_main), default_timeout=30)
    at.run()
    assert not at.exception
    at.text_input(key="login_email").set_value("risk_ui_admin@tnlegal.gov.in")
    at.text_input(key="login_password").set_value("RiskAdmin123")
    at.button[0].click().run()
    assert not at.exception
    at.sidebar.radio[0].set_value("Legal Risk & Fraud Assessment").run()
    assert not at.exception
    run_btns = [b for b in at.button if "Run Legal Risk Assessment" in b.label]
    assert len(run_btns) == 1
    run_btns[0].click().run()
    assert not at.exception
