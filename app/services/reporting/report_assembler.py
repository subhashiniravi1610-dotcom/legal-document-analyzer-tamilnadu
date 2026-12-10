"""
Phase 10 Due-Diligence Report Assembler.
Consolidates Phases 1-9 data (Properties, Documents, OCR, Extractions, Consistency,
Ownership Chain, Verified-Only Legal RAG, Government Verification, and Risk Assessment)
into the 13-section Final Property Due-Diligence Report.

Strictly preserves existing records, never invents missing facts, never silently
omits unavailable/failed modules, protects PII/secrets, and enforces legal disclaimers.
"""

import json
import re
import uuid
from typing import Any, Dict, List, Optional

from app.database.connection import get_db_session
from app.database.models import (
    Document,
    DocumentProcessing,
    ExtractedPage,
    GovernmentVerification,
    OwnershipAnalysis,
    OwnershipEvent,
    Property,
    PropertyExtraction,
    PropertyRiskAssessment,
    utc_now,
)
from app.services.legal_rag.vector_store import LegalVectorStore
from app.services.risk_assessment import (
    RISK_DOC_INCOMPLETE,
    RISK_INSUFFICIENT_INFO,
    RISK_LOW,
    RISK_NO_MATERIAL_DISCREPANCY,
    RISK_VERIFICATION_PENDING,
    PropertyRiskAssessmentService,
)
from app.config import sanitize_sensitive_text
from app.utils.helpers import format_readable_datetime, to_json_serializable


def _deep_sanitize(obj: Any) -> Any:
    obj = to_json_serializable(obj)
    if isinstance(obj, str):
        return sanitize_sensitive_text(obj)
    if isinstance(obj, list):
        return [_deep_sanitize(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _deep_sanitize(v) for k, v in obj.items()}
    return obj


MANDATORY_DISCLAIMER: List[str] = [
    "This is an AI-assisted preliminary due-diligence report and NOT a legal title certificate.",
    "It does not guarantee ownership, document authenticity, clear/marketable title, or freedom from encumbrances.",
    "AI findings, extracted values, and risk classifications require independent review by a qualified Tamil Nadu property lawyer and relevant authorities.",
    "Official verification status strictly reflects actual verification performed through authorised sources or uploaded extracts; no unverified portal check is claimed as verified.",
    "Personal identity numbers (e.g., Aadhaar/PAN) are masked and API credentials are excluded from this report.",
]


class DueDiligenceReportAssembler:
    """Assembles the 13-section consolidated due-diligence report from Phases 1-9."""

    @classmethod
    def inspect_module_completeness(
        cls,
        property_id: int,
        selected_document_ids: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """Inspect readiness/completeness across Phases 2-9 without silently omitting failures."""
        with get_db_session() as session:
            prop = session.query(Property).filter_by(property_id=property_id).first()
            if not prop:
                raise ValueError(f"Property #{property_id} not found.")

            all_docs = session.query(Document).filter_by(property_id=property_id).order_by(Document.document_id.asc()).all()
            sel_set = set(selected_document_ids) if selected_document_ids else None
            docs = [d for d in all_docs if not sel_set or d.document_id in sel_set]
            doc_ids = [d.document_id for d in docs]

            ocr_pages = session.query(ExtractedPage).filter(ExtractedPage.document_id.in_(doc_ids)).all() if doc_ids else []
            extractions = session.query(PropertyExtraction).filter(PropertyExtraction.document_id.in_(doc_ids)).all() if doc_ids else []
            oa = session.query(OwnershipAnalysis).filter_by(property_id=property_id).order_by(OwnershipAnalysis.analysis_id.desc()).first()
            gov_rows = session.query(GovernmentVerification).filter_by(property_id=property_id).all()
            ra = session.query(PropertyRiskAssessment).filter_by(property_id=property_id).order_by(PropertyRiskAssessment.risk_assessment_id.desc()).first()

        verified_laws = LegalVectorStore.hybrid_search("Section 54 Sale Registration Patta", top_k=2, include_unverified=False)

        modules = [
            {"module": "Phase 1-2: Documents & OCR", "status": "AVAILABLE" if ocr_pages else ("PARTIAL" if docs else "NOT_RUN"), "detail": f"{len(docs)} doc(s), {len(ocr_pages)} OCR page(s)"},
            {"module": "Phase 4: Structured Extraction", "status": "AVAILABLE" if extractions else "NOT_RUN", "detail": f"{len(extractions)} extracted field(s)"},
            {"module": "Phase 6: Ownership Chain Analysis", "status": oa.analysis_status if oa else "NOT_RUN", "detail": "Analysis persisted" if oa else "Not yet executed"},
            {"module": "Phase 7: Verified Legal RAG Sources", "status": "AVAILABLE" if verified_laws else "PENDING_VERIFICATION", "detail": f"{len(verified_laws)} VERIFIED_OFFICIAL match(es)" if verified_laws else "0 verified official legal sources approved"},
            {"module": "Phase 8: Government Record Verification", "status": "AVAILABLE" if gov_rows else "NOT_RUN", "detail": f"{len(gov_rows)} verification item(s)" if gov_rows else "Not yet executed"},
            {"module": "Phase 9: Legal Risk & Fraud Assessment", "status": "AVAILABLE" if ra else "NOT_RUN", "detail": ra.overall_risk_category if ra else "Not yet executed"},
        ]

        warnings: List[str] = []
        for m in modules:
            if m["status"] in {"NOT_RUN", "FAILED", "PARTIAL", "PENDING_VERIFICATION"}:
                warnings.append(f"{m['module']} is {m['status']} ({m['detail']}).")

        avail_score = sum(1.0 if m["status"] in {"AVAILABLE", "COMPLETED", "COMPLETED_WITH_GAPS"} else (0.5 if m["status"] in {"PARTIAL", "PENDING_VERIFICATION"} else 0.0) for m in modules)
        pct = round((avail_score / len(modules)) * 100.0, 1)

        return {
            "property_id": property_id,
            "completeness_percentage": pct,
            "modules": modules,
            "warnings": warnings,
        }

    @classmethod
    def assemble(
        cls,
        property_id: int,
        selected_document_ids: Optional[List[int]] = None,
        report_version: int = 1,
    ) -> Dict[str, Any]:
        """Assemble the 13-section Due-Diligence Report JSON from persisted & live Phase 1-9 modules."""
        comp = cls.inspect_module_completeness(property_id, selected_document_ids)
        now = utc_now()
        report_ref = f"TN-DDR-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

        with get_db_session() as session:
            prop = session.query(Property).filter_by(property_id=property_id).first()
            if not prop:
                raise ValueError(f"Property #{property_id} not found.")
            prop_dict = to_json_serializable(prop.to_dict())

            all_docs = session.query(Document).filter_by(property_id=property_id).order_by(Document.document_id.asc()).all()
            sel_set = set(selected_document_ids) if selected_document_ids else None
            docs = [d for d in all_docs if not sel_set or d.document_id in sel_set]
            doc_ids = [d.document_id for d in docs]

            doc_dicts = [to_json_serializable(d.to_dict()) for d in docs]
            pages_by_doc: Dict[int, List[Dict[str, Any]]] = {}
            exts_by_doc: Dict[int, List[Dict[str, Any]]] = {}
            proc_by_doc: Dict[int, Dict[str, Any]] = {}
            for d in docs:
                did = d.document_id
                pages_by_doc[did] = [p.to_dict() for p in session.query(ExtractedPage).filter_by(document_id=did).order_by(ExtractedPage.page_number.asc()).all()]
                exts_by_doc[did] = [e.to_dict() for e in session.query(PropertyExtraction).filter_by(document_id=did).all()]
                pr = session.query(DocumentProcessing).filter_by(document_id=did).order_by(DocumentProcessing.processing_id.desc()).first()
                proc_by_doc[did] = pr.to_dict() if pr else {}

            oa = session.query(OwnershipAnalysis).filter_by(property_id=property_id).order_by(OwnershipAnalysis.analysis_id.desc()).first()
            oa_dict = oa.to_dict() if oa else None
            events = [e.to_dict() for e in session.query(OwnershipEvent).filter_by(property_id=property_id).order_by(OwnershipEvent.transaction_date.asc(), OwnershipEvent.event_id.asc()).all()]

            gov_rows = [
                {**gv.to_dict(), "evidence_items": [ev.to_dict() for ev in gv.evidence_items]}
                for gv in session.query(GovernmentVerification).filter_by(property_id=property_id).order_by(GovernmentVerification.verification_id.desc()).all()
            ]

            ra_obj = session.query(PropertyRiskAssessment).filter_by(property_id=property_id).order_by(PropertyRiskAssessment.risk_assessment_id.desc()).first()
            ra_id = ra_obj.risk_assessment_id if ra_obj else None

        # Run fresh Phase 9 assessment so updated rules & latest documents are always reflected
        ra_data = PropertyRiskAssessmentService.run_risk_assessment(property_id)

        ra_rep = ra_data.get("report_json") or {}
        findings = ra_data.get("findings") or []
        missing_docs = ra_data.get("missing_documents") or []
        legal_eval = ra_data.get("legal_research_findings") or {}
        gov_summary = ra_data.get("gov_verification_summary") or {}
        seller_assess = ra_data.get("seller_ownership_assessment") or {}
        scoring_meth = ra_data.get("scoring_methodology") or {}

        # Enforce strict Section 10 rule: do NOT assign low-risk simply because no discrepancy was detected
        overall_risk = ra_data.get("overall_risk_category") or RISK_INSUFFICIENT_INFO
        if overall_risk == RISK_LOW and not findings:
            overall_risk = RISK_DOC_INCOMPLETE if missing_docs else RISK_VERIFICATION_PENDING

        assessment_status = "COMPLETED_WITH_WARNINGS" if (comp["warnings"] or missing_docs) else "COMPLETED_FOR_COUNSEL_REVIEW"

        # Section 3: Property Details + Field Provenance + Professional 6-Column Table
        all_exts = [e for lst in exts_by_doc.values() for e in lst]
        doc_name_by_id = {d["document_id"]: d["original_filename"] for d in doc_dicts}
        conf_by_doc_page = {
            (did, p["page_number"]): p.get("confidence_score")
            for did, pgs in pages_by_doc.items()
            for p in pgs
        }
        gov_status_by_doc = {
            g.get("document_id"): g.get("verification_status")
            for g in gov_rows
            if g.get("document_id") is not None
        }
        field_provenance = []
        field_best: Dict[str, Dict[str, Any]] = {}
        for e in all_exts:
            fn = e.get("field_name")
            if fn and fn not in field_best and e.get("extracted_value"):
                field_best[fn] = e
            did = e.get("document_id")
            pno = e.get("page_number") or 1
            ocr_c = conf_by_doc_page.get((did, pno))
            rev_st = e.get("review_status") or "AI_EXTRACTED"
            gov_st = gov_status_by_doc.get(did) or "OFFICIAL_VERIFICATION_PENDING"
            field_provenance.append({
                "field_name": fn,
                "field_label": e.get("field_label") or fn,
                "value": e.get("extracted_value") or "Not Extracted",
                "source_document": doc_name_by_id.get(did, f"Doc #{did}"),
                "page_number": pno,
                "ocr_confidence": f"{round(ocr_c, 1)}%" if ocr_c is not None else "N/A",
                "extraction_status": rev_st,
                "verification_status": f"{rev_st} | {gov_st}",
            })

        def fval(key: str, fallback: Any = None) -> Any:
            return (field_best.get(key) or {}).get("extracted_value") or fallback or "Not Extracted"

        def frow(label: str, key: str, fallback: Any = None) -> Dict[str, Any]:
            e = field_best.get(key)
            if e and e.get("extracted_value"):
                did = e.get("document_id")
                pno = e.get("page_number") or 1
                ocr_c = conf_by_doc_page.get((did, pno))
                rev_st = e.get("review_status") or "AI_EXTRACTED"
                gov_st = gov_status_by_doc.get(did) or "OFFICIAL_VERIFICATION_PENDING"
                return {
                    "Field Name": label,
                    "Extracted Value": e["extracted_value"],
                    "Source Document": doc_name_by_id.get(did, f"Doc #{did}"),
                    "Page Number": pno,
                    "OCR Confidence": f"{round(ocr_c, 1)}%" if ocr_c is not None else "N/A",
                    "Verification Status": f"{rev_st} | {gov_st}",
                }
            return {
                "Field Name": label,
                "Extracted Value": fallback or "Not Extracted",
                "Source Document": "Property Master Profile" if fallback else "N/A",
                "Page Number": "N/A",
                "OCR Confidence": "N/A",
                "Verification Status": "UNVERIFIED",
            }

        property_details_table = [
            frow("Property Reference ID", "property_reference", prop_dict.get("property_reference")),
            frow("Property Name", "property_name", prop_dict.get("property_name")),
            frow("Document Number", "document_number"),
            frow("Registration Office (SRO)", "registration_office"),
            frow("Registration Date", "registration_date"),
            frow("Patta Number", "patta_number", prop_dict.get("patta_number")),
            frow("Survey Number", "survey_number", prop_dict.get("survey_number")),
            frow("Subdivision Number", "subdivision_number", prop_dict.get("subdivision_number")),
            frow("Property Extent", "property_extent", fval("extent", prop_dict.get("extent"))),
            frow("Measurement Unit", "measurement_unit", fval("extent_unit", prop_dict.get("extent_unit"))),
            frow("Village", "village", prop_dict.get("village")),
            frow("Taluk", "taluk", prop_dict.get("taluk")),
            frow("District", "district", prop_dict.get("district")),
            frow("North Boundary", "north_boundary"),
            frow("South Boundary", "south_boundary"),
            frow("East Boundary", "east_boundary"),
            frow("West Boundary", "west_boundary"),
        ]

        section_3_property_details = {
            "property_identifiers": {
                "property_id": prop_dict.get("property_id"),
                "property_reference": prop_dict.get("property_reference"),
                "property_name": prop_dict.get("property_name"),
                "patta_number": fval("patta_number", prop_dict.get("patta_number")),
                "document_number": fval("document_number"),
            },
            "survey_subdivision_numbers": {
                "survey_number": fval("survey_number", prop_dict.get("survey_number")),
                "subdivision_number": fval("subdivision_number", prop_dict.get("subdivision_number")),
            },
            "extent_and_unit": {
                "extent": fval("property_extent", fval("extent", prop_dict.get("extent"))),
                "unit": fval("measurement_unit", fval("extent_unit", prop_dict.get("extent_unit"))),
            },
            "village_taluk_district": {
                "village": fval("village", prop_dict.get("village")),
                "taluk": fval("taluk", prop_dict.get("taluk")),
                "district": fval("district", prop_dict.get("district")),
            },
            "boundaries": {
                "north": fval("north_boundary"),
                "south": fval("south_boundary"),
                "east": fval("east_boundary"),
                "west": fval("west_boundary"),
            },
            "property_details_table": property_details_table,
            "field_provenance": field_provenance,
        }

        # Section 4: Document Inventory
        section_4_inventory = []
        for d in doc_dicts:
            did = d["document_id"]
            pgs = pages_by_doc.get(did, [])
            exts = exts_by_doc.get(did, [])
            ext_map = {e["field_name"]: e["extracted_value"] for e in exts if e.get("field_name") and e.get("extracted_value")}
            confs = [p["confidence_score"] for p in pgs if p.get("confidence_score") is not None]
            avg_conf = round(sum(confs) / len(confs), 2) if confs else None
            low_ocr_pgs = [p["page_number"] for p in pgs if p.get("confidence_score") is not None and p["confidence_score"] < 45.0]
            reviewed_cnt = sum(1 for e in exts if e.get("review_status") in {"MANUALLY_VERIFIED", "MANUALLY_CORRECTED"})
            section_4_inventory.append({
                "document_id": did,
                "document_name": d["original_filename"],
                "document_category": d["document_category"],
                "document_date": ext_map.get("registration_date") or ext_map.get("execution_date") or "Not Extracted",
                "registration_details": {
                    "document_number": ext_map.get("document_number") or "Not Extracted",
                    "registration_year": ext_map.get("registration_year") or "Not Extracted",
                    "registration_office": ext_map.get("registration_office") or "Not Extracted",
                },
                "pages_count": len(pgs),
                "ocr_status": (proc_by_doc.get(did) or {}).get("processing_status") or ("SUCCESS" if pgs else "NOT_RUN"),
                "ocr_confidence": avg_conf,
                "low_confidence_pages": low_ocr_pgs,
                "extraction_completeness": f"{len(exts)} field(s) extracted" if exts else "NOT_EXTRACTED",
                "human_review_status": f"{reviewed_cnt}/{len(exts)} fields verified" if exts else "PENDING_REVIEW",
            })

        # Section 5: Ownership Chain Analysis (explicit 3-way distinction)
        oa_missing = json.loads(oa_dict["missing_links"]) if oa_dict and oa_dict.get("missing_links") else []
        oa_conflicts = json.loads(oa_dict["conflicts"]) if oa_dict and oa_dict.get("conflicts") else []
        oa_findings_blob = json.loads(oa_dict["findings"]) if oa_dict and oa_dict.get("findings") else {}
        parent_links = oa_findings_blob.get("parent_links") or []

        parent_not_uploaded = [
            m for m in oa_missing
            if "PARENT" in (m.get("issue_type") or "").upper()
        ]
        parent_uploaded_unverified = [
            {
                "status": "PARENT_DEED_REFERENCED_UNVERIFIED",
                "parent_reg_no": pl.get("parent_reg_no"),
                "parent_document_name": pl.get("parent_document_name"),
                "child_document_name": pl.get("child_document_name"),
                "note": "Parent deed is uploaded and linked in chronology, but official SRO registration verification is pending.",
            }
            for pl in parent_links
            if gov_status_by_doc.get(pl.get("parent_document_id")) != "OFFICIAL_VERIFIED_MATCH"
        ]
        confirmed_chain_gaps = [
            m for m in oa_missing
            if "UNEXPLAINED" in (m.get("issue_type") or "").upper()
        ] + [
            c for c in oa_conflicts
            if (c.get("issue_type") or "").upper() in {"CHRONOLOGY_DATE_CONFLICT", "POTENTIAL_OVERLAPPING_TRANSACTION", "REGISTRATION_BEFORE_EXECUTION"}
        ]

        section_5_ownership = {
            "status": oa_dict["analysis_status"] if oa_dict else "NOT_RUN",
            "chronological_timeline": events,
            "parent_deed_not_uploaded": parent_not_uploaded,
            "parent_deed_referenced_unverified": parent_uploaded_unverified,
            "confirmed_chain_gaps_in_available_records": confirmed_chain_gaps,
            "missing_parent_documents": parent_not_uploaded or [m for m in missing_docs if "Parent" in m],
            "ownership_chain_gaps": oa_missing,
            "conflicting_ownership_information": oa_conflicts,
            "ownership_classification_notice": (
                "Unavailable/un-uploaded parent deeds are classified as documentation gaps requiring retrieval "
                "and are NOT automatically treated as confirmed ownership defects."
            ),
            "seller_support_summary": seller_assess.get("summary") or "See seller ownership analysis.",
        }

        # Section 6: Document Consistency Analysis
        consistency_findings = [
            f for f in findings
            if any(k in (f.get("risk_description") or "").lower() for k in ("owner", "survey", "extent", "boundary", "district", "taluk", "village", "date", "number", "variation"))
        ]
        section_6_consistency = {
            "consistency_checks": ra_rep.get("6_document_consistency_results") or [],
            "discrepancy_findings": consistency_findings,
        }

        # Section 7: Government Record Verification
        def _gov_bucket(keyword: str) -> Dict[str, Any]:
            matched = [g for g in gov_rows if keyword in (g.get("record_type") or "").lower()]
            if not matched:
                return {"status": "VERIFICATION_PENDING", "source": "None", "verification_date": None, "details": "No verification executed for this record type."}
            g = matched[0]
            return {
                "status": g.get("verification_status"),
                "method": g.get("verification_method"),
                "source": g.get("source_name"),
                "source_url": g.get("source_url"),
                "verification_date": g.get("verification_date"),
                "limitations": g.get("limitations"),
                "evidence_count": len(g.get("evidence_items") or []),
            }

        section_7_gov_verification = {
            "overall_status": gov_summary.get("overall_status") or "VERIFICATION_PENDING",
            "registration_verification": _gov_bucket("sale deed"),
            "patta_revenue_verification": _gov_bucket("patta"),
            "ec_verification": _gov_bucket("encumbrance"),
            "survey_record_verification": _gov_bucket("fmb"),
            "all_verification_records": gov_rows,
            "verification_distinction_notice": (
                "OFFICIAL_VERIFIED_* indicates retrieval from an authorised government portal/connector; "
                "UPLOADED_OFFICIAL_RECORD_* indicates deterministic comparison of a user-supplied extract without portal authentication; "
                "DOCUMENT_COMPARISON_ONLY indicates comparison solely among uploaded property files."
            ),
        }

        # Section 8: Legal Review Findings (Phase 7 Verified-Only)
        section_8_legal = {
            "verified_citations_count": legal_eval.get("verified_citations_count", 0),
            "abstained_topics_count": legal_eval.get("abstained_topics_count", 0),
            "provisions": legal_eval.get("legal_findings") or [],
            "notice": "Unverified legal sources (NEEDS_REVIEW / UNVERIFIED / OUTDATED) are NEVER presented as confirmed law.",
        }

        # Section 9: Authenticity & Fraud Indicators
        auth_findings = [f for f in findings if f.get("is_fraud_authenticity_indicator")]
        section_9_authenticity = {
            "indicators_count": len(auth_findings),
            "indicators": auth_findings,
            "safeguard_notice": "Flagged items are potential indicators requiring independent SRO/forensic inspection; AI/OCR analysis NEVER declares a document forged.",
        }

        # Section 10: Risk Assessment
        disc_score = ra_rep.get("discrepancy_risk_score", ra_data.get("risk_score", 0.0))
        gap_score = ra_rep.get("documentation_gap_score", 0.0)
        conf_exp = ra_rep.get("confidence_explanation", "")
        section_10_risk = {
            "overall_risk_category": overall_risk,
            "risk_score": disc_score,
            "discrepancy_risk_score": disc_score,
            "documentation_gap_score": gap_score,
            "confidence_level": ra_data.get("confidence_level", "LOW"),
            "confidence_explanation": conf_exp,
            "scoring_methodology": scoring_meth,
            "factor_breakdown": scoring_meth.get("factor_breakdown") or ra_rep.get("factor_breakdown") or [],
            "classified_findings": findings,
            "safeguards": [
                "Missing data is classified as DOCUMENTATION INCOMPLETE / VERIFICATION PENDING, NOT proof of fraud.",
                "A low-risk category is NEVER assigned merely because no discrepancy was found when documents or official checks are incomplete.",
            ],
        }

        # Section 11: Missing Documents & Recommended Actions
        lawyer_questions = [
            "Does the Seller hold valid, continuous registered title linking from the recorded Patta/Parent Deed holder?",
            "Are there any unregistered agreements, pending civil suits, or equitable mortgages not shown in supplied files?",
        ]
        if any("6256" in m or "Parent" in m for m in missing_docs):
            lawyer_questions.append("Obtain and scrutinize all missing Parent Title Deeds referenced in the Sale Deed.")
        if any("Encumbrance" in m for m in missing_docs):
            lawyer_questions.append("Obtain a fresh Form 15 Encumbrance Certificate covering at least 13–30 years from TNREGINET.")

        section_11_actions = {
            "documents_required": missing_docs,
            "official_verifications_pending": [
                m["module"] for m in comp["modules"] if m["status"] != "AVAILABLE"
            ] + ([f"Official check pending: {gov_summary.get('overall_status')}"] if gov_summary.get("overall_status") != "OFFICIAL_VERIFIED_MATCH" else []),
            "questions_for_property_lawyer": lawyer_questions,
            "sro_and_revenue_actions": ra_rep.get("11_recommended_next_steps") or [],
        }

        # Section 12: Evidence Appendix
        evidence_appendix: List[Dict[str, Any]] = []
        conf_by_doc_page = {
            (did, p["page_number"]): p.get("confidence_score")
            for did, pgs in pages_by_doc.items()
            for p in pgs
        }
        for e in all_exts:
            did = e.get("document_id")
            pnum = e.get("page_number") or 1
            evidence_appendix.append({
                "source_document_name": doc_name_by_id.get(did, f"Doc #{did}"),
                "page_number": pnum,
                "extracted_field_or_statement": e.get("field_label") or e.get("field_name"),
                "ocr_confidence": conf_by_doc_page.get((did, pnum)),
                "original_extracted_value": e.get("extracted_value"),
                "comparison_result": e.get("review_status") or "EXTRACTED",
                "source_citation": f"Doc #{did}, Page {pnum} ({e.get('extraction_method')})",
            })
        for gv in gov_rows:
            for ev in gv.get("evidence_items", []):
                evidence_appendix.append({
                    "source_document_name": doc_name_by_id.get(ev.get("source_document_id"), gv.get("record_type")),
                    "page_number": ev.get("page_number") or 1,
                    "extracted_field_or_statement": ev.get("field_name"),
                    "ocr_confidence": None,
                    "original_extracted_value": ev.get("document_value"),
                    "comparison_result": f"{ev.get('comparison_result')} (vs {ev.get('government_record_value')})",
                    "source_citation": f"{gv.get('source_name')} (Verification #{gv.get('verification_id')})",
                })

        # Section 2: Executive Summary
        crit_discs = [f["risk_description"] for f in findings if f.get("risk_category") in {"CRITICAL RISK", "HIGH RISK"}]
        key_findings = [f"[{f['risk_category']}] {f['risk_description']} ({f['document_name']}, Pg {f['page_number']})" for f in findings[:8]]
        section_2_exec = {
            "overall_risk_category": overall_risk,
            "risk_score": disc_score,
            "discrepancy_risk_score": disc_score,
            "documentation_gap_score": gap_score,
            "confidence_level": ra_data.get("confidence_level", "LOW"),
            "confidence_explanation": conf_exp,
            "key_findings": key_findings,
            "critical_discrepancies": crit_discs,
            "missing_information": missing_docs,
            "verification_limitations": comp["warnings"] + [section_7_gov_verification["verification_distinction_notice"]],
        }

        # Section 1: Report Cover
        section_1_cover = {
            "property_reference_id": prop_dict.get("property_reference") or f"PROP-{property_id}",
            "property_name": prop_dict.get("property_name"),
            "report_reference": report_ref,
            "report_version": report_version,
            "report_generation_date": now.isoformat(),
            "report_generation_date_display": format_readable_datetime(now),
            "assessment_status": assessment_status,
            "disclaimer": MANDATORY_DISCLAIMER[0],
        }

        raw_report = {
            "completeness": comp,
            "selected_document_ids": doc_ids,
            "1_report_cover": section_1_cover,
            "2_executive_summary": section_2_exec,
            "3_property_details": section_3_property_details,
            "4_document_inventory": section_4_inventory,
            "5_ownership_chain_analysis": section_5_ownership,
            "6_document_consistency_analysis": section_6_consistency,
            "7_government_record_verification": section_7_gov_verification,
            "8_legal_review_findings": section_8_legal,
            "9_authenticity_and_fraud_indicators": section_9_authenticity,
            "10_risk_assessment": section_10_risk,
            "11_missing_documents_and_recommended_actions": section_11_actions,
            "12_evidence_appendix": evidence_appendix,
            "13_disclaimer": MANDATORY_DISCLAIMER,
        }
        return _deep_sanitize(raw_report)
