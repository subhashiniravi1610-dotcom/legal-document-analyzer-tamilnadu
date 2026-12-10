"""
Automated Test Suite for Phase 6: Ownership Chain Analysis Engine.
Uses actual LangGraph OwnershipChainAgent execution and SQLite persistence.

Covers all Section 12 test datasets:
1. Continuous sale transactions & parent deed linking
2. Missing parent deeds
3. Gift transactions
4. Settlement transactions
5. Partition transactions
6. Joint ownership (without assuming equal shares)
7. Multiple property schedules & multiple survey numbers
8. Name spelling variations (without auto-merging identities)
9. Conflicting transaction dates & overlapping transactions
10. Unconnected / undated documents & insufficient supporting evidence
11. Non-transfer safeguards (Patta, EC, Mortgage, PoA, Will, Death/Legal Heir)
12. Graph construction, evidence traceability, human review, and exports
"""

import io
import json
import openpyxl
import pytest

from app.database.connection import get_db_session
from app.database.models import (
    ExtractedPage,
    OwnershipAnalysis,
    OwnershipEvent,
    OwnershipRelationship,
    Property,
    PropertyExtraction,
)
from app.services.document_service import DocumentService
from app.services.property_service import PropertyService
from app.services.ownership import (
    LEGAL_SAFEGUARDS,
    OwnershipChainAgent,
    OwnershipChainService,
    OwnershipGraphBuilder,
)


def _seed_doc_with_extractions(
    prop_id: int,
    filename: str,
    category: str,
    pdf_bytes: bytes,
    fields: dict,
    raw_text: str = "",
):
    """Helper to upload a document and seed Phase 4 PropertyExtraction + ExtractedPage rows."""
    ds = DocumentService()
    doc = ds.upload_document(
        property_id=prop_id,
        original_filename=filename,
        file_bytes=pdf_bytes,
        document_category=category,
    )
    with get_db_session() as session:
        pg = ExtractedPage(
            document_id=doc.document_id,
            page_number=1,
            extracted_text=raw_text or f"Sample text for {filename}",
            detected_language="English",
            extraction_method="DIGITAL_PDF",
            confidence_score=98.0,
            extraction_status="SUCCESS",
        )
        session.add(pg)
        session.flush()

        for fname, fval in fields.items():
            session.add(PropertyExtraction(
                property_id=prop_id,
                document_id=doc.document_id,
                page_id=pg.page_id,
                page_number=1,
                field_name=fname,
                field_label=fname.replace("_", " ").title(),
                field_category="GENERAL",
                extracted_value=str(fval),
                source_text=f"Source snippet for {fname}: {fval}",
                extraction_method="DETERMINISTIC_RULE",
                confidence_score=0.95,
                review_status="AI_EXTRACTED",
            ))
        session.commit()
    return doc


# =============================================================================
# 1. Continuous Sale Transactions & Parent Deed Linking
# =============================================================================
def test_continuous_sale_transactions(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Continuous Chain Plot",
        "district": "Chengalpattu",
        "taluk": "Tambaram",
        "village": "Rajakilpakkam",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })

    _seed_doc_with_extractions(
        prop.property_id,
        "Parent_Deed_6256_2021.pdf",
        "Parent Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "6256/2021",
            "registration_year": "2021",
            "registration_date": "30/04/2021",
            "seller_details": "S. Karthick",
            "purchaser_details": "M. Rajendran",
            "survey_number": "174/34",
            "property_extent": "2400 sq.ft",
        },
    )
    _seed_doc_with_extractions(
        prop.property_id,
        "Sale_Deed_8408_2022.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "8408/2022",
            "registration_year": "2022",
            "registration_date": "03/06/2022",
            "seller_details": "M. Rajendran",
            "purchaser_details": "Vivek Bhaskar",
            "parent_document_reference": "Document No. 6256/2021",
            "survey_number": "174/34",
            "property_extent": "2400 sq.ft",
        },
    )

    res = OwnershipChainService.run_analysis(prop.property_id)
    assert res["analysis_status"] == "COMPLETED"
    assert len(res["events"]) == 2
    assert res["events"][0]["registration_number"] == "6256/2021"
    assert res["events"][1]["registration_number"] == "8408/2022"
    assert len(res["parent_links"]) == 1
    assert res["parent_links"][0]["parent_reg_no"] == "6256/2021"
    assert len(res["missing_links"]) == 0
    assert any(l["step"] == "6. finalize_analysis" for l in res["tool_execution_log"])


# =============================================================================
# 2. Missing Parent Deed Detection
# =============================================================================
def test_missing_parent_deed(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Missing Parent Plot",
        "district": "Chennai",
        "survey_number": "101/1",
        "owner_name": "A. Kumar",
    })
    _seed_doc_with_extractions(
        prop.property_id,
        "Sale_Deed_Only.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "9001/2023",
            "registration_date": "15/08/2023",
            "seller_details": "R. Bala",
            "purchaser_details": "A. Kumar",
            "parent_document_reference": "Doc No. 1111/2015",
            "survey_number": "101/1",
        },
    )

    res = OwnershipChainService.run_analysis(prop.property_id)
    assert res["analysis_status"] == "COMPLETED_WITH_GAPS"
    assert any(ml["issue_type"] == "MISSING_PARENT_DOCUMENT" and ml["referenced_doc_number"] == "1111/2015" for ml in res["missing_links"])
    assert res["graph_data"]["stats"]["missing_parent_nodes"] == 1


# =============================================================================
# 3, 4, 5. Gift, Settlement, and Partition Transactions
# =============================================================================
def test_gift_settlement_partition_transactions(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Family Conveyance Land",
        "district": "Madurai",
        "survey_number": "55/2",
        "owner_name": "Lakshmi Narayanan",
    })
    _seed_doc_with_extractions(
        prop.property_id,
        "Partition_Deed_1998.pdf",
        "Partition Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "120/1998",
            "registration_date": "10/02/1998",
            "survey_number": "55/2",
        },
        raw_text="PARTIES: Ramaiah, Subramanian, Meenakshi\n",
    )
    _seed_doc_with_extractions(
        prop.property_id,
        "Settlement_Deed_2010.pdf",
        "Settlement Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "450/2010",
            "registration_date": "12/05/2010",
            "survey_number": "55/2",
        },
        raw_text="SETTLOR: Subramanian\nSETTLEE: Arunachalam\n",
    )
    _seed_doc_with_extractions(
        prop.property_id,
        "Gift_Deed_2020.pdf",
        "Gift Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "880/2020",
            "registration_date": "20/11/2020",
            "survey_number": "55/2",
        },
        raw_text="DONOR: Arunachalam\nDONEE: Lakshmi Narayanan\n",
    )

    res = OwnershipChainService.run_analysis(prop.property_id)
    types = [e["transaction_type"] for e in res["events"]]
    assert types == ["PARTITION_DEED", "SETTLEMENT_DEED", "GIFT_DEED"]
    assert all(e["is_ownership_transfer"] for e in res["events"])
    rel_types = {r["relationship_type"] for r in res["relationships"]}
    assert "SETTLOR" in rel_types
    assert "DONEE" in rel_types


# =============================================================================
# 6. Joint Ownership (Never Assume Equal Shares)
# =============================================================================
def test_joint_ownership_no_equal_share_assumption(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Joint Ownership Flat",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })
    _seed_doc_with_extractions(
        prop.property_id,
        "Joint_Sale.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "8408/2022",
            "registration_date": "03/06/2022",
            "seller_details": "Mr. M. Rajendran",
            "purchaser_details": "Mr. Vivek Bhaskar (and Smt. R. Subhashini)",
            "survey_number": "174/34",
        },
    )

    res = OwnershipChainService.run_analysis(prop.property_id)
    purchaser_rels = [r for r in res["relationships"] if r["relationship_type"] == "PURCHASER"]
    assert len(purchaser_rels) == 2
    assert all("Do not assume equal shares" in (r["share_details"] or "") for r in purchaser_rels)


# =============================================================================
# 7. Multiple Survey Numbers & Identifier Mismatch
# =============================================================================
def test_multiple_survey_numbers_and_mismatch(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Multi Survey Parcel",
        "district": "Coimbatore",
        "survey_number": "200/1",
        "owner_name": "K. Velu",
    })
    _seed_doc_with_extractions(
        prop.property_id,
        "Deed_Wrong_Survey.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "500/2021",
            "registration_date": "01/01/2021",
            "seller_details": "S. Mani",
            "purchaser_details": "K. Velu",
            "survey_number": "999/8",
        },
    )

    res = OwnershipChainService.run_analysis(prop.property_id)
    assert any(c["issue_type"] == "INCONSISTENT_SURVEY_NUMBER" for c in res["conflicts"])


# =============================================================================
# 8. Name Spelling Variations (Never Auto-Merge)
# =============================================================================
def test_name_spelling_variation_not_auto_merged(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Transliteration Test Plot",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "M. Rajendran",
    })
    _seed_doc_with_extractions(
        prop.property_id,
        "Deed_1_Karthick.pdf",
        "Parent Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "100/2018",
            "registration_date": "01/05/2018",
            "seller_details": "J. Sampath",
            "purchaser_details": "S. Karthick",
            "survey_number": "174/34",
        },
    )
    _seed_doc_with_extractions(
        prop.property_id,
        "Deed_2_Karthik.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "200/2021",
            "registration_date": "01/05/2021",
            "seller_details": "S. Karthik",
            "purchaser_details": "M. Rajendran",
            "parent_document_reference": "100/2018",
            "survey_number": "174/34",
        },
    )

    res = OwnershipChainService.run_analysis(prop.property_id)
    assert any(c["issue_type"] == "NAME_VARIATION_REVIEW_REQUIRED" for c in res["conflicts"])
    # Verify identities were NOT auto-merged in graph
    person_labels = [n["label"] for n in res["graph_data"]["nodes"] if n["node_type"] == "PERSON"]
    assert "S. Karthick" in person_labels
    assert "S. Karthik" in person_labels


# =============================================================================
# 9. Conflicting Transaction Dates & Overlapping Transactions
# =============================================================================
def test_conflicting_dates_and_overlapping_transfers(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Conflict Test Plot",
        "district": "Salem",
        "survey_number": "88/4",
        "owner_name": "R. Devi",
    })
    _seed_doc_with_extractions(
        prop.property_id,
        "Parent_2022.pdf",
        "Parent Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "300/2022",
            "registration_date": "10/10/2022",
            "seller_details": "A. Rajan",
            "purchaser_details": "B. Sundar",
            "survey_number": "88/4",
        },
    )
    _seed_doc_with_extractions(
        prop.property_id,
        "Child_Earlier_2020.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "150/2020",
            "execution_date": "15/06/2020",
            "registration_date": "01/06/2020",  # Registration before execution!
            "seller_details": "B. Sundar",
            "purchaser_details": "R. Devi",
            "parent_document_reference": "300/2022",  # Child earlier than parent!
            "survey_number": "88/4",
        },
    )
    _seed_doc_with_extractions(
        prop.property_id,
        "Duplicate_Sale_2023.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "400/2023",
            "registration_date": "05/05/2023",
            "seller_details": "B. Sundar",  # Overlapping transferor!
            "purchaser_details": "C. Mohan",
            "survey_number": "88/4",
        },
    )

    res = OwnershipChainService.run_analysis(prop.property_id)
    issue_types = {c["issue_type"] for c in res["conflicts"]}
    assert "REGISTRATION_BEFORE_EXECUTION" in issue_types
    assert "CHRONOLOGY_DATE_CONFLICT" in issue_types
    assert "POTENTIAL_OVERLAPPING_TRANSACTION" in issue_types
    assert res["analysis_status"] == "NEEDS_HUMAN_REVIEW"


# =============================================================================
# 10 & 11. Unconnected Docs & Non-Transfer Safeguards (Patta, EC, Will, Mortgage, PoA)
# =============================================================================
def test_unconnected_docs_and_non_transfer_safeguards(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Supporting Docs Plot",
        "district": "Trichy",
        "survey_number": "12/3",
        "owner_name": "K. Mani",
    })
    _seed_doc_with_extractions(prop.property_id, "Patta_123.pdf", "Patta", sample_valid_pdf_bytes, {"patta_number": "123", "owner_name": "K. Mani", "survey_number": "12/3"})
    _seed_doc_with_extractions(prop.property_id, "EC_Report.pdf", "Encumbrance Certificate (EC)", sample_valid_pdf_bytes, {"survey_number": "12/3"})
    _seed_doc_with_extractions(prop.property_id, "Registered_Will.pdf", "Other Documents", sample_valid_pdf_bytes, {"survey_number": "12/3"}, raw_text="LAST WILL AND TESTAMENT\nTESTATOR: P. Mani\nBENEFICIARY: K. Mani\n")
    _seed_doc_with_extractions(prop.property_id, "Mortgage_Deed.pdf", "Mortgage Deed", sample_valid_pdf_bytes, {"document_number": "77/2021", "registration_date": "01/03/2021", "survey_number": "12/3"})
    _seed_doc_with_extractions(prop.property_id, "PoA_Doc.pdf", "Power of Attorney", sample_valid_pdf_bytes, {"document_number": "88/2021", "registration_date": "05/03/2021", "survey_number": "12/3"})

    res = OwnershipChainService.run_analysis(prop.property_id)
    assert all(not e["is_ownership_transfer"] for e in res["events"])
    assert any(c["issue_type"] == "UNCONNECTED_UNDATED_DOCUMENT" for c in res["conflicts"])
    assert len(res["legal_safeguards"]) == len(LEGAL_SAFEGUARDS)


# =============================================================================
# 12. Graph, Human Review, & Exports (JSON, Markdown, Excel)
# =============================================================================
def test_graph_human_review_and_exports(sample_valid_pdf_bytes):
    prop = PropertyService.create_property({
        "property_name": "Export & Review Plot",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })
    _seed_doc_with_extractions(
        prop.property_id,
        "Sale_Deed_Export.pdf",
        "Sale Deed",
        sample_valid_pdf_bytes,
        {
            "document_number": "8408/2022",
            "registration_date": "03/06/2022",
            "seller_details": "M. Rajendran",
            "purchaser_details": "Vivek Bhaskar",
            "survey_number": "174/34",
        },
    )

    res = OwnershipChainService.run_analysis(prop.property_id)
    ev_id = res["events"][0]["event_id"]

    # Plotly graph figure builds cleanly
    fig = OwnershipGraphBuilder.build_plotly_figure(res["graph_data"])
    assert len(fig.data) >= 2

    # Human review update
    updated_ev = OwnershipChainService.update_event_review(
        event_id=ev_id,
        transferor_details="M. Rajendran (Confirmed)",
        verification_status="VERIFIED_AGAINST_DOCUMENT",
        human_notes="Verified against certified copy.",
    )
    assert updated_ev["verification_status"] == "VERIFIED_AGAINST_DOCUMENT"
    assert updated_ev["transferor_details"] == "M. Rajendran (Confirmed)"

    # Original Property record remains untouched
    with get_db_session() as session:
        orig_prop = session.query(Property).filter_by(property_id=prop.property_id).first()
        assert orig_prop.owner_name == "Vivek Bhaskar"

    # Exports
    json_out = json.loads(OwnershipChainService.export_to_json(prop.property_id))
    assert json_out["property_id"] == prop.property_id
    assert "legal_safeguards" in json_out

    md_out = OwnershipChainService.export_to_markdown(prop.property_id)
    assert "LEGAL SAFEGUARD" in md_out
    assert "8408/2022" in md_out

    xlsx_bytes = OwnershipChainService.export_to_excel(prop.property_id)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert "Ownership Timeline" in wb.sheetnames
    assert "Gaps & Conflicts" in wb.sheetnames
    assert "Legal Safeguards" in wb.sheetnames
