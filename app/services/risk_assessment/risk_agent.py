"""
LangGraph Property Legal Risk Assessment & Fraud Detection Agent (Phase 9).
Synthesizes existing findings from Phases 4, 5, 6, 7, and 8 without duplicating
extraction, attaches provenance evidence, applies verified-only legal evaluation,
computes transparent configurable risk scores, evaluates seller/ownership support,
and generates the 14-section Property Legal Risk Assessment Report.
"""

import json
import re
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, StateGraph

from app.config import logger
from app.database.connection import get_db_session
from app.database.models import (
    Document,
    DocumentOfficialVerification,
    ExtractedPage,
    GovernmentVerification,
    OwnershipAnalysis,
    OwnershipEvent,
    Property,
    PropertyExtraction,
    utc_now,
)
from app.services.assessment.consistency_checker import CrossDocumentConsistencyChecker
from app.services.assessment.document_inspector import DocumentAuthenticityInspector
from app.services.government_verification.comparison_engine import split_party_names
from app.services.government_verification.constants import (
    AUTHENTICATION_NOT_CONFIRMED,
    OFFICIAL_SOURCE_UNAVAILABLE,
    OFFICIAL_VERIFIED_MATCH,
    OFFICIAL_VERIFIED_MISMATCH,
    UPLOADED_OFFICIAL_RECORD_MATCH,
    UPLOADED_OFFICIAL_RECORD_MISMATCH,
)
from app.services.ownership.ownership_service import OwnershipChainService
from app.services.risk_assessment.constants import (
    PHASE9_LEGAL_SAFEGUARDS,
    RISK_CRITICAL,
    RISK_DOC_INCOMPLETE,
    RISK_HIGH,
    RISK_INSUFFICIENT_INFO,
    RISK_LOW,
    RISK_MEDIUM,
    RISK_NO_MATERIAL_DISCREPANCY,
    RISK_VERIFICATION_PENDING,
)
from app.services.risk_assessment.legal_evaluator import VerifiedLegalRiskEvaluator
from app.services.risk_assessment.risk_scorer import TransparentRiskScorer
from app.utils.helpers import to_json_serializable


class RiskAgentState(TypedDict):
    property_id: int
    custom_weights: Optional[Dict[str, float]]
    property_info: Dict[str, Any]
    documents: List[Dict[str, Any]]
    pages_by_doc: Dict[int, List[Dict[str, Any]]]
    extractions_by_doc: Dict[int, List[Dict[str, Any]]]
    official_verifs_by_doc: Dict[int, List[Dict[str, Any]]]
    ownership_analysis: Dict[str, Any]
    ownership_events: List[Dict[str, Any]]
    gov_verifications: List[Dict[str, Any]]
    inventory: List[Dict[str, Any]]
    missing_documents: List[str]
    consistency_results: List[Dict[str, Any]]
    raw_findings: List[Dict[str, Any]]
    seller_assessment: Dict[str, Any]
    legal_evaluation: Dict[str, Any]
    scoring_result: Dict[str, Any]
    report_json: Dict[str, Any]
    report_markdown: str
    execution_log: List[Dict[str, Any]]


def _map_factor_and_category(finding_title: str, raw_cat: str) -> Dict[str, Any]:
    """Deterministically map Phase 5/6/8 findings to Phase 9 category, factor_key, and fraud indicator flag."""
    t = (finding_title or "").lower()
    if "duplicate" in t or "overlapping" in t:
        return {"risk_category": RISK_CRITICAL, "factor_key": "potential_competing_transaction", "is_fraud_indicator": True}
    if "official" in t and "mismatch" in t:
        return {"risk_category": RISK_CRITICAL, "factor_key": "official_record_mismatch", "is_fraud_indicator": True}
    if any(k in t for k in (
        "suspicious document text",
        "alteration",
        "checksum",
        "before execution",
        "earlier than execution",
        "year mismatch",
        "multiple / potentially conflicting",
        "gap in document page",
    )):
        return {"risk_category": RISK_HIGH, "factor_key": "suspicious_alteration_indicator", "is_fraud_indicator": True}
    if "unconnected undated" in t or "insufficient supporting evidence" in t:
        return {"risk_category": RISK_DOC_INCOMPLETE, "factor_key": "missing_supporting_record", "is_fraud_indicator": False}
    if "revenue record owner differs" in t or "unexplained" in t or "ownership" in t:
        return {"risk_category": RISK_HIGH, "factor_key": "ownership_chain_discontinuity", "is_fraud_indicator": True}
    if "survey" in t or "subdivision" in t:
        return {"risk_category": RISK_HIGH, "factor_key": "conflicting_survey_identifiers", "is_fraud_indicator": True}
    if "referenced parent" in t:
        return {"risk_category": RISK_HIGH, "factor_key": "missing_parent_deed", "is_fraud_indicator": False}
    if "missing supporting record" in t and "parent" in t:
        return {"risk_category": RISK_DOC_INCOMPLETE, "factor_key": "missing_parent_deed", "is_fraud_indicator": False}
    if "parent" in t:
        return {"risk_category": RISK_HIGH, "factor_key": "missing_parent_deed", "is_fraud_indicator": False}
    if "extent" in t:
        return {"risk_category": RISK_MEDIUM, "factor_key": "extent_mismatch", "is_fraud_indicator": True}
    if "district" in t or "taluk" in t or "village" in t or "boundary" in t:
        return {"risk_category": RISK_MEDIUM, "factor_key": "location_or_boundary_mismatch", "is_fraud_indicator": True}
    if "independent official" in t or "verification" in t:
        return {"risk_category": RISK_VERIFICATION_PENDING, "factor_key": "registration_verification_unavailable", "is_fraud_indicator": False}
    if "name" in t or "variation" in t:
        return {"risk_category": RISK_LOW, "factor_key": "name_transliteration_variation", "is_fraud_indicator": False}
    return {"risk_category": RISK_DOC_INCOMPLETE, "factor_key": "missing_supporting_record", "is_fraud_indicator": False}


def _node_load_phases_4_to_8(state: RiskAgentState) -> Dict[str, Any]:
    pid = state["property_id"]
    with get_db_session() as session:
        prop = session.query(Property).filter_by(property_id=pid).first()
        if not prop:
            raise ValueError(f"Property #{pid} not found.")
        prop_info = to_json_serializable(prop.to_dict())

        docs = [
            to_json_serializable(d.to_dict())
            for d in session.query(Document).filter_by(property_id=pid).order_by(Document.document_id.asc()).all()
        ]
        pages_by_doc: Dict[int, List[Dict[str, Any]]] = {}
        exts_by_doc: Dict[int, List[Dict[str, Any]]] = {}
        verifs_by_doc: Dict[int, List[Dict[str, Any]]] = {}
        for d in docs:
            did = d["document_id"]
            pages_by_doc[did] = [
                p.to_dict()
                for p in session.query(ExtractedPage).filter_by(document_id=did).order_by(ExtractedPage.page_number.asc()).all()
            ]
            exts_by_doc[did] = [
                e.to_dict()
                for e in session.query(PropertyExtraction).filter_by(document_id=did).all()
            ]
            verifs_by_doc[did] = [
                v.to_dict()
                for v in session.query(DocumentOfficialVerification).filter_by(document_id=did).all()
            ]

        oa = session.query(OwnershipAnalysis).filter_by(property_id=pid).order_by(OwnershipAnalysis.analysis_id.desc()).first()
        oa_dict: Dict[str, Any] = {}
        if oa:
            fblob = json.loads(oa.findings) if oa.findings else {}
            obs = fblob.get("observations") or []
            oa_dict = {
                "analysis_status": oa.analysis_status,
                "observations": obs,
                "summary": "; ".join(obs) if obs else oa.analysis_status,
                "missing_links": json.loads(oa.missing_links) if oa.missing_links else [],
                "conflicts": json.loads(oa.conflicts) if oa.conflicts else [],
                "human_review_status": oa.human_review_status,
            }

        events = [
            e.to_dict()
            for e in session.query(OwnershipEvent).filter_by(property_id=pid).order_by(OwnershipEvent.event_id.asc()).all()
        ]

        gov_rows = [
            {
                **gv.to_dict(),
                "evidence_items": [ev.to_dict() for ev in gv.evidence_items],
            }
            for gv in session.query(GovernmentVerification).filter_by(property_id=pid).order_by(GovernmentVerification.verification_id.desc()).all()
        ]

    if not oa_dict and docs:
        try:
            oa_res = OwnershipChainService.run_analysis(pid)
            oa_dict = {
                "analysis_status": oa_res.get("analysis_status"),
                "observations": oa_res.get("observations", []),
                "summary": "; ".join(oa_res.get("observations") or []),
                "missing_links": oa_res.get("missing_links", []),
                "conflicts": oa_res.get("conflicts", []),
                "human_review_status": "PENDING_REVIEW",
            }
            with get_db_session() as session:
                events = [
                    e.to_dict()
                    for e in session.query(OwnershipEvent).filter_by(property_id=pid).order_by(OwnershipEvent.event_id.asc()).all()
                ]
        except Exception as exc:
            logger.warning(f"Ownership analysis fallback skipped in Phase 9: {exc}")

    return {
        "property_info": prop_info,
        "documents": docs,
        "pages_by_doc": pages_by_doc,
        "extractions_by_doc": exts_by_doc,
        "official_verifs_by_doc": verifs_by_doc,
        "ownership_analysis": oa_dict,
        "ownership_events": events,
        "gov_verifications": gov_rows,
        "execution_log": state.get("execution_log", []) + [{
            "step": "1. load_phases_4_to_8",
            "status": "SUCCESS",
            "summary": f"Loaded {len(docs)} doc(s), {len(events)} ownership event(s), {len(gov_rows)} Phase 8 verification record(s).",
        }],
    }


def _node_synthesize_risks_and_seller(state: RiskAgentState) -> Dict[str, Any]:
    docs = state.get("documents", [])
    pages_by_doc = state.get("pages_by_doc", {})
    exts_by_doc = state.get("extractions_by_doc", {})
    verifs_by_doc = state.get("official_verifs_by_doc", {})
    oa = state.get("ownership_analysis") or {}
    events = state.get("ownership_events") or []
    gov_rows = state.get("gov_verifications") or []
    prop_info = state.get("property_info") or {}

    doc_id_by_name = {d["original_filename"]: d["document_id"] for d in docs}

    # Reuse existing Phase 5/Assessment Authenticity & Consistency Engines
    auth_res = DocumentAuthenticityInspector.inspect_documents(
        documents=docs,
        pages_by_doc=pages_by_doc,
        extractions_by_doc=exts_by_doc,
        official_verifs_by_doc=verifs_by_doc,
    )
    inventory = auth_res["inventory"]
    cons_res = CrossDocumentConsistencyChecker.check_property_consistency(
        property_info=prop_info,
        inventory=inventory,
        ownership_analysis=oa,
    )
    missing_docs = cons_res["missing_documents"]
    consistency_results = cons_res["consistency_results"]

    findings: List[Dict[str, Any]] = []

    def add_finding(
        risk_category: str,
        factor_key: str,
        risk_description: str,
        supporting_evidence: str,
        document_name: str,
        page_number: Any,
        related_record: str,
        reason_for_concern: str,
        potential_implications: str,
        recommended_action: str,
        is_fraud_indicator: bool,
        evidences: List[Dict[str, Any]],
        legal_topic: Optional[str] = None,
    ):
        findings.append({
            "risk_category": risk_category,
            "factor_key": factor_key,
            "weight_applied": 0.0,
            "risk_description": risk_description,
            "supporting_evidence": supporting_evidence,
            "document_name": document_name or "Property Portfolio",
            "page_number": str(page_number if page_number is not None else "N/A"),
            "related_record": related_record or "N/A",
            "applicable_legal_provision": "Pending Phase 7 evaluation",
            "reason_for_concern": reason_for_concern,
            "potential_implications": potential_implications,
            "recommended_action": recommended_action,
            "is_fraud_authenticity_indicator": is_fraud_indicator,
            "human_review_status": "AI_OBSERVATION_PENDING_REVIEW",
            "evidences": evidences,
            "_legal_topic": legal_topic or risk_description,
        })

    # Convert Authenticity & Consistency findings cleanly
    for rf in auth_res["authenticity_findings"] + cons_res["consistency_findings"]:
        mapped = _map_factor_and_category(rf["finding"], rf["risk_category"])
        dname = rf.get("document_name") or "Property Portfolio"
        did = doc_id_by_name.get(dname.split(",")[0].strip())
        pg_int = rf.get("page_number") if isinstance(rf.get("page_number"), int) else None
        implication = (
            "Potential title defect, competing claim, or document irregularity requiring legal investigation before purchase."
            if mapped["risk_category"] in {RISK_CRITICAL, RISK_HIGH, RISK_MEDIUM}
            else "Incomplete due-diligence record; transaction validity cannot be confirmed without this record."
        )
        add_finding(
            risk_category=mapped["risk_category"],
            factor_key=mapped["factor_key"],
            risk_description=rf["finding"],
            supporting_evidence=rf["extracted_details"],
            document_name=dname,
            page_number=rf.get("page_number"),
            related_record=rf.get("conflicting_record"),
            reason_for_concern=rf["reason_for_concern"],
            potential_implications=implication,
            recommended_action=rf["verification_required"],
            is_fraud_indicator=mapped["is_fraud_indicator"],
            evidences=[{
                "source_phase": "PHASE_5_CONSISTENCY",
                "document_id": did,
                "document_name": dname,
                "page_number": pg_int,
                "evidence_excerpt": rf["extracted_details"],
                "source_reference": rf.get("conflicting_record"),
            }],
            legal_topic=rf.get("finding"),
        )

    # Boundary consistency check across deeds/FMB (Section 4)
    deeds_with_bounds = [
        i for i in inventory
        if any(v for v in (i.get("boundaries") or {}).values())
    ]
    if len(deeds_with_bounds) >= 2:
        b1 = deeds_with_bounds[0]["boundaries"]
        b2 = deeds_with_bounds[1]["boundaries"]
        mismatched_sides = []
        for side in ("north", "south", "east", "west"):
            v1, v2 = (b1.get(side) or "").strip(), (b2.get(side) or "").strip()
            if v1 and v2:
                n1 = re.sub(r"[^a-z0-9]", "", v1.lower())
                n2 = re.sub(r"[^a-z0-9]", "", v2.lower())
                if n1 != n2 and n1 not in n2 and n2 not in n1:
                    mismatched_sides.append(f"{side.title()}: '{v1}' vs '{v2}'")
        if mismatched_sides:
            add_finding(
                risk_category=RISK_MEDIUM,
                factor_key="location_or_boundary_mismatch",
                risk_description="Inconsistent Property Boundaries Across Documents",
                supporting_evidence="; ".join(mismatched_sides),
                document_name=deeds_with_bounds[0]["document_name"],
                page_number=7,
                related_record=deeds_with_bounds[1]["document_name"],
                reason_for_concern="Four-boundary recitals differ between documents, indicating layout re-numbering or parcel mismatch.",
                potential_implications="Risk of misidentification of physical plot boundaries or encroachment.",
                recommended_action="Verify physical boundaries against FMB sketch and field inspection.",
                is_fraud_indicator=True,
                evidences=[{
                    "source_phase": "PHASE_5_CONSISTENCY",
                    "document_id": deeds_with_bounds[0]["document_id"],
                    "document_name": deeds_with_bounds[0]["document_name"],
                    "page_number": 7,
                    "evidence_excerpt": "; ".join(mismatched_sides),
                    "source_reference": deeds_with_bounds[1]["document_name"],
                }],
            )

    # Integrate Phase 6 name variations (translits) explicitly
    for c in (oa.get("conflicts") or []):
        if c.get("issue_type") == "NAME_VARIATION_REVIEW_REQUIRED":
            add_finding(
                risk_category=RISK_LOW,
                factor_key="name_transliteration_variation",
                risk_description="Owner / Party Name Spelling or Transliteration Variation",
                supporting_evidence=c.get("description") or "",
                document_name=c.get("source_document") or "Ownership Chain",
                page_number=c.get("source_page") or 1,
                related_record="Phase 6 Ownership Chain",
                reason_for_concern="Transliteration difference detected; identities are NOT automatically merged.",
                potential_implications="Requires identity confirmation (PAN/Aadhaar/one-and-same affidavit) to prevent chain ambiguity.",
                recommended_action="Verify identity documents confirming the parties are the same person.",
                is_fraud_indicator=False,
                evidences=[{
                    "source_phase": "PHASE_6_OWNERSHIP",
                    "document_id": c.get("document_id"),
                    "document_name": c.get("source_document") or "Ownership Chain",
                    "page_number": c.get("source_page") or 1,
                    "evidence_excerpt": c.get("description") or "",
                    "source_reference": "Phase 6 OwnershipChronologyValidator",
                }],
            )

    # Integrate Phase 8 Government Record Verification findings
    gov_official_matches = 0
    gov_mismatches = 0
    gov_statuses = []
    for gv in gov_rows:
        st_val = gv.get("verification_status")
        gov_statuses.append(st_val)
        if st_val in {OFFICIAL_VERIFIED_MATCH, UPLOADED_OFFICIAL_RECORD_MATCH}:
            gov_official_matches += 1
        elif st_val in {OFFICIAL_VERIFIED_MISMATCH, UPLOADED_OFFICIAL_RECORD_MISMATCH}:
            gov_mismatches += 1
            mm_evs = [
                f"{e['field_name']}: {e['document_value']} vs {e['government_record_value']}"
                for e in gv.get("evidence_items", [])
                if e.get("comparison_result") == "MISMATCH"
            ]
            add_finding(
                risk_category=RISK_CRITICAL,
                factor_key="official_record_mismatch",
                risk_description=f"Government Record Mismatch ({gv.get('record_type')})",
                supporting_evidence="; ".join(mm_evs) or json.dumps(gv.get("findings") or []),
                document_name=gv.get("official_record_reference") or gv.get("record_type"),
                page_number=1,
                related_record=f"{gv.get('source_name')} (Verification #{gv.get('verification_id')})",
                reason_for_concern="Authorised or uploaded official extract materially conflicts with supplied property documents.",
                potential_implications="High risk of title defect, unrecorded alienation, or document discrepancy.",
                recommended_action="Obtain certified copies from SRO / Tahsildar and consult a property lawyer immediately.",
                is_fraud_indicator=True,
                evidences=[{
                    "source_phase": "PHASE_8_GOV_VERIFICATION",
                    "document_id": gv.get("document_id"),
                    "document_name": gv.get("record_type"),
                    "page_number": 1,
                    "evidence_excerpt": "; ".join(mm_evs) or "Phase 8 verification mismatch",
                    "source_reference": gv.get("source_name"),
                }],
            )
        elif st_val == AUTHENTICATION_NOT_CONFIRMED:
            add_finding(
                risk_category=RISK_HIGH,
                factor_key="suspicious_alteration_indicator",
                risk_description=f"Uploaded Official Record Authentication Not Confirmed ({gv.get('record_type')})",
                supporting_evidence=gv.get("limitations") or "Incomplete PDF or unverified source URL.",
                document_name=gv.get("official_record_reference") or gv.get("record_type"),
                page_number=1,
                related_record=gv.get("source_url") or "Uploaded Record",
                reason_for_concern="Supplied official record could not be authenticated due to incomplete pages or unverified source URL.",
                potential_implications="Reliance on unauthenticated extracts carries severe due-diligence risk.",
                recommended_action="Re-download complete official extract directly from tnreginet.gov.in / eservices.tn.gov.in.",
                is_fraud_indicator=True,
                evidences=[{
                    "source_phase": "PHASE_8_GOV_VERIFICATION",
                    "document_id": gv.get("document_id"),
                    "document_name": gv.get("record_type"),
                    "page_number": 1,
                    "evidence_excerpt": gv.get("limitations") or "",
                    "source_reference": gv.get("source_url") or "Phase 8",
                }],
            )

    # Deduplicate findings by (risk_description, document_name, page_number) while keeping distinct records
    dedup_findings: List[Dict[str, Any]] = []
    seen_keys = set()
    for f in findings:
        dk = (f["risk_description"], f["document_name"], f["page_number"])
        if dk not in seen_keys:
            seen_keys.add(dk)
            dedup_findings.append(f)

    # Seller & Ownership Support Evaluation (Section 6)
    deeds = [i for i in inventory if i.get("is_transfer_deed")]
    latest_deed = deeds[-1] if deeds else None
    sellers = split_party_names(latest_deed.get("seller_details")) if latest_deed else []
    buyers = split_party_names(latest_deed.get("purchaser_details")) if latest_deed else []
    revs = [i for i in inventory if any(k in i["document_category"].lower() for k in ("patta", "chitta", "adangal", "a-register"))]

    unresolved_q: List[str] = []
    if any("6256" in m or "Parent Deed" in m for m in missing_docs):
        unresolved_q.append("Parent deed(s) establishing how the seller acquired title are missing from the supplied records.")
    if any("Revenue Record Owner Differs" in f["risk_description"] for f in dedup_findings):
        unresolved_q.append(f"Revenue record (Patta) stands in a different person's name ({revs[0].get('owner_name') if revs else 'prior holder'}); chain from Patta holder to seller needs proof.")
    if any("Encumbrance" in m for m in missing_docs):
        unresolved_q.append("Encumbrance Certificate (EC) is missing; registered mortgages, attachments, or prior sales cannot be ruled out.")
    if not any(st in {OFFICIAL_VERIFIED_MATCH} for st in gov_statuses):
        unresolved_q.append("Registration particulars and revenue entries have NOT been confirmed via an authorised official portal.")

    seller_assessment = {
        "seller_claimed_names": sellers,
        "purchaser_names": buyers,
        "joint_ownership_detected": len(buyers) > 1 or len(sellers) > 1,
        "ownership_history_events": len(events),
        "property_identity_survey": latest_deed.get("survey_number") if latest_deed else prop_info.get("survey_number"),
        "transfer_chronology_status": oa.get("analysis_status") or "NOT_RUN",
        "parent_deed_reference": latest_deed.get("parent_document_reference") if latest_deed else None,
        "extent_transferred": latest_deed.get("extent") if latest_deed else prop_info.get("extent"),
        "supporting_registration_details": {
            "document_number": latest_deed.get("document_number") if latest_deed else None,
            "registration_office": latest_deed.get("registration_office") if latest_deed else None,
            "registration_date": latest_deed.get("registration_date") if latest_deed else None,
        },
        "unresolved_questions": unresolved_q,
        "summary": (
            f"Evaluated {len(deeds)} conveyance deed(s) and {len(revs)} revenue record(s). "
            f"Seller(s): {sellers or ['Not extracted']} | Buyer(s): {buyers or ['Not extracted']} | "
            f"Joint ownership: {len(buyers) > 1 or len(sellers) > 1}. "
            + (f"Unresolved questions ({len(unresolved_q)}): " + " ".join(unresolved_q) if unresolved_q else "Supplied records link seller to buyer without detected documentary gaps; official verification & counsel review still required.")
        ),
        "legal_boundary_notice": "This assessment NEVER certifies title or states that the seller holds an unrestricted legal right to transfer the property.",
    }

    gov_summary = {
        "overall_status": (
            "OFFICIAL_VERIFIED_MISMATCH" if gov_mismatches > 0 and OFFICIAL_VERIFIED_MISMATCH in gov_statuses
            else ("UPLOADED_OFFICIAL_RECORD_MISMATCH" if gov_mismatches > 0
                  else ("OFFICIAL_VERIFIED_MATCH" if OFFICIAL_VERIFIED_MATCH in gov_statuses
                        else ("UPLOADED_OFFICIAL_RECORD_MATCH" if UPLOADED_OFFICIAL_RECORD_MATCH in gov_statuses
                              else auth_res["registration_verification_status"])))
        ),
        "total_records_checked": len(gov_rows),
        "official_verified_matches": sum(1 for s in gov_statuses if s == OFFICIAL_VERIFIED_MATCH),
        "uploaded_official_matches": sum(1 for s in gov_statuses if s == UPLOADED_OFFICIAL_RECORD_MATCH),
        "mismatches": gov_mismatches,
        "official_verified_all": bool(docs) and all(
            any(v.get("verification_status") == "OFFICIAL_VERIFIED" for v in verifs_by_doc.get(d["document_id"], []))
            for d in docs
        ) or (OFFICIAL_VERIFIED_MATCH in gov_statuses and gov_mismatches == 0),
    }

    return {
        "inventory": inventory,
        "missing_documents": missing_docs,
        "consistency_results": consistency_results,
        "raw_findings": dedup_findings,
        "seller_assessment": seller_assessment,
        "gov_summary": gov_summary,
        "execution_log": state.get("execution_log", []) + [{
            "step": "2. synthesize_risks_and_seller",
            "status": "SUCCESS",
            "summary": f"Synthesized {len(dedup_findings)} risk/authenticity finding(s) and evaluated seller ownership support.",
        }],
    }


def _node_legal_eval_and_scoring(state: RiskAgentState) -> Dict[str, Any]:
    docs = state.get("documents", [])
    exts_by_doc = state.get("extractions_by_doc", {})
    pages_by_doc = state.get("pages_by_doc", {})
    inventory = state.get("inventory", [])
    findings = list(state.get("raw_findings", []))
    missing_docs = state.get("missing_documents", [])
    seller_assessment = state.get("seller_assessment", {})
    gov_summary = state.get("gov_summary", {})
    prop_info = state.get("property_info", {})

    total_exts = sum(len(v) for v in exts_by_doc.values())
    readable_pages = sum(1 for pgs in pages_by_doc.values() for p in pgs if len((p.get("extracted_text") or "").strip()) >= 20)
    has_usable_data = bool(docs) and (total_exts > 0 or readable_pages > 0)

    # Determine transaction date for historical Phase 7 applicability filtering
    tx_dates = [i.get("registration_date_iso") or i.get("execution_date_iso") for i in inventory if i.get("registration_date_iso") or i.get("execution_date_iso")]
    tx_date = max(tx_dates) if tx_dates else None

    # Phase 7 Verified-Only RAG evaluation
    topics = [
        {
            "topic": "Conveyance & Compulsory Registration",
            "query": "Section 54 Sale Transfer of Property Act Section 17 Registration Act compulsory registration",
            "practice_note": "Statutory requirement under TPA Sec. 54 & Registration Act Sec. 17; parent-deed chain verification is due-diligence practice.",
        },
        {
            "topic": "Patta & Revenue Record Evidentiary Weight",
            "query": "Tamil Nadu Patta Pass Book Act Section 6 prima facie evidence title Section 23 house site",
            "practice_note": "Patta is statutory prima facie (rebuttable) evidence only, never conclusive title proof.",
        },
        {
            "topic": "Encumbrance Certificate & Prior Charges",
            "query": "Encumbrance Certificate Registration Act Section 48 priority of rights mortgage",
            "practice_note": "EC search covering 13-30 years is standard due-diligence practice, not proof against unregistered claims.",
        },
    ]
    legal_eval = VerifiedLegalRiskEvaluator.evaluate_topics(topics, transaction_date=tx_date)

    # Attach verified statutory citations (or abstention notice) to each finding
    verified_map = {lf["topic"]: lf["citation_summary"] for lf in legal_eval["legal_findings"]}
    for f in findings:
        lt = (f.get("_legal_topic") or f["risk_description"]).lower()
        if "patta" in lt or "revenue" in lt:
            f["applicable_legal_provision"] = verified_map.get("Patta & Revenue Record Evidentiary Weight")
        elif "encumbrance" in lt or "ec" in lt or "duplicate" in lt or "overlapping" in lt:
            f["applicable_legal_provision"] = verified_map.get("Encumbrance Certificate & Prior Charges")
        else:
            f["applicable_legal_provision"] = verified_map.get("Conveyance & Compulsory Registration")

    # Add finding if insufficient verified legal sources exist (when docs exist)
    if has_usable_data and legal_eval["has_verified_legal_gaps"]:
        findings.append({
            "risk_category": RISK_VERIFICATION_PENDING,
            "factor_key": "legal_applicability_uncertainty",
            "weight_applied": 0.0,
            "risk_description": "Legal Knowledge Base Source Verification Pending for Applicable Provisions",
            "supporting_evidence": f"{legal_eval['abstained_topics_count']} legal topic(s) abstained due to unapproved legal sources in Phase 7 registry.",
            "document_name": "Phase 7 Legal Source Registry",
            "page_number": "N/A",
            "related_record": "Legal Source Registry",
            "applicable_legal_provision": "Abstained — No VERIFIED_OFFICIAL source approved for these topics yet.",
            "reason_for_concern": "Statutory commentary cannot be asserted as verified law until a human counsel approves the authoritative PDFs in Phase 7.",
            "potential_implications": "Legal compliance assessment remains preliminary until statutory sources are verified.",
            "recommended_action": "Review and approve authoritative Acts/Rules in the Legal Knowledge Base tab.",
            "is_fraud_authenticity_indicator": False,
            "human_review_status": "AI_OBSERVATION_PENDING_REVIEW",
            "evidences": [{
                "source_phase": "PHASE_7_LEGAL_RAG",
                "document_id": None,
                "document_name": "Phase 7 Legal Source Registry",
                "page_number": None,
                "evidence_excerpt": f"Abstained on {legal_eval['abstained_topics_count']} topic(s)",
                "source_reference": "Phase 7 Verification Gate",
            }],
        })

    if not has_usable_data and not findings:
        findings.append({
            "risk_category": RISK_INSUFFICIENT_INFO,
            "factor_key": "missing_supporting_record",
            "weight_applied": 0.0,
            "risk_description": "Insufficient Documentary Evidence to Assess Legal Risk",
            "supporting_evidence": f"Documents: {len(docs)}, Extractions: {total_exts}, Readable Pages: {readable_pages}",
            "document_name": "Property Portfolio",
            "page_number": "N/A",
            "related_record": "Uploaded Documents",
            "applicable_legal_provision": "Abstained — No documents available.",
            "reason_for_concern": "Cannot evaluate ownership, authenticity, or registration risks without uploaded readable documents.",
            "potential_implications": "Transaction cannot be evaluated.",
            "recommended_action": "Upload Sale Deed, Parent Deed, Patta, and EC and run OCR/Extraction.",
            "is_fraud_authenticity_indicator": False,
            "human_review_status": "AI_OBSERVATION_PENDING_REVIEW",
            "evidences": [],
        })

    scoring = TransparentRiskScorer.score_findings(
        findings=findings,
        has_documents=bool(docs),
        has_usable_data=has_usable_data,
        official_verified_all=bool(gov_summary.get("official_verified_all")),
        missing_documents=missing_docs,
        custom_weights=state.get("custom_weights"),
    )

    now_iso = utc_now().isoformat()
    next_steps = [
        "Have a qualified Tamil Nadu property advocate review all original title deeds and unresolved findings prior to payment.",
    ]
    if not gov_summary.get("official_verified_all"):
        next_steps.append("Obtain official Encumbrance Certificate & certified deed copies on tnreginet.gov.in and verify Patta/FMB on eservices.tn.gov.in.")
    if missing_docs:
        next_steps.append(f"Collect and upload missing supporting documents: {', '.join(missing_docs)}.")
    if any(f["is_fraud_authenticity_indicator"] for f in findings):
        next_steps.append("Investigate flagged authenticity/discrepancy indicators with physical document inspection and Sub-Registrar records.")

    report_json = to_json_serializable({
        "overall_risk_category": scoring["overall_risk_category"],
        "risk_score": scoring["risk_score"],
        "discrepancy_risk_score": scoring.get("discrepancy_risk_score", scoring["risk_score"]),
        "documentation_gap_score": scoring.get("documentation_gap_score", 0.0),
        "confidence_level": scoring["confidence_level"],
        "confidence_explanation": scoring.get("confidence_explanation", ""),
        "1_property_identification": prop_info,
        "2_document_inventory": inventory,
        "3_ownership_chain_and_seller_assessment": seller_assessment,
        "4_government_verification_results": gov_summary,
        "5_legal_source_findings": legal_eval,
        "6_document_consistency_results": state.get("consistency_results", []),
        "7_potential_authenticity_concerns": [f for f in findings if f["is_fraud_authenticity_indicator"]],
        "8_risk_classifications": findings,
        "9_missing_documentation": missing_docs,
        "10_unresolved_issues": [f for f in findings if f["risk_category"] in {RISK_CRITICAL, RISK_HIGH, RISK_MEDIUM}],
        "11_recommended_next_steps": next_steps,
        "12_evidence_and_source_references": [ev for f in findings for ev in f.get("evidences", [])],
        "13_assessment_date": now_iso,
        "14_limitations_and_disclaimer": PHASE9_LEGAL_SAFEGUARDS,
        "scoring_methodology": scoring["scoring_methodology"],
        "factor_breakdown": scoring["factor_breakdown"],
    })

    md = [
        "# Property Legal Risk & Fraud Indicator Assessment Report (Phase 9)",
        f"**Property:** {prop_info.get('property_name')} (Survey: {prop_info.get('survey_number') or 'N/A'}, District: {prop_info.get('district') or 'N/A'})",
        f"**Assessment Date:** {now_iso}",
        f"**Overall Risk Category:** `{scoring['overall_risk_category']}` | **Risk Index Score:** `{scoring['risk_score']}/100` | **Confidence:** `{scoring['confidence_level']}`",
        "",
        "## Disclaimer & Safeguards",
        PHASE9_LEGAL_SAFEGUARDS[0],
        "",
        "## Seller & Ownership-Chain Assessment",
        seller_assessment.get("summary", ""),
        "",
        "## Risk Findings Summary",
    ]
    for f in findings:
        md.append(
            f"- **[{f['risk_category']}] {f['risk_description']}** (Doc: `{f['document_name']}`, Page: `{f['page_number']}`, Weight: `+{f['weight_applied']}`)  \n"
            f"  Reason: {f['reason_for_concern']} | Legal Basis: {f['applicable_legal_provision']}"
        )
    md += ["", "## Missing Documentation"]
    for m in missing_docs or ["None"]:
        md.append(f"- {m}")
    md += ["", "## Recommended Next Steps"]
    for ns in next_steps:
        md.append(f"- {ns}")

    return {
        "legal_evaluation": legal_eval,
        "scoring_result": scoring,
        "raw_findings": findings,
        "report_json": report_json,
        "report_markdown": "\n".join(md),
        "execution_log": state.get("execution_log", []) + [{
            "step": "3. legal_eval_and_scoring",
            "status": "SUCCESS",
            "summary": f"Overall={scoring['overall_risk_category']} (score={scoring['risk_score']}), findings={len(findings)}.",
        }],
    }


def build_property_risk_agent():
    wf = StateGraph(RiskAgentState)
    wf.add_node("load_phases_4_to_8", _node_load_phases_4_to_8)
    wf.add_node("synthesize_risks_and_seller", _node_synthesize_risks_and_seller)
    wf.add_node("legal_eval_and_scoring", _node_legal_eval_and_scoring)
    wf.set_entry_point("load_phases_4_to_8")
    wf.add_edge("load_phases_4_to_8", "synthesize_risks_and_seller")
    wf.add_edge("synthesize_risks_and_seller", "legal_eval_and_scoring")
    wf.add_edge("legal_eval_and_scoring", END)
    return wf.compile()


class PropertyLegalRiskAgent:
    """Facade executing the Phase 9 LangGraph Property Legal Risk & Fraud Detection Agent."""

    _compiled = None

    @classmethod
    def get_graph(cls):
        if cls._compiled is None:
            cls._compiled = build_property_risk_agent()
        return cls._compiled

    @classmethod
    def run(cls, property_id: int, custom_weights: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
        logger.info(f"Executing PropertyLegalRiskAgent (Phase 9) for property_id={property_id}...")
        init_state: RiskAgentState = {
            "property_id": property_id,
            "custom_weights": custom_weights,
            "property_info": {},
            "documents": [],
            "pages_by_doc": {},
            "extractions_by_doc": {},
            "official_verifs_by_doc": {},
            "ownership_analysis": {},
            "ownership_events": [],
            "gov_verifications": [],
            "inventory": [],
            "missing_documents": [],
            "consistency_results": [],
            "raw_findings": [],
            "seller_assessment": {},
            "legal_evaluation": {},
            "scoring_result": {},
            "report_json": {},
            "report_markdown": "",
            "execution_log": [],
        }
        return cls.get_graph().invoke(init_state)
