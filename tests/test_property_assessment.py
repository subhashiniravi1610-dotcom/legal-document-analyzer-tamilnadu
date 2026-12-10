"""
Automated Test Suite for Property Legal Validity & Document Authenticity Assessment Agent.
Covers all required scenarios:
- Existing Sale Deed & Patta pattern (missing parent deed + un-mutated Patta + unverified registration)
- Consistent documents
- Different owner names
- Missing parent deed
- Conflicting survey numbers
- Different property extents
- Missing registration details
- Suspicious document alterations
- Unverified registration & Official verification logging
- Potential duplicate sale or overlapping transaction
- Incomplete document pages
- Unable to assess (0 documents) & Legal Safeguards (no PASS/FAIL, no title certification, no forgery claim)
"""

import json
import pytest

from app.database.connection import get_db_session
from app.database.models import ExtractedPage, PropertyExtraction
from app.services.document_service import DocumentService
from app.services.ownership import OwnershipChainService
from app.services.property_service import PropertyService
from app.services.assessment import (
    ASSESSMENT_SAFEGUARDS,
    CATEGORY_DOCUMENTATION_INCOMPLETE,
    CATEGORY_DOCUMENTS_CONSISTENT,
    CATEGORY_OFFICIAL_VERIFICATION_PENDING,
    CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
    CATEGORY_POTENTIAL_LEGAL_RISK,
    CATEGORY_UNABLE_TO_ASSESS,
    PropertyAssessmentService,
)


def _add_doc_with_data(
    prop_id: int,
    filename: str,
    category: str,
    pdf_bytes: bytes,
    pages_text: list,
    extractions: list,
    page_confs: list = None,
):
    ds = DocumentService()
    doc = ds.upload_document(prop_id, filename, pdf_bytes, category)
    with get_db_session() as session:
        first_page_id = None
        for idx, txt in enumerate(pages_text, start=1):
            conf = page_confs[idx - 1] if page_confs and idx - 1 < len(page_confs) else 95.0
            pg = ExtractedPage(
                document_id=doc.document_id,
                page_number=idx,
                extracted_text=txt,
                detected_language="English",
                extraction_method="DIGITAL_PDF",
                confidence_score=conf,
                extraction_status="SUCCESS",
            )
            session.add(pg)
            session.flush()
            if idx == 1:
                first_page_id = pg.page_id

        for fname, val, pnum in extractions:
            session.add(PropertyExtraction(
                property_id=prop_id,
                document_id=doc.document_id,
                page_id=first_page_id,
                page_number=pnum,
                field_name=fname,
                field_label=fname,
                field_category="GENERAL",
                extracted_value=val,
                source_text=val,
                extraction_method="DETERMINISTIC_RULE",
                confidence_score=0.96,
                review_status="AI_EXTRACTED",
            ))
        session.commit()
    return doc


def test_real_sale_deed_and_patta_pattern(sample_valid_pdf_bytes):
    """Mirrors the existing uploaded Sale Deed (8408/2022) and Patta (4548) property."""
    prop = PropertyService.create_property({
        "property_name": "VGP Srinivasa Nagar Plot 80",
        "district": "Chengalpattu",
        "survey_number": "174",
        "subdivision_number": "34",
        "owner_name": "Vivek Bhaskar",
    })
    _add_doc_with_data(
        prop.property_id,
        "Sale Deed.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        ["Registered Sale Deed 8408/2022 SRO Selaiyur between M. Rajendran and Vivek Bhaskar Survey 174/34 Parent Deed 6256/2021."],
        [
            ("document_number", "8408/2022", 1),
            ("registration_year", "2022", 1),
            ("registration_office", "SRO Selaiyur", 1),
            ("execution_date", "03/06/2022", 2),
            ("registration_date", "03/06/2022", 15),
            ("seller_details", "Mr. M. Rajendran, Son of MR Muthiyan", 2),
            ("purchaser_details", "Mr. Vivek Bhaskar (and Smt. R. Subhashini)", 2),
            ("parent_document_reference", "Registered Deed of Sale dated 30.04.2021, Doc No. 6256/2021 SRO Selaiyur", 3),
            ("district", "Chengalpattu", 7),
            ("taluk", "Tambaram", 7),
            ("village", "Rajakilpakkam", 7),
            ("survey_number", "174/2 (Old) / 174/34 (New)", 7),
            ("subdivision_number", "34", 7),
            ("property_extent", "801 sq.ft UDS (out of 2400 sq.ft)", 7),
        ],
    )
    _add_doc_with_data(
        prop.property_id,
        "PATTA.pdf",
        "Patta",
        sample_valid_pdf_bytes,
        ["Patta No 4548 Survey 174/34 Owner J. Sambath Rajakilpakkam Village."],
        [
            ("patta_number", "4548", 1),
            ("owner_name", "J. Sambath", 1),
            ("district", "Chengalpattu", 1),
            ("taluk", "Tambaram", 1),
            ("village", "Rajakilpakkam", 1),
            ("survey_number", "174", 1),
            ("subdivision_number", "34", 1),
            ("extent", "0 - 2.00", 1),
            ("extent_unit", "Hectare - Are", 1),
        ],
    )
    OwnershipChainService.run_analysis(prop.property_id)
    res = PropertyAssessmentService.run_assessment(prop.property_id)

    assert CATEGORY_POTENTIAL_LEGAL_RISK in res["assessment_categories"]
    assert CATEGORY_DOCUMENTATION_INCOMPLETE in res["assessment_categories"]
    assert CATEGORY_OFFICIAL_VERIFICATION_PENDING in res["assessment_categories"]
    assert any("6256/2021" in m for m in res["missing_documents"])
    assert any("Revenue Record Owner Differs" in f["finding"] for f in res["findings"])
    # Never certify title or use PASS/FAIL
    assert res["primary_category"] not in {"PASS", "FAIL"}
    assert "CLEAR TITLE" not in res["report_markdown"].upper() or "NEVER CERTIFIES" in res["report_markdown"].upper()


def test_consistent_documents_complete_portfolio(sample_valid_pdf_bytes):
    """Consistent full portfolio with recorded official verification yields DOCUMENTS CONSISTENT."""
    prop = PropertyService.create_property({
        "property_name": "Consistent Plot Assessment",
        "district": "Chennai",
        "survey_number": "101/2",
        "owner_name": "Anand Kumar",
    })
    d_parent = _add_doc_with_data(
        prop.property_id,
        "Parent_Deed.pdf",
        "Parent Deed",
        sample_valid_pdf_bytes,
        ["Parent Sale Deed Doc No 100/2015 SRO Adyar sold by Ramesh to Sundar Survey 101/2 Extent 2400 sq.ft."],
        [
            ("document_number", "100/2015", 1),
            ("registration_year", "2015", 1),
            ("registration_office", "SRO Adyar", 1),
            ("execution_date", "10/03/2015", 1),
            ("registration_date", "10/03/2015", 1),
            ("seller_details", "Ramesh", 1),
            ("purchaser_details", "Sundar", 1),
            ("survey_number", "101/2", 1),
            ("property_extent", "2400 sq.ft", 1),
            ("district", "Chennai", 1),
        ],
    )
    d_sale = _add_doc_with_data(
        prop.property_id,
        "Sale_Deed.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        ["Sale Deed Doc No 500/2022 SRO Adyar sold by Sundar to Anand Kumar Survey 101/2 Extent 2400 sq.ft Parent 100/2015."],
        [
            ("document_number", "500/2022", 1),
            ("registration_year", "2022", 1),
            ("registration_office", "SRO Adyar", 1),
            ("execution_date", "05/05/2022", 1),
            ("registration_date", "05/05/2022", 1),
            ("seller_details", "Sundar", 1),
            ("purchaser_details", "Anand Kumar", 1),
            ("parent_document_reference", "Document No. 100/2015", 1),
            ("survey_number", "101/2", 1),
            ("property_extent", "2400 sq.ft", 1),
            ("district", "Chennai", 1),
        ],
    )
    d_patta = _add_doc_with_data(
        prop.property_id,
        "Patta.pdf",
        "Patta",
        sample_valid_pdf_bytes,
        ["Patta No 999 Survey 101/2 Owner Anand Kumar Extent 2400 sq.ft Chennai District."],
        [
            ("patta_number", "999", 1),
            ("owner_name", "Anand Kumar", 1),
            ("survey_number", "101/2", 1),
            ("extent", "2400 sq.ft", 1),
            ("district", "Chennai", 1),
        ],
    )
    d_ec = _add_doc_with_data(
        prop.property_id,
        "EC.pdf",
        "Encumbrance Certificate (EC)",
        sample_valid_pdf_bytes,
        ["Encumbrance Certificate Survey 101/2 entries 100/2015 and 500/2022 Chennai District."],
        [("survey_number", "101/2", 1), ("district", "Chennai", 1)],
    )
    d_fmb = _add_doc_with_data(
        prop.property_id,
        "FMB.pdf",
        "FMB Sketch",
        sample_valid_pdf_bytes,
        ["Field Measurement Book Sketch Survey 101/2 Chennai District extent 2400 sq.ft."],
        [("survey_number", "101/2", 1), ("district", "Chennai", 1)],
    )
    d_lay = _add_doc_with_data(
        prop.property_id,
        "Layout.pdf",
        "Layout Approval",
        sample_valid_pdf_bytes,
        ["CMDA Layout Approval Survey 101/2 Chennai District approved plot."],
        [("survey_number", "101/2", 1), ("district", "Chennai", 1)],
    )
    d_tax = _add_doc_with_data(
        prop.property_id,
        "PropertyTax.pdf",
        "Other Documents",
        sample_valid_pdf_bytes,
        ["Corporation Property Tax Receipt Owner Anand Kumar Survey 101/2 Chennai."],
        [("owner_name", "Anand Kumar", 1), ("survey_number", "101/2", 1), ("district", "Chennai", 1)],
    )

    for doc in (d_parent, d_sale, d_patta, d_ec, d_fmb, d_lay, d_tax):
        PropertyAssessmentService.record_official_verification(
            property_id=prop.property_id,
            document_id=doc.document_id,
            official_source_name="TNREGINET / Tamil Nilam",
            official_reference_number=f"REF-{doc.document_id}",
            verification_status="OFFICIAL_VERIFIED",
            verified_by="Adv. Priya R.",
            notes="Verified against certified government extract.",
        )

    res = PropertyAssessmentService.run_assessment(prop.property_id)
    assert res["primary_category"] == CATEGORY_DOCUMENTS_CONSISTENT
    assert res["assessment_categories"] == [CATEGORY_DOCUMENTS_CONSISTENT]
    assert res["missing_documents"] == []
    assert res["human_review_status"] == "AI_ASSESSMENT_PENDING_COUNSEL_REVIEW"


def test_different_owner_names_and_conflicting_survey_and_extent(sample_valid_pdf_bytes):
    """Detects mismatched owner names, conflicting survey numbers, and different extents."""
    prop = PropertyService.create_property({
        "property_name": "Conflict Test Plot",
        "district": "Coimbatore",
        "survey_number": "200/1",
        "owner_name": "Karthik",
    })
    _add_doc_with_data(
        prop.property_id,
        "SaleDeed_Conflict.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        ["Sale Deed Doc 77/2023 SRO Peelamedu Seller Mohan Buyer Karthik Survey 200/1 Extent 2400 sq.ft."],
        [
            ("document_number", "77/2023", 1),
            ("registration_year", "2023", 1),
            ("registration_office", "SRO Peelamedu", 1),
            ("execution_date", "01/02/2023", 1),
            ("registration_date", "01/02/2023", 1),
            ("seller_details", "Mohan", 1),
            ("purchaser_details", "Karthik", 1),
            ("survey_number", "200/1", 1),
            ("property_extent", "2400 sq.ft", 1),
        ],
    )
    _add_doc_with_data(
        prop.property_id,
        "Patta_Conflict.pdf",
        "Patta",
        sample_valid_pdf_bytes,
        ["Patta No 1234 Owner Completely Unrelated Person Survey 305/9 Extent 1200 sq.ft."],
        [
            ("patta_number", "1234", 1),
            ("owner_name", "Completely Unrelated Person", 1),
            ("survey_number", "305/9", 1),
            ("extent", "1200 sq.ft", 1),
        ],
    )
    res = PropertyAssessmentService.run_assessment(prop.property_id)
    assert CATEGORY_POTENTIAL_LEGAL_RISK in res["assessment_categories"]
    findings_titles = [f["finding"] for f in res["findings"]]
    assert any("Survey" in t for t in findings_titles)
    assert any("Extent Discrepancy" in t for t in findings_titles)
    assert any("Revenue Record Owner Differs" in t for t in findings_titles)


def test_missing_registration_details_and_incomplete_pages(sample_valid_pdf_bytes):
    """Detects missing registration particulars and Page X of N mismatch."""
    prop = PropertyService.create_property({
        "property_name": "Incomplete Reg & Pages Plot",
        "district": "Madurai",
        "survey_number": "88/4",
        "owner_name": "Buyer B",
    })
    _add_doc_with_data(
        prop.property_id,
        "Unregistered_Draft_Deed.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        ["Sale Deed Page 1 of 5 executed between A and B for Survey 88/4. Missing pages 2-5."],
        [
            ("seller_details", "Vendor A", 1),
            ("purchaser_details", "Buyer B", 1),
            ("survey_number", "88/4", 1),
        ],
    )
    res = PropertyAssessmentService.run_assessment(prop.property_id)
    assert CATEGORY_DOCUMENTATION_INCOMPLETE in res["assessment_categories"]
    titles = [f["finding"] for f in res["findings"]]
    assert any("Missing Registration Particulars" in t for t in titles)
    assert any("Incomplete Document Pages" in t for t in titles)


def test_suspicious_alterations_and_date_anomaly(sample_valid_pdf_bytes):
    """Flags overwritten text, missing seal cue, and registration_date < execution_date."""
    prop = PropertyService.create_property({
        "property_name": "Alteration Test Plot",
        "district": "Salem",
        "survey_number": "55/1",
        "owner_name": "Test Owner",
    })
    _add_doc_with_data(
        prop.property_id,
        "Altered_SaleDeed.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        [
            "Page 1 Sale Deed 444/2021 SRO Salem. Survey number overwritten without attestation and whitener used on extent.",
            "Page 3 Schedule of property [illegible seal] signed.",
        ],
        [
            ("document_number", "444/2021", 1),
            ("registration_year", "2021", 1),
            ("registration_office", "SRO Salem", 1),
            ("execution_date", "15/08/2021", 1),
            ("registration_date", "01/08/2021", 2),
            ("survey_number", "55/1", 2),
        ],
    )
    res = PropertyAssessmentService.run_assessment(prop.property_id)
    assert res["primary_category"] == CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN
    auth_findings = [f for f in res["findings"] if f["risk_category"] == CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN]
    assert len(auth_findings) >= 3
    # Never declare forged conclusively
    for f in auth_findings:
        assert "does NOT prove forgery" in f["reason_for_concern"] or "does not" in f["reason_for_concern"].lower() or "irregularity" in f["reason_for_concern"].lower()


def test_duplicate_sale_overlapping_transaction(sample_valid_pdf_bytes):
    """Detects overlapping sales by the same seller on the same survey number."""
    prop = PropertyService.create_property({
        "property_name": "Double Sale Test Plot",
        "district": "Trichy",
        "survey_number": "42/7",
        "owner_name": "Buyer One",
    })
    _add_doc_with_data(
        prop.property_id,
        "SaleDeed_Buyer1.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        ["Sale Deed 111/2021 SRO Trichy Seller Venkatraman sells Survey 42/7 to Buyer One."],
        [
            ("document_number", "111/2021", 1),
            ("registration_year", "2021", 1),
            ("registration_office", "SRO Trichy", 1),
            ("execution_date", "10/01/2021", 1),
            ("registration_date", "10/01/2021", 1),
            ("seller_details", "Venkatraman", 1),
            ("purchaser_details", "Buyer One", 1),
            ("survey_number", "42/7", 1),
        ],
    )
    _add_doc_with_data(
        prop.property_id,
        "SaleDeed_Buyer2.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        ["Sale Deed 222/2022 SRO Trichy Seller Venkatraman sells Survey 42/7 to Buyer Two."],
        [
            ("document_number", "222/2022", 1),
            ("registration_year", "2022", 1),
            ("registration_office", "SRO Trichy", 1),
            ("execution_date", "12/04/2022", 1),
            ("registration_date", "12/04/2022", 1),
            ("seller_details", "Venkatraman", 1),
            ("purchaser_details", "Buyer Two", 1),
            ("survey_number", "42/7", 1),
        ],
    )
    res = PropertyAssessmentService.run_assessment(prop.property_id)
    assert CATEGORY_POTENTIAL_LEGAL_RISK in res["assessment_categories"]
    assert any("Duplicate Sale / Overlapping Transfer" in f["finding"] for f in res["findings"])


def test_unable_to_assess_empty_property_and_human_review_persistence(sample_valid_pdf_bytes):
    """Property with 0 documents yields UNABLE TO ASSESS; report has 10 sections and human review persists."""
    prop = PropertyService.create_property({
        "property_name": "Empty Property",
        "district": "Erode",
        "survey_number": "10/1",
        "owner_name": "Empty Owner",
    })
    res = PropertyAssessmentService.run_assessment(prop.property_id)
    assert res["primary_category"] == CATEGORY_UNABLE_TO_ASSESS
    assert res["assessment_categories"] == [CATEGORY_UNABLE_TO_ASSESS]
    assert len(res["legal_safeguards"]) == len(ASSESSMENT_SAFEGUARDS)

    # Verify all 9 attributes present on findings
    for f in res["findings"]:
        for key in (
            "finding",
            "risk_category",
            "document_name",
            "page_number",
            "extracted_details",
            "conflicting_record",
            "verified_legal_provision",
            "reason_for_concern",
            "verification_required",
            "human_review_status",
        ):
            assert key in f

    # Verify 10 report sections present
    rep = res["report_json"]
    for i in range(1, 11):
        assert any(k.startswith(f"{i}_") for k in rep.keys())

    # Persist human counsel review
    reviewed = PropertyAssessmentService.update_human_review(
        assessment_id=res["assessment_id"],
        review_status="ADDITIONAL_DOCUMENTS_REQUESTED",
        reviewer_name="Adv. K. Natarajan",
        comments="Buyer requested to obtain Sale Deed, Parent Deed, EC, and Patta.",
    )
    assert reviewed["human_review_status"] == "ADDITIONAL_DOCUMENTS_REQUESTED"
    assert reviewed["reviewer_name"] == "Adv. K. Natarajan"
    assert reviewed["reviewed_at"] is not None
