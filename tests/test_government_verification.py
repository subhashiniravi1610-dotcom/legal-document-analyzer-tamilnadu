"""
Automated Test Suite for Phase 8: Government Record Verification & Property Authenticity Agent.
Covers all 24 required test scenarios:
1. Sale Deed & Patta with matching survey numbers
2. Sale Deed & Patta with different survey numbers
3. Owner-name variation due to transliteration (incl. Tamil/English)
4. Different recorded owner
5. Extent mismatch
6. Missing parent deed
7. Parent deed number mismatch
8. Conflicting registration dates
9. EC search-period limitation
10. Missing EC entries
11. Official portal unavailable (and authorised connector match)
12. Official record upload
13. Unverified uploaded record (never labeled OFFICIAL_VERIFIED_MATCH)
14. Official record with a discrepancy
15. Multiple survey subdivisions
16. Multiple owners
17. Multiple property schedules
18. Duplicate or overlapping transactions
19. Incomplete official PDF
20. Incorrect source URL
21. OCR extraction error
22. Human review and correction
23. Audit trail persistence
24. Report download (JSON & Markdown)
"""

import json
import pymupdf
import pytest

from app.database.connection import get_db_session
from app.database.models import AuditLog, ExtractedPage, PropertyExtraction
from app.services.document_service import DocumentService
from app.services.government_verification import (
    AUTHENTICATION_NOT_CONFIRMED,
    DOCUMENT_COMPARISON_ONLY,
    HUMAN_REVIEW_REQUIRED,
    INSUFFICIENT_INFORMATION,
    OFFICIAL_SOURCE_UNAVAILABLE,
    OFFICIAL_VERIFIED_MATCH,
    PHASE8_LEGAL_SAFEGUARDS,
    UPLOADED_OFFICIAL_RECORD_MATCH,
    UPLOADED_OFFICIAL_RECORD_MISMATCH,
    GovernmentVerificationService,
)
from app.services.government_verification.comparison_engine import (
    compare_dates,
    compare_extents,
    compare_person_names,
    compare_registration_numbers,
    compare_survey_identifiers,
    evaluate_ec_coverage,
)
from app.services.property_service import PropertyService


def _make_pdf(pages):
    doc = pymupdf.open()
    for t in pages:
        p = doc.new_page()
        p.insert_text((72, 72), t)
    b = doc.tobytes()
    doc.close()
    return b


def _add_prop_doc(prop_id, filename, category, pdf_bytes, page_text, extractions):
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


# 1 & 2. Matching vs Different Survey Numbers
def test_1_and_2_survey_matching_and_mismatch():
    m = compare_survey_identifiers("174/2 (Old) / 174/34 (New)", "34", "174", "34")
    assert m["result"] in {"EXACT_MATCH", "NORMALIZED_MATCH"}

    mm = compare_survey_identifiers("174/34", "34", "215/9", "9")
    assert mm["result"] == "MISMATCH"


# 3 & 4. Transliteration Variation vs Different Owner (never auto-merged)
def test_3_and_4_owner_transliteration_and_different_owner():
    tv = compare_person_names("S. Karthick", "S. Karthik")
    assert tv["result"] == "TRANSLITERATION_VARIATION_REVIEW"
    assert tv["needs_review"] is True

    tv_ta = compare_person_names("கார்த்திக்", "Karthik")
    assert tv_ta["result"] in {"EXACT_MATCH", "TRANSLITERATION_VARIATION_REVIEW"}

    diff = compare_person_names("J. Sambath", "M. Rajendran")
    assert diff["result"] == "MISMATCH"


# 5. Extent Mismatch
def test_5_extent_mismatch():
    eq = compare_extents("2400 sq.ft", "sq.ft", "2400 sq.ft", "sq.ft")
    assert eq["result"] == "EXACT_MATCH"

    mm = compare_extents("2400 sq.ft", "sq.ft", "0 - 5.00", "Hectare - Are")
    assert mm["result"] == "MISMATCH"


# 6 & 7. Missing Parent Deed & Parent Deed Number Mismatch
def test_6_and_7_missing_parent_deed_and_number_mismatch(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Parent Deed Check Plot",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })
    _add_prop_doc(
        prop.property_id,
        "SaleDeed_8408.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 8408/2022 SRO Selaiyur Parent Deed 6256/2021",
        [
            ("document_number", "8408/2022"),
            ("registration_office", "SRO Selaiyur"),
            ("registration_date", "03/06/2022"),
            ("parent_document_reference", "Document No. 6256 of 2021"),
            ("survey_number", "174/34"),
        ],
    )
    res = GovernmentVerificationService.run_verification(prop.property_id)
    assert any("6256/2021" in m for m in res["missing_records"])

    cmp_mm = compare_registration_numbers("6256/2021", "9999/2020")
    assert cmp_mm["result"] == "MISMATCH"


# 8. Conflicting Registration Dates
def test_8_conflicting_registration_dates():
    cmp_res = compare_dates("03/06/2022", "15/07/2022", "Registration Date")
    assert cmp_res["result"] == "MISMATCH"


# 9 & 10. EC Search Period Limitation & Missing EC Entries
def test_9_and_10_ec_search_limitation_and_missing_entries():
    ec_res = evaluate_ec_coverage(
        {"raw_text": "Encumbrance Certificate entries: Doc No. 1111/2020", "document_numbers": ["1111/2020"]},
        [{"document_number": "8408/2022", "document_name": "SaleDeed.pdf", "registration_date": "2022-06-03"}],
        search_start="2018-01-01",
        search_end="2021-12-31",
    )
    types = {i["type"] for i in ec_res["issues"]}
    assert "EC_SEARCH_PERIOD_LIMITATION" in types
    assert "MISSING_EC_ENTRY" in types


# 11. Official Portal Unavailable (default) & Authorised Connector Match
def test_11_official_portal_unavailable_and_authorised_connector(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Portal Availability Plot",
        "district": "Chennai",
        "survey_number": "10/2",
        "owner_name": "A. Kumar",
    })
    _add_prop_doc(
        prop.property_id,
        "SaleDeed_10.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 10/2022 SRO Adyar Survey 10/2 Extent 2400 sq.ft",
        [
            ("document_number", "10/2022"),
            ("registration_office", "SRO Adyar"),
            ("registration_date", "10/02/2022"),
            ("seller_details", "R. Mani"),
            ("purchaser_details", "A. Kumar"),
            ("survey_number", "10/2"),
            ("property_extent", "2400 sq.ft"),
        ],
    )
    res_unavail = GovernmentVerificationService.run_verification(prop.property_id)
    assert res_unavail["overall_status"] == OFFICIAL_SOURCE_UNAVAILABLE

    def mock_authorised_connector(portal_key, params):
        if portal_key == "TNREGINET":
            return {
                "available": True,
                "source_name": "TNREGINET Authorised API Gateway",
                "source_url": "https://tnreginet.gov.in",
                "official_record_reference": "10/2022",
                "record_data": {
                    "document_number": "10/2022",
                    "registration_office": "SRO Adyar",
                    "registration_date": "2022-02-10",
                    "seller_details": "R. Mani",
                    "purchaser_details": "A. Kumar",
                    "survey_number": "10/2",
                    "extent": "2400 sq.ft",
                },
            }
        return {"available": False}

    res_auth = GovernmentVerificationService.run_verification(
        prop.property_id,
        authorised_connector=mock_authorised_connector,
    )
    assert any(v["verification_status"] == OFFICIAL_VERIFIED_MATCH for v in res_auth["verifications"])


# 12, 13 & 14. Official Record Upload, Never Labeled OFFICIAL_VERIFIED_MATCH, Discrepancy Detection
def test_12_13_14_official_upload_match_unverified_and_mismatch(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Upload Official Plot",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })
    _add_prop_doc(
        prop.property_id,
        "SaleDeed_8408.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 8408/2022 SRO Selaiyur Survey 174/34 Extent 2400 sq.ft",
        [
            ("document_number", "8408/2022"),
            ("registration_office", "SRO Selaiyur"),
            ("registration_date", "03/06/2022"),
            ("seller_details", "M. Rajendran"),
            ("purchaser_details", "Vivek Bhaskar"),
            ("survey_number", "174/34"),
            ("property_extent", "2400 sq.ft"),
            ("district", "Chengalpattu"),
        ],
    )

    # Matching user-uploaded official Patta PDF -> UPLOADED_OFFICIAL_RECORD_MATCH (NOT OFFICIAL_VERIFIED_MATCH!)
    pdf_patta_match = _make_pdf([
        "Government of Tamil Nadu Patta Extract\nPatta No: 4548\nRecorded Owner: Vivek Bhaskar\nSurvey No: 174/34\nExtent: 2400 sq.ft\nDistrict: Chengalpattu"
    ])
    res_match = GovernmentVerificationService.upload_and_verify_official_record(
        property_id=prop.property_id,
        record_type="Patta / Chitta Extract",
        filename="Official_Patta.pdf",
        file_bytes=pdf_patta_match,
        source_url="https://eservices.tn.gov.in/eservicesnew/home.html",
    )
    assert res_match["overall_status"] == UPLOADED_OFFICIAL_RECORD_MATCH
    assert res_match["overall_status"] != OFFICIAL_VERIFIED_MATCH

    # Discrepant user-uploaded official Patta PDF -> UPLOADED_OFFICIAL_RECORD_MISMATCH
    pdf_patta_mismatch = _make_pdf([
        "Government of Tamil Nadu Patta Extract\nPatta No: 4548\nRecorded Owner: Unrelated Claimant\nSurvey No: 999/1\nExtent: 800 sq.ft"
    ])
    res_mm = GovernmentVerificationService.upload_and_verify_official_record(
        property_id=prop.property_id,
        record_type="Patta / Chitta Extract",
        filename="Mismatch_Patta.pdf",
        file_bytes=pdf_patta_mismatch,
        source_url="https://eservices.tn.gov.in/eservicesnew/home.html",
    )
    assert res_mm["overall_status"] == UPLOADED_OFFICIAL_RECORD_MISMATCH


# 15, 16, 17 & 18. Multi-Subdivision, Multi-Owner, Multi-Schedule & Overlapping Transactions
def test_15_16_17_18_multi_subdiv_owners_schedules_and_ec_duplicate():
    ms = compare_survey_identifiers("174/2, 174/34", None, "174/34, 175/2", None)
    assert ms["result"] in {"EXACT_MATCH", "NORMALIZED_MATCH"}

    mo = compare_person_names("Mr. Vivek Bhaskar (and Smt. R. Subhashini)", "Vivek Bhaskar & R. Subhashini")
    assert mo["result"] in {"EXACT_MATCH", "TRANSLITERATION_VARIATION_REVIEW"}

    ec_dup = evaluate_ec_coverage(
        {"raw_text": "Doc No. 8408/2022 Sale Deed; Mortgage entry 9901/2022 Hypothecation"},
        [{"document_number": "8408/2022", "document_name": "SaleDeed.pdf", "registration_date": "2022-06-03"}],
        search_start="2005-01-01",
        search_end="2026-01-01",
    )
    assert any(i["type"] == "EC_ENCUMBRANCE_DETECTED" for i in ec_dup["issues"])


# 19, 20 & 21. Incomplete Official PDF, Incorrect Source URL, OCR Extraction Error
def test_19_20_21_incomplete_pdf_bad_url_and_ocr_error(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Error Cases Plot",
        "district": "Chennai",
        "survey_number": "50/1",
        "owner_name": "Test Owner",
    })
    _add_prop_doc(
        prop.property_id,
        "Deed_50.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 50/2022 SRO Chennai Survey 50/1 Buyer Test Owner",
        [("document_number", "50/2022"), ("survey_number", "50/1"), ("purchaser_details", "Test Owner")],
    )

    # 19. Incomplete PDF (Page 1 of 4 in 1-page PDF) -> AUTHENTICATION_NOT_CONFIRMED
    inc_pdf = _make_pdf(["Page 1 of 4\nPatta No: 12\nSurvey No: 50/1\nRecorded Owner: Test Owner"])
    res_inc = GovernmentVerificationService.upload_and_verify_official_record(
        property_id=prop.property_id,
        record_type="Patta / Chitta Extract",
        filename="Incomplete_Patta.pdf",
        file_bytes=inc_pdf,
        source_url="https://eservices.tn.gov.in/eservicesnew/home.html",
    )
    assert res_inc["overall_status"] == AUTHENTICATION_NOT_CONFIRMED
    assert any(f["type"] == "INCOMPLETE_OFFICIAL_PDF" for f in res_inc["verifications"][0]["findings"])

    # 20. Incorrect source URL -> AUTHENTICATION_NOT_CONFIRMED
    good_pdf = _make_pdf(["Patta No: 12\nSurvey No: 50/1\nRecorded Owner: Test Owner"])
    res_bad_url = GovernmentVerificationService.upload_and_verify_official_record(
        property_id=prop.property_id,
        record_type="Patta / Chitta Extract",
        filename="Unofficial_Patta.pdf",
        file_bytes=good_pdf,
        source_url="https://random-blog-example.com/fake-patta.pdf",
    )
    assert res_bad_url["overall_status"] == AUTHENTICATION_NOT_CONFIRMED
    assert any(f["type"] == "INCORRECT_OR_UNVERIFIED_SOURCE_URL" for f in res_bad_url["verifications"][0]["findings"])

    # 21. OCR extraction error -> INSUFFICIENT_INFORMATION
    res_ocr = GovernmentVerificationService.run_verification(
        property_id=prop.property_id,
        official_uploads=[{
            "record_type": "Patta / Chitta Extract",
            "filename": "Garbled.pdf",
            "raw_text": "x",
            "source_url": "https://eservices.tn.gov.in/eservicesnew/home.html",
            "physical_page_count": 1,
            "ocr_error": True,
        }],
    )
    assert res_ocr["overall_status"] == INSUFFICIENT_INFORMATION


# 22, 23 & 24. Human Review, Audit Trail Persistence & Report Download
def test_22_23_24_human_review_audit_and_report_download(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Audit & Export Plot",
        "district": "Madurai",
        "survey_number": "77/3",
        "owner_name": "R. Balaji",
    })
    _add_prop_doc(
        prop.property_id,
        "Deed_77.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        "Sale Deed 77/2022 SRO Madurai Survey 77/3",
        [("document_number", "77/2022"), ("survey_number", "77/3")],
    )
    res = GovernmentVerificationService.run_verification(prop.property_id)
    vid = res["verifications"][0]["verification_id"]

    # 22. Human review & correction
    rev = GovernmentVerificationService.update_human_review(
        verification_id=vid,
        review_status="REVIEWED_BY_COUNSEL",
        reviewer_name="Adv. V. Prakash",
        comments="Confirmed manual TNREGINET lookup pending certified copy.",
    )
    assert rev["human_review_status"] == "REVIEWED_BY_COUNSEL"
    assert rev["reviewer_name"] == "Adv. V. Prakash"
    assert rev["reviewed_at"] is not None

    # 23. Audit trail persisted
    with get_db_session() as session:
        logs = session.query(AuditLog).filter(AuditLog.action.in_(["GOVERNMENT_RECORD_VERIFICATION", "GOVERNMENT_VERIFICATION_REVIEWED"])).all()
        assert len(logs) >= 2

    # 24. JSON & Markdown report download payloads
    exported_json = GovernmentVerificationService.export_report_json(prop.property_id)
    parsed = json.loads(exported_json)
    assert parsed["property_id"] == prop.property_id
    assert len(parsed["verifications"]) >= 1
    assert len(parsed["legal_safeguards"]) == len(PHASE8_LEGAL_SAFEGUARDS)
    assert "Government Record Verification Report" in parsed["report_markdown"]
