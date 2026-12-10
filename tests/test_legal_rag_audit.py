"""
Phase 7 Legal Source & RAG Accuracy Audit Test Suite.
Covers all 10 mandatory Section 6 audit scenarios:
1. Incorrect section citation prevention (single-section chunks, accurate Patta Sec 4/6/10/14)
2. Fake or placeholder URL rejection
3. Generic government URL without specific source identification
4. Wrong effective date detection/correction (Rule 55A = 2022-09-05, not 2022-08-16)
5. Later amendment applied to earlier transaction (2022-06-03 vs Rule 55A)
6. Inaccurate legal interpretation prevention (Rule 55A(i) struck down / OUTDATED)
7. Unsupported legal conclusion abstention
8. Missing source document (SOURCE_UNAVAILABLE)
9. Incorrect page number prevention (None for summaries, exact page for PDFs)
10. Verified source with mismatched extracted text
"""

import pytest
import pymupdf

from app.services.legal_rag import (
    INSUFFICIENT_EVIDENCE_MSG,
    LegalRAGService,
    is_date_applicable,
    verify_official_url,
)


def _pdf_bytes(pages):
    doc = pymupdf.open()
    for p in pages:
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((50, 72), p)
    b = doc.tobytes()
    doc.close()
    return b


# 1. Incorrect Section Citation Prevention
def test_audit_no_mixed_section_citations():
    """Verify Patta Pass Book Act & TPA chunks are split per section and cite Section 4/6/10/14 accurately."""
    sources = LegalRAGService.get_all_sources()
    patta_src = next(s for s in sources if s["act_name"] == "Tamil Nadu Patta Pass Book Act, 1983")
    chunks = LegalRAGService.get_source_chunks(patta_src["source_id"])
    sec_nums = {c["section_number"] for c in chunks}
    assert {"Section 3", "Section 4", "Section 6", "Section 10", "Section 14"}.issubset(sec_nums)
    # Section 4 must describe presumption of correctness, not Section 6
    sec4 = next(c for c in chunks if c["section_number"] == "Section 4")
    assert "Presumption of correctness" in sec4["extracted_text"]


# 2. Fake or Placeholder URL Rejection
@pytest.mark.parametrize("bad_url", [
    "https://placeholder.indiacode.nic.in/act/123",
    "https://example.com/fake-tn-gazette.pdf",
    "http://localhost:8000/dummy-act",
    "https://unofficial-law-notes.org/tpa-54",
])
def test_audit_fake_or_placeholder_url_rejected(bad_url):
    assert verify_official_url(bad_url) == "UNOFFICIAL_REJECTED"


def test_audit_verify_source_rejects_placeholder_url():
    res = LegalRAGService.ingest_legal_document(
        filename="Placeholder_Test.txt",
        file_bytes=b"Section 1 - Test provision.",
        title="Placeholder Test",
        act_name="Placeholder Act",
        source_url="https://example.com/placeholder",
    )
    assert res["verification_status"] == "UNOFFICIAL_REJECTED"
    with pytest.raises(ValueError):
        LegalRAGService.verify_source(res["source_id"], official_url="https://example.com/placeholder")


# 3. Generic Government URL Without Source Identification
@pytest.mark.parametrize("generic_url", [
    "https://www.tn.gov.in",
    "https://www.tn.gov.in/",
    "https://eservices.tn.gov.in",
    "https://www.tnreginet.gov.in/portal/",
])
def test_audit_generic_government_url_not_verified_official(generic_url):
    status = verify_official_url(generic_url)
    assert status == "NEEDS_REVIEW"
    assert status != "VERIFIED_OFFICIAL"


def test_audit_generic_url_sources_marked_unverified_in_registry():
    sources = LegalRAGService.get_all_sources()
    tncdbr = next(s for s in sources if "Combined Development" in s["act_name"])
    assert tncdbr["verification_status"] == "UNVERIFIED"


# 4. Wrong Effective Date (Rule 55A = 2022-09-05, not 2022-08-16)
def test_audit_rule_55a_effective_date_corrected():
    sources = LegalRAGService.get_all_sources()
    tn_reg = next(s for s in sources if s["act_name"] == "Tamil Nadu Registration Rules")
    ams = LegalRAGService.get_source_amendments(tn_reg["source_id"])
    rule55a_am = next(a for a in ams if "55A" in a["amendment_reference"])
    assert rule55a_am["commencement_date"] == "2022-09-05"
    assert rule55a_am["commencement_date"] != "2022-08-16"


# 5. Later Amendment Applied to Earlier Transaction (2022-06-03 vs Rule 55A)
def test_audit_later_amendment_not_applied_to_2022_06_03():
    """Sale Deed executed 2022-06-03 must NOT have Rule 55A (2022-09-05) applied to it."""
    assert is_date_applicable("2022-09-05", "2025-04-07", "2022-06-03") is False
    sources = LegalRAGService.get_all_sources()
    for act in ("Transfer of Property Act, 1882", "Registration Act, 1908"):
        src = next(s for s in sources if s["act_name"] == act)
        LegalRAGService.review_legal_source(
            source_id=src["source_id"],
            decision="APPROVE",
            reviewer_name="Audit Test Counsel",
            comments="Approved for historical applicability test.",
            checks={"url_verified": True, "text_matches_source": True, "sections_verified": True, "dates_verified": True},
        )
    res = LegalRAGService.ask_legal_question(
        question="What registration provisions apply to a sale deed executed on 2022-06-03?",
        jurisdiction="Central",
        transaction_date="2022-06-03",
    )
    for cit in res["citations"]:
        assert cit["in_force_on_transaction_date"] is True
        assert "2022-06-03" in cit["historical_applicability"]
        assert cit["section_or_rule"] != "Rule 55A"


# 6. Inaccurate Legal Interpretation Prevention (Rule 55A(i) Struck Down / OUTDATED)
def test_audit_struck_down_rule_55a_marked_outdated_and_excluded():
    sources = LegalRAGService.get_all_sources()
    tn_reg = next(s for s in sources if s["act_name"] == "Tamil Nadu Registration Rules")
    assert tn_reg["verification_status"] == "OUTDATED"
    # Excluded from operative hybrid retrieval
    hits = LegalRAGService.search_provisions("Rule 55A previous original title deed", top_k=5)
    assert not any(h.get("rule_number") == "Rule 55A" for h in hits)


# 7. Unsupported Legal Conclusion Abstention
def test_audit_unsupported_legal_conclusion_abstains():
    res = LegalRAGService.ask_legal_question(
        question="Can you certify ownership under Martian Space Mining Treaty 2099?"
    )
    assert res["response"].startswith(INSUFFICIENT_EVIDENCE_MSG)
    assert res["review_status"] == "INSUFFICIENT_EVIDENCE"
    assert res["citations"] == []


# 8. Missing Source Document (SOURCE_UNAVAILABLE)
def test_audit_missing_source_document_marked_unavailable():
    res = LegalRAGService.ingest_legal_document(
        filename="Missing_Source_Test.txt",
        file_bytes=b"Section 77 - UniqueMissingSourceToken999.",
        title="Unavailable Official Gazette",
        act_name="Unavailable Act",
        source_url="https://www.tn.gov.in/gazette/unavailable.pdf",
    )
    unavail = LegalRAGService.mark_source_unavailable(res["source_id"], "Official PDF returned HTTP 404")
    assert unavail["verification_status"] == "SOURCE_UNAVAILABLE"
    hits = LegalRAGService.search_provisions("UniqueMissingSourceToken999")
    assert len(hits) == 0


# 9. Incorrect Page Number Prevention
def test_audit_page_numbers_not_guessed_for_summaries_and_exact_for_pdfs():
    # Seeded summary has page_number=None -> 'N/A (Summary)'
    sources = LegalRAGService.get_all_sources()
    tpa = next(s for s in sources if s["act_name"] == "Transfer of Property Act, 1882")
    tpa_chunks = LegalRAGService.get_source_chunks(tpa["source_id"])
    assert all(c["page_number"] is None for c in tpa_chunks)

    # Ingested 2-page PDF preserves exact page numbers
    pdf_b = _pdf_bytes([
        "Section 10 - First Page Provision.",
        "Section 11 - Second Page Provision.",
    ])
    ing = LegalRAGService.ingest_legal_document(
        filename="Exact_Pages.pdf",
        file_bytes=pdf_b,
        title="Exact Pages Act",
        act_name="Exact Pages Act",
        source_url="https://www.indiacode.nic.in/handle/123456789/9999",
    )
    ing_chunks = LegalRAGService.get_source_chunks(ing["source_id"])
    assert any(c["section_number"] == "Section 10" and c["page_number"] == 1 for c in ing_chunks)
    assert any(c["section_number"] == "Section 11" and c["page_number"] == 2 for c in ing_chunks)


# 10. Verified Source With Mismatched Extracted Text
def test_audit_mismatched_text_prevents_verified_official():
    res = LegalRAGService.ingest_legal_document(
        filename="Mismatched_Text.txt",
        file_bytes=b"Section 54 - Altered text that does not match official Gazette.",
        title="Mismatched Text Act",
        act_name="Mismatched Text Act",
        source_url="https://www.indiacode.nic.in/handle/123456789/2338",
    )
    # Must NOT be VERIFIED_OFFICIAL when text_verified_against_official=False
    checked = LegalRAGService.verify_source(
        res["source_id"],
        official_url="https://www.indiacode.nic.in/handle/123456789/2338",
        text_verified_against_official=False,
    )
    assert checked["verification_status"] != "VERIFIED_OFFICIAL"

    # Flagging mismatched text marks it OUTDATED and removes from operative retrieval
    flagged = LegalRAGService.flag_source_outdated(res["source_id"], "Extracted text mismatched official PDF")
    assert flagged["verification_status"] == "OUTDATED"


# 11. Full Text of Section 6 & House-Site Scope (Section 2(4) & Section 23)
def test_audit_patta_section6_full_text_and_section23_house_site():
    sources = LegalRAGService.get_all_sources()
    patta_src = next(s for s in sources if s["act_name"] == "Tamil Nadu Patta Pass Book Act, 1983")
    assert "Act 4 of 1986" in patta_src["title"]
    chunks = LegalRAGService.get_source_chunks(patta_src["source_id"])
    sec_map = {c["section_number"]: c["extracted_text"] for c in chunks}

    assert "Section 2(4)" in sec_map
    assert "does not include house-site" in sec_map["Section 2(4)"]
    assert "Section 23" in sec_map
    assert "house site" in sec_map["Section 23"].lower()
    assert "Section 6" in sec_map
    assert "shall be prima facie evidence of the title of the person in whose name the patta pass book has been issued" in sec_map["Section 6"]


# 12. K. Gopi Supreme Court Citation & TN Act 1 of 2026 (Section 34-C) Record
def test_audit_k_gopi_citation_and_tn_act_1_2026_recorded():
    sources = LegalRAGService.get_all_sources()
    tn_reg = next(s for s in sources if s["act_name"] == "Tamil Nadu Registration Rules")
    ams = LegalRAGService.get_source_amendments(tn_reg["source_id"])
    descs = " ".join((a.get("affected_sections") or "") + " " + a["description"] for a in ams)
    assert "K. Gopi" in descs
    assert "2025 INSC 462" in descs
    assert "2025-04-07" in descs
    assert "Section 34-C" in descs
    assert "2026-06-23" in descs


# 13. Sale Deed 2022-06-03 Distinguishes Historical vs Current Law & House-Site Patta
def test_audit_2022_06_03_distinguishes_historical_vs_current_law(sample_valid_pdf_bytes):
    from app.database.connection import get_db_session
    from app.database.models import ExtractedPage, PropertyExtraction
    from app.services.document_service import DocumentService
    from app.services.property_service import PropertyService
    from app.services.ownership import OwnershipChainService

    prop = PropertyService.create_property({
        "property_name": "Plot 80 House Site Audit",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })
    ds = DocumentService()
    d1 = ds.upload_document(prop.property_id, "Sale_8408.pdf", sample_valid_pdf_bytes, "Sale Deed")
    d2 = ds.upload_document(prop.property_id, "Patta_4548.pdf", sample_valid_pdf_bytes, "Patta")

    with get_db_session() as session:
        p1 = ExtractedPage(document_id=d1.document_id, page_number=1, extracted_text="Sale Deed 8408/2022", detected_language="English", extraction_method="DIGITAL_PDF", confidence_score=99.0, extraction_status="SUCCESS")
        p2 = ExtractedPage(document_id=d2.document_id, page_number=1, extracted_text="Patta 4548", detected_language="English", extraction_method="DIGITAL_PDF", confidence_score=95.0, extraction_status="SUCCESS")
        session.add_all([p1, p2])
        session.flush()
        for k, v in [("document_number", "8408/2022"), ("registration_date", "03/06/2022"), ("seller_details", "M. Rajendran"), ("purchaser_details", "Vivek Bhaskar"), ("parent_document_reference", "6256/2021"), ("survey_number", "174/34")]:
            session.add(PropertyExtraction(property_id=prop.property_id, document_id=d1.document_id, page_id=p1.page_id, page_number=1, field_name=k, field_label=k, field_category="GENERAL", extracted_value=v, source_text=v, extraction_method="DETERMINISTIC_RULE", confidence_score=0.95, review_status="AI_EXTRACTED"))
        for k, v in [("patta_number", "4548"), ("owner_name", "J. Sampath"), ("survey_number", "174/34")]:
            session.add(PropertyExtraction(property_id=prop.property_id, document_id=d2.document_id, page_id=p2.page_id, page_number=1, field_name=k, field_label=k, field_category="GENERAL", extracted_value=v, source_text=v, extraction_method="DETERMINISTIC_RULE", confidence_score=0.95, review_status="AI_EXTRACTED"))
        session.commit()

    OwnershipChainService.run_analysis(prop.property_id)
    sources = LegalRAGService.get_all_sources()
    for act in ("Transfer of Property Act, 1882", "Tamil Nadu Patta Pass Book Act, 1983"):
        src = next(s for s in sources if s["act_name"] == act)
        LegalRAGService.review_legal_source(
            source_id=src["source_id"],
            decision="APPROVE",
            reviewer_name="Audit Test Counsel",
            comments="Approved for 2022-06-03 historical vs current law test.",
            checks={"url_verified": True, "text_matches_source": True, "sections_verified": True, "dates_verified": True},
        )
    res = LegalRAGService.ask_legal_question(
        question="Does Patta prove title for a house site and how does missing parent deed affect a 2022-06-03 Sale Deed?",
        property_id=prop.property_id,
    )
    joined_conn = " ".join(res["phase_connections"])
    assert "2022-06-03" in joined_conn
    assert "2025 INSC 462" in joined_conn
    assert "Section 23" in joined_conn
    assert "Section 6" in joined_conn
