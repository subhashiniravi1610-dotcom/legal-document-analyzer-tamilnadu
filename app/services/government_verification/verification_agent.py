"""
LangGraph Government Record Verification Agent (Phase 8).
Implements all 12 LangChain @tools and coordinates deterministic verification
comparisons, guided official portal retrieval, uploaded official record ingestion,
audit-logged execution tracing, and Verification Report generation.
"""

import json
import re
from typing import Any, Callable, Dict, List, Optional, TypedDict

from langchain_core.tools import tool
from langgraph.graph import END, StateGraph

from app.config import logger
from app.database.connection import get_db_session
from app.database.models import (
    Document,
    ExtractedPage,
    OwnershipAnalysis,
    OwnershipEvent,
    Property,
    PropertyExtraction,
)
from app.services.government_verification.comparison_engine import (
    compare_dates,
    compare_extents,
    compare_location_fields,
    compare_person_names,
    compare_registration_numbers,
    compare_survey_identifiers,
    evaluate_ec_coverage,
    normalize_reg_number,
    normalize_sro,
)
from app.services.government_verification.constants import (
    AUTHENTICATION_NOT_CONFIRMED,
    DOCUMENT_COMPARISON_ONLY,
    HUMAN_REVIEW_REQUIRED,
    INSUFFICIENT_INFORMATION,
    OFFICIAL_SOURCE_UNAVAILABLE,
    OFFICIAL_VERIFIED_MATCH,
    OFFICIAL_VERIFIED_MISMATCH,
    PHASE8_LEGAL_SAFEGUARDS,
    UPLOADED_OFFICIAL_RECORD_MATCH,
    UPLOADED_OFFICIAL_RECORD_MISMATCH,
    VERIFICATION_PENDING,
)
from app.services.government_verification.portal_gateway import OfficialPortalGateway
from app.services.ownership.event_extractor import normalize_date_str
from app.utils.helpers import to_json_serializable


# -----------------------------------------------------------------------------
# Helper: Extract structured record dictionary from document pages/extractions
# -----------------------------------------------------------------------------
def extract_structured_fields_from_text(text: str, record_type: str = "Official Record") -> Dict[str, Any]:
    """Deterministic fallback parser for uploaded official PDF/TXT text when Phase 4 rows are absent."""
    res: Dict[str, Any] = {"raw_text": text or "", "document_numbers": []}
    if not text:
        return res

    for m in re.finditer(r"(?:document\s*no\.?|doc\.?\s*no\.?|reg\.?\s*no\.?|பத்திர\s*எண்)\s*[:.\-]?\s*(\d{1,6}\s*(?:/|of)\s*\d{4})", text, re.IGNORECASE):
        norm = normalize_reg_number(m.group(1))
        if norm and norm not in res["document_numbers"]:
            res["document_numbers"].append(norm)
    if res["document_numbers"]:
        res["document_number"] = res["document_numbers"][0]

    m_patta = re.search(r"(?:patta\s*no\.?|பட்டா\s*எண்)\s*[:.\-]?\s*(\d{1,10})", text, re.IGNORECASE)
    if m_patta:
        res["patta_number"] = m_patta.group(1).strip()

    m_owner = re.search(r"(?:recorded\s*owner|owner(?:\s*name)?|pattadar)\s*[:.\-]\s*([^\n;]+)", text, re.IGNORECASE)
    if m_owner:
        res["owner_name"] = m_owner.group(1).strip()

    m_seller = re.search(r"(?:seller|vendor|executant|transferor)\s*[:.\-]\s*([^\n;]+)", text, re.IGNORECASE)
    if m_seller:
        res["seller_details"] = m_seller.group(1).strip()

    m_buyer = re.search(r"(?:buyer|purchaser|claimant|transferee)\s*[:.\-]\s*([^\n;]+)", text, re.IGNORECASE)
    if m_buyer:
        res["purchaser_details"] = m_buyer.group(1).strip()

    m_sro = re.search(r"(?:sro|sub[\s\-]*registrar\s*office(?:\s*name)?)\s*[:.\-]?\s*([A-Za-z][A-Za-z\s\.]{2,40})", text, re.IGNORECASE)
    if m_sro:
        res["registration_office"] = m_sro.group(1).strip()

    m_srv = re.search(r"(?:survey\s*no\.?s?|s\.?\s*no\.?|புல\s*எண்)\s*[:.\-]?\s*([0-9]+(?:/[0-9A-Za-z]+)?(?:\s*,\s*[0-9]+(?:/[0-9A-Za-z]+)?)*)", text, re.IGNORECASE)
    if m_srv:
        res["survey_number"] = m_srv.group(1).strip()

    m_sub = re.search(r"(?:sub[\s\-]*division(?:\s*no\.?)?|உட்பிரிவு)\s*[:.\-]?\s*([0-9A-Za-z/, ]+)", text, re.IGNORECASE)
    if m_sub:
        res["subdivision_number"] = m_sub.group(1).strip().split("\n")[0]

    m_ext = re.search(r"(?:extent|area|பரப்பு)\s*[:.\-]?\s*([0-9,.\-\s]+(?:sq\.?\s*ft|sqft|sq\.?\s*m|cents?|acres?|hectare\s*-\s*are|ares?))", text, re.IGNORECASE)
    if m_ext:
        res["extent"] = m_ext.group(1).strip()

    for loc_f in ("district", "taluk", "village"):
        m_loc = re.search(rf"\b{loc_f}\s*[:.\-]\s*([A-Za-z\s]{{2,40}})", text, re.IGNORECASE)
        if m_loc:
            res[loc_f] = m_loc.group(1).strip().split("\n")[0].strip()

    m_exec = re.search(r"(?:execution\s*date)\s*[:.\-]?\s*([0-9]{1,4}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4})", text, re.IGNORECASE)
    if m_exec:
        res["execution_date"] = m_exec.group(1).strip()

    m_regd = re.search(r"(?:registration\s*date|reg\.?\s*date)\s*[:.\-]?\s*([0-9]{1,4}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4})", text, re.IGNORECASE)
    if m_regd:
        res["registration_date"] = m_regd.group(1).strip()

    m_sp = re.search(r"search\s*period\s*[:.\-]?\s*([0-9]{2,4}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4})\s*(?:to|-|–)\s*([0-9]{2,4}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4})", text, re.IGNORECASE)
    if m_sp:
        res["search_period_start"] = normalize_date_str(m_sp.group(1))
        res["search_period_end"] = normalize_date_str(m_sp.group(2))

    # Pagination gap check
    p_of_n = re.findall(r"\bpage\s+(\d+)\s+of\s+(\d+)\b", text, re.IGNORECASE)
    if p_of_n:
        res["declared_total_pages"] = max(int(tot) for _, tot in p_of_n)

    return res


# -----------------------------------------------------------------------------
# 12 Required LangChain @tool Definitions
# -----------------------------------------------------------------------------
@tool
def get_property_profile(property_id: int) -> str:
    """Retrieve the Property master profile from SQLite."""
    with get_db_session() as session:
        prop = session.query(Property).filter_by(property_id=property_id).first()
        if not prop:
            return json.dumps({"error": f"Property #{property_id} not found."})
        return json.dumps(to_json_serializable(prop.to_dict()), ensure_ascii=False)


@tool
def get_extracted_document_data(property_id: int, document_ids_json: Optional[str] = None) -> str:
    """Retrieve uploaded documents, extracted pages, and Phase 4 PropertyExtraction data."""
    doc_filter = set(json.loads(document_ids_json)) if document_ids_json else None
    with get_db_session() as session:
        q = session.query(Document).filter_by(property_id=property_id).order_by(Document.document_id.asc())
        docs = [d for d in q.all() if not doc_filter or d.document_id in doc_filter]
        bundle: List[Dict[str, Any]] = []
        for d in docs:
            pages = [
                p.to_dict()
                for p in session.query(ExtractedPage).filter_by(document_id=d.document_id).order_by(ExtractedPage.page_number.asc()).all()
            ]
            exts = [
                e.to_dict()
                for e in session.query(PropertyExtraction).filter_by(document_id=d.document_id).all()
            ]
            field_map: Dict[str, Any] = {}
            field_pages: Dict[str, int] = {}
            for e in exts:
                fn = e.get("field_name")
                if fn and (fn not in field_map or (e.get("extracted_value") and not field_map[fn])):
                    field_map[fn] = e.get("extracted_value")
                    field_pages[fn] = e.get("page_number") or 1
            raw_text = "\n".join((p.get("reviewed_text") or p.get("translated_text") or p.get("extracted_text") or "") for p in pages)
            parsed = extract_structured_fields_from_text(raw_text, d.document_category)
            for k, v in parsed.items():
                if k not in field_map or not field_map[k]:
                    field_map[k] = v
            low_conf = [p["page_number"] for p in pages if p.get("confidence_score") is not None and p["confidence_score"] < 45.0]
            bundle.append({
                "document_id": d.document_id,
                "document_name": d.original_filename,
                "document_category": d.document_category,
                "sha256_hash": d.sha256_hash,
                "page_count": len(pages),
                "low_confidence_pages": low_conf,
                "fields": field_map,
                "field_pages": field_pages,
                "raw_text": raw_text,
            })
    return json.dumps(to_json_serializable(bundle), ensure_ascii=False)


@tool
def get_ownership_chain(property_id: int) -> str:
    """Retrieve Phase 6 Ownership Chain Analysis and OwnershipEvents for cross-checking."""
    with get_db_session() as session:
        oa = session.query(OwnershipAnalysis).filter_by(property_id=property_id).order_by(OwnershipAnalysis.analysis_id.desc()).first()
        events = [
            e.to_dict()
            for e in session.query(OwnershipEvent).filter_by(property_id=property_id).order_by(OwnershipEvent.event_id.asc()).all()
        ]
        if not oa:
            return json.dumps({"analysis_status": "NOT_RUN", "events": events, "missing_links": [], "conflicts": []})
        return json.dumps(to_json_serializable({
            "analysis_status": oa.analysis_status,
            "events": events,
            "missing_links": json.loads(oa.missing_links) if oa.missing_links else [],
            "conflicts": json.loads(oa.conflicts) if oa.conflicts else [],
        }), ensure_ascii=False)


@tool
def identify_required_records(documents_json: str) -> str:
    """Identify required Tamil Nadu government records based on uploaded property documents."""
    docs = json.loads(documents_json) if documents_json else []
    cats = {(d.get("document_category") or "").lower() for d in docs}
    required = [
        {"record_type": "Sale Deed (Certified Copy)", "portal": "TNREGINET", "present_in_portfolio": any("sale deed" in c for c in cats)},
        {"record_type": "Parent Deed / Prior Title Deeds", "portal": "TNREGINET", "present_in_portfolio": any("parent deed" in c for c in cats)},
        {"record_type": "Encumbrance Certificate (EC)", "portal": "TNREGINET", "present_in_portfolio": any("encumbrance" in c or c == "ec" for c in cats)},
        {"record_type": "Patta / Chitta Extract", "portal": "TN_ESERVICES", "present_in_portfolio": any(k in c for c in cats for k in ("patta", "chitta", "a-register", "adangal"))},
        {"record_type": "FMB Sketch", "portal": "TN_ESERVICES", "present_in_portfolio": any("fmb" in c or "sketch" in c for c in cats)},
        {"record_type": "Layout / Building Approval", "portal": "PLANNING_AUTHORITY", "present_in_portfolio": any("layout" in c or "building approval" in c for c in cats)},
    ]
    return json.dumps(required, ensure_ascii=False)


@tool
def retrieve_authorised_official_record(record_type: str, query_params_json: str) -> str:
    """Attempt retrieval ONLY through authorised official channels; returns OFFICIAL_SOURCE_UNAVAILABLE + manual steps if gated."""
    params = json.loads(query_params_json) if query_params_json else {}
    res = OfficialPortalGateway.attempt_authorised_retrieval(record_type, params)
    return json.dumps(res, ensure_ascii=False)


@tool
def ingest_uploaded_official_record(record_type: str, filename: str, raw_text: str, source_url: Optional[str] = None, physical_page_count: Optional[int] = None) -> str:
    """Parse user-uploaded official PDF/TXT extract and validate official source URL and page completeness."""
    url_val = OfficialPortalGateway.validate_supplied_portal_url(source_url)
    parsed = extract_structured_fields_from_text(raw_text, record_type)
    incomplete = False
    if parsed.get("declared_total_pages") and physical_page_count and physical_page_count < parsed["declared_total_pages"]:
        incomplete = True
    return json.dumps({
        "record_type": record_type,
        "filename": filename,
        "source_url": source_url,
        "url_validation": url_val,
        "incomplete_pdf": incomplete,
        "physical_page_count": physical_page_count,
        "parsed_fields": parsed,
    }, ensure_ascii=False)


@tool
def compare_property_fields(doc_fields_json: str, official_fields_json: str) -> str:
    """Deterministically compare survey numbers, subdivisions, extents, and district/taluk/village."""
    doc_f = json.loads(doc_fields_json) if doc_fields_json else {}
    off_f = json.loads(official_fields_json) if official_fields_json else {}
    evidences: List[Dict[str, Any]] = []

    srv = compare_survey_identifiers(doc_f.get("survey_number"), doc_f.get("subdivision_number"), off_f.get("survey_number"), off_f.get("subdivision_number"))
    evidences.append({
        "field_name": "survey_and_subdivision",
        "document_value": f"{doc_f.get('survey_number') or 'N/A'} / Subdiv: {doc_f.get('subdivision_number') or 'N/A'}",
        "government_record_value": f"{off_f.get('survey_number') or 'N/A'} / Subdiv: {off_f.get('subdivision_number') or 'N/A'}",
        "comparison_result": srv["result"],
        "evidence_text": srv["reason"],
    })

    ext_d = doc_f.get("property_extent") or doc_f.get("extent")
    ext_o = off_f.get("property_extent") or off_f.get("extent")
    if ext_d or ext_o:
        ext_res = compare_extents(ext_d, doc_f.get("measurement_unit") or doc_f.get("extent_unit"), ext_o, off_f.get("measurement_unit") or off_f.get("extent_unit"))
        evidences.append({
            "field_name": "extent",
            "document_value": str(ext_d or "N/A"),
            "government_record_value": str(ext_o or "N/A"),
            "comparison_result": ext_res["result"],
            "evidence_text": ext_res["reason"],
        })

    evidences.extend(compare_location_fields(doc_f, off_f))
    return json.dumps(evidences, ensure_ascii=False)


@tool
def compare_registration_details(doc_fields_json: str, official_fields_json: str) -> str:
    """Deterministically compare document number, SRO, execution date, registration date, seller, buyer, and parent ref."""
    doc_f = json.loads(doc_fields_json) if doc_fields_json else {}
    off_f = json.loads(official_fields_json) if official_fields_json else {}
    evidences: List[Dict[str, Any]] = []

    reg_cmp = compare_registration_numbers(doc_f.get("document_number"), off_f.get("document_number"))
    evidences.append({
        "field_name": "document_number",
        "document_value": doc_f.get("document_number") or "Missing",
        "government_record_value": off_f.get("document_number") or "Missing",
        "comparison_result": reg_cmp["result"],
        "evidence_text": reg_cmp["reason"],
    })

    s1, s2 = doc_f.get("registration_office"), off_f.get("registration_office")
    if s1 or s2:
        ns1, ns2 = normalize_sro(s1), normalize_sro(s2)
        sro_res = "EXACT_MATCH" if (ns1 and ns1 == ns2) else ("MISSING_IN_OFFICIAL_RECORD" if s1 and not s2 else ("MISSING_IN_DOCUMENT" if s2 and not s1 else "MISMATCH"))
        evidences.append({
            "field_name": "registration_office",
            "document_value": s1 or "Missing",
            "government_record_value": s2 or "Missing",
            "comparison_result": sro_res,
            "evidence_text": f"SRO comparison: {s1 or 'Missing'} vs {s2 or 'Missing'}.",
        })

    if doc_f.get("registration_date") or off_f.get("registration_date"):
        dcmp = compare_dates(doc_f.get("registration_date"), off_f.get("registration_date"), "Registration Date")
        evidences.append({
            "field_name": "registration_date",
            "document_value": doc_f.get("registration_date") or "Missing",
            "government_record_value": off_f.get("registration_date") or "Missing",
            "comparison_result": dcmp["result"],
            "evidence_text": dcmp["reason"],
        })

    for role_key, label in (("seller_details", "seller"), ("purchaser_details", "buyer")):
        if doc_f.get(role_key) or off_f.get(role_key):
            pcmp = compare_person_names(doc_f.get(role_key), off_f.get(role_key))
            evidences.append({
                "field_name": label,
                "document_value": doc_f.get(role_key) or "Missing",
                "government_record_value": off_f.get(role_key) or "Missing",
                "comparison_result": pcmp["result"],
                "evidence_text": pcmp["reason"],
            })
    return json.dumps(evidences, ensure_ascii=False)


@tool
def compare_revenue_records(deed_fields_json: str, revenue_fields_json: str) -> str:
    """Deterministically compare Patta/Chitta/A-Register/FMB details against Sale Deed."""
    deed_f = json.loads(deed_fields_json) if deed_fields_json else {}
    rev_f = json.loads(revenue_fields_json) if revenue_fields_json else {}
    evidences: List[Dict[str, Any]] = []

    if rev_f.get("patta_number") or deed_f.get("patta_number"):
        p1, p2 = str(deed_f.get("patta_number") or "").strip(), str(rev_f.get("patta_number") or "").strip()
        if p1 and p2:
            evidences.append({
                "field_name": "patta_number",
                "document_value": p1,
                "government_record_value": p2,
                "comparison_result": "EXACT_MATCH" if p1 == p2 else "MISMATCH",
                "evidence_text": f"Patta No comparison: Deed={p1} vs Revenue={p2}.",
            })

    rev_owner = rev_f.get("owner_name")
    deed_seller = deed_f.get("seller_details")
    deed_buyer = deed_f.get("purchaser_details")
    if rev_owner:
        cmp_buyer = compare_person_names(deed_buyer, rev_owner) if deed_buyer else {"result": "MISMATCH"}
        cmp_seller = compare_person_names(deed_seller, rev_owner) if deed_seller else {"result": "MISMATCH"}
        best = cmp_buyer if cmp_buyer["result"] in {"EXACT_MATCH", "TRANSLITERATION_VARIATION_REVIEW"} else cmp_seller
        evidences.append({
            "field_name": "recorded_owner_vs_deed_parties",
            "document_value": f"Seller: {deed_seller or 'N/A'} | Buyer: {deed_buyer or 'N/A'}",
            "government_record_value": rev_owner,
            "comparison_result": best["result"],
            "evidence_text": best.get("reason") or "Revenue owner comparison completed (Patta is prima facie only, not conclusive civil title).",
        })

    prop_cmps = json.loads(compare_property_fields.invoke({
        "doc_fields_json": json.dumps(deed_f, ensure_ascii=False),
        "official_fields_json": json.dumps(rev_f, ensure_ascii=False),
    }))
    evidences.extend(prop_cmps)
    return json.dumps(evidences, ensure_ascii=False)


@tool
def identify_missing_records(required_records_json: str, docs_json: str) -> str:
    """Identify missing government records and missing referenced Parent Deeds."""
    reqs = json.loads(required_records_json) if required_records_json else []
    docs = json.loads(docs_json) if docs_json else []
    missing = [r["record_type"] for r in reqs if not r.get("present_in_portfolio")]

    uploaded_doc_nos = {
        normalize_reg_number(d["fields"].get("document_number"))
        for d in docs
        if d.get("fields", {}).get("document_number")
    }
    for d in docs:
        pref = d.get("fields", {}).get("parent_document_reference")
        if pref:
            pno = normalize_reg_number(pref)
            if pno and pno not in uploaded_doc_nos:
                missing.append(f"Referenced Parent Deed {pno} (cited in {d.get('document_name')})")
    return json.dumps(missing, ensure_ascii=False)


@tool
def generate_verification_findings(evidences_json: str, missing_records_json: str) -> str:
    """Convert raw comparison evidence items and missing records into categorized verification findings."""
    evidences = json.loads(evidences_json) if evidences_json else []
    missing = json.loads(missing_records_json) if missing_records_json else []
    findings: List[Dict[str, Any]] = []
    for ev in evidences:
        res = ev.get("comparison_result")
        if res in {"MISMATCH", "TRANSLITERATION_VARIATION_REVIEW", "MISSING_IN_OFFICIAL_RECORD", "MISSING_IN_DOCUMENT"}:
            findings.append({
                "field_name": ev.get("field_name"),
                "comparison_result": res,
                "details": ev.get("evidence_text"),
                "human_review_required": True,
            })
    for m in missing:
        findings.append({
            "field_name": "missing_government_record",
            "comparison_result": "MISSING_RECORD",
            "details": f"Missing record requiring official retrieval: {m}",
            "human_review_required": True,
        })
    return json.dumps(findings, ensure_ascii=False)


@tool
def create_verification_report(summary_payload_json: str) -> str:
    """Render a structured Markdown Government Record Verification Report with strict legal safeguards."""
    data = json.loads(summary_payload_json) if summary_payload_json else {}
    prop = data.get("property_profile") or {}
    items = data.get("verifications") or []
    missing = data.get("missing_records") or []
    lines = [
        "# Government Record Verification Report (Phase 8)",
        f"**Property:** {prop.get('property_name', 'N/A')} (Survey: {prop.get('survey_number') or 'N/A'}, District: {prop.get('district') or 'N/A'})",
        f"**Overall Verification Status:** `{data.get('overall_status', VERIFICATION_PENDING)}`",
        f"**Human Review Status:** `HUMAN_REVIEW_REQUIRED`",
        "",
        "## Verification Items & Evidence",
    ]
    for it in items:
        lines.append(
            f"- **{it.get('record_type')}** | Status: `{it.get('verification_status')}` | "
            f"Method: `{it.get('verification_method')}` | Source: {it.get('source_name')} ({it.get('source_url') or 'N/A'})"
        )
        for ev in it.get("evidence_items", []):
            if ev.get("comparison_result") not in {"EXACT_MATCH", "NORMALIZED_MATCH"}:
                lines.append(f"  - [{ev.get('comparison_result')}] `{ev.get('field_name')}`: {ev.get('evidence_text')}")
    lines += ["", "## Missing Records"]
    for m in missing:
        lines.append(f"- {m}")
    if not missing:
        lines.append("- None identified.")
    lines += ["", "## Verification Limitations & Legal Safeguards"]
    for sg in PHASE8_LEGAL_SAFEGUARDS:
        lines.append(f"- {sg}")
    return "\n".join(lines)


# -----------------------------------------------------------------------------
# LangGraph State & Workflow
# -----------------------------------------------------------------------------
class GovVerificationState(TypedDict):
    property_id: int
    document_ids: Optional[List[int]]
    official_uploads: List[Dict[str, Any]]
    authorised_connector: Optional[Callable[[str, Dict[str, Any]], Optional[Dict[str, Any]]]]
    search_period_start: Optional[str]
    search_period_end: Optional[str]
    property_profile: Dict[str, Any]
    documents_bundle: List[Dict[str, Any]]
    ownership_chain: Dict[str, Any]
    required_records: List[Dict[str, Any]]
    missing_records: List[str]
    verification_records: List[Dict[str, Any]]
    overall_status: str
    report_markdown: str
    tool_execution_log: List[Dict[str, Any]]


def _node_gather_context(state: GovVerificationState) -> Dict[str, Any]:
    pid = state["property_id"]
    prof = json.loads(get_property_profile.invoke({"property_id": pid}))
    if "error" in prof:
        raise ValueError(prof["error"])
    doc_ids_json = json.dumps(state["document_ids"]) if state.get("document_ids") else None
    docs = json.loads(get_extracted_document_data.invoke({"property_id": pid, "document_ids_json": doc_ids_json}))
    oa = json.loads(get_ownership_chain.invoke({"property_id": pid}))
    reqs = json.loads(identify_required_records.invoke({"documents_json": json.dumps(docs, ensure_ascii=False)}))
    missing = json.loads(identify_missing_records.invoke({
        "required_records_json": json.dumps(reqs, ensure_ascii=False),
        "docs_json": json.dumps(docs, ensure_ascii=False),
    }))
    return {
        "property_profile": prof,
        "documents_bundle": docs,
        "ownership_chain": oa,
        "required_records": reqs,
        "missing_records": missing,
        "tool_execution_log": state.get("tool_execution_log", []) + [{
            "step": "1. gather_context",
            "tools": ["get_property_profile", "get_extracted_document_data", "get_ownership_chain", "identify_required_records", "identify_missing_records"],
            "summary": f"Loaded {len(docs)} uploaded document(s); {len(missing)} missing record item(s).",
        }],
    }


def _build_evidence_item(doc_id: Optional[int], page: Optional[int], cmp_dict: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "source_document_id": doc_id,
        "page_number": page or 1,
        "field_name": cmp_dict["field_name"],
        "document_value": cmp_dict["document_value"],
        "government_record_value": cmp_dict["government_record_value"],
        "comparison_result": cmp_dict["comparison_result"],
        "evidence_text": cmp_dict["evidence_text"],
    }


def _node_verify_and_compare(state: GovVerificationState) -> Dict[str, Any]:
    docs = state.get("documents_bundle", [])
    official_uploads = state.get("official_uploads") or []
    connector = state.get("authorised_connector")
    log = list(state.get("tool_execution_log", []))
    verifications: List[Dict[str, Any]] = []

    deeds = [d for d in docs if any(k in d["document_category"].lower() for k in ("sale deed", "parent deed", "gift", "settlement", "partition", "release"))]
    revs = [d for d in docs if any(k in d["document_category"].lower() for k in ("patta", "chitta", "adangal", "a-register", "fmb"))]
    ecs = [d for d in docs if "encumbrance" in d["document_category"].lower() or d["document_category"].lower() == "ec"]

    # 1. Process explicitly uploaded official records OR authorised connector records
    for up in official_uploads:
        rtype = up.get("record_type") or "Official Record"
        fname = up.get("filename") or "uploaded_official_record.pdf"
        raw_txt = up.get("raw_text") or ""
        src_url = up.get("source_url")
        phys_pages = up.get("physical_page_count")
        low_ocr = bool(up.get("ocr_error"))
        off_doc_id = up.get("official_document_id")

        portal_info = OfficialPortalGateway.get_portal_info(rtype)
        ing = json.loads(ingest_uploaded_official_record.invoke({
            "record_type": rtype,
            "filename": fname,
            "raw_text": raw_txt,
            "source_url": src_url,
            "physical_page_count": phys_pages,
        }))
        off_fields = ing["parsed_fields"]
        for k, v in (up.get("explicit_fields") or {}).items():
            if v is not None:
                off_fields[k] = v

        url_val = ing["url_validation"]
        evidences: List[Dict[str, Any]] = []
        findings: List[Dict[str, Any]] = []

        # URL authenticity check
        if not url_val["valid_official_domain"]:
            findings.append({
                "type": "INCORRECT_OR_UNVERIFIED_SOURCE_URL",
                "severity": "HIGH",
                "description": url_val["reason"],
            })

        if ing.get("incomplete_pdf"):
            findings.append({
                "type": "INCOMPLETE_OFFICIAL_PDF",
                "severity": "HIGH",
                "description": f"Uploaded official PDF has {phys_pages} page(s), fewer than declared {off_fields.get('declared_total_pages')} pages.",
            })

        if low_ocr or len(raw_txt.strip()) < 20:
            findings.append({
                "type": "OCR_EXTRACTION_ERROR",
                "severity": "HIGH",
                "description": "Uploaded official record has empty or garbled OCR text; manual inspection required.",
            })

        # Select primary target property document to compare against
        target_doc = deeds[0] if deeds else (docs[0] if docs else None)
        if target_doc:
            if "encumbrance" in rtype.lower() or rtype.lower() == "ec":
                ec_res = evaluate_ec_coverage(
                    off_fields,
                    [{"document_number": d["fields"].get("document_number"), "document_name": d["document_name"], "registration_date": d["fields"].get("registration_date"), "execution_date": d["fields"].get("execution_date")} for d in deeds],
                    search_start=up.get("search_period_start") or state.get("search_period_start"),
                    search_end=up.get("search_period_end") or state.get("search_period_end"),
                )
                for iss in ec_res["issues"]:
                    findings.append(iss)
                    evidences.append({
                        "source_document_id": target_doc["document_id"],
                        "page_number": 1,
                        "field_name": iss["type"].lower(),
                        "document_value": target_doc["fields"].get("document_number") or "Deed Portfolio",
                        "government_record_value": f"EC entries={ec_res['ec_doc_numbers_found']} ({ec_res['search_period_start']}..{ec_res['search_period_end']})",
                        "comparison_result": "MISMATCH" if iss["severity"] == "HIGH" else "NOT_VERIFIED",
                        "evidence_text": iss["description"],
                    })
                # Also compare survey & village/taluk/district on EC
                p_cmps = json.loads(compare_property_fields.invoke({
                    "doc_fields_json": json.dumps(target_doc["fields"], ensure_ascii=False),
                    "official_fields_json": json.dumps(off_fields, ensure_ascii=False),
                }))
                for pc in p_cmps:
                    evidences.append(_build_evidence_item(target_doc["document_id"], 1, pc))
            elif any(k in rtype.lower() for k in ("patta", "chitta", "adangal", "a-register", "fmb")):
                r_cmps = json.loads(compare_revenue_records.invoke({
                    "deed_fields_json": json.dumps(target_doc["fields"], ensure_ascii=False),
                    "revenue_fields_json": json.dumps(off_fields, ensure_ascii=False),
                }))
                for rc in r_cmps:
                    evidences.append(_build_evidence_item(target_doc["document_id"], 1, rc))
            else:
                reg_cmps = json.loads(compare_registration_details.invoke({
                    "doc_fields_json": json.dumps(target_doc["fields"], ensure_ascii=False),
                    "official_fields_json": json.dumps(off_fields, ensure_ascii=False),
                }))
                prop_cmps = json.loads(compare_property_fields.invoke({
                    "doc_fields_json": json.dumps(target_doc["fields"], ensure_ascii=False),
                    "official_fields_json": json.dumps(off_fields, ensure_ascii=False),
                }))
                for cm in reg_cmps + prop_cmps:
                    evidences.append(_build_evidence_item(target_doc["document_id"], 1, cm))

        # Check low-OCR / error on target uploaded doc
        if target_doc and target_doc.get("low_confidence_pages"):
            findings.append({
                "type": "OCR_EXTRACTION_ERROR",
                "severity": "MEDIUM",
                "description": f"Source document {target_doc['document_name']} has low OCR confidence on pages {target_doc['low_confidence_pages']}.",
            })

        has_mismatch = any(e["comparison_result"] == "MISMATCH" for e in evidences) or any(f["severity"] == "HIGH" and f["type"] in {"MISSING_EC_ENTRY", "EC_ENCUMBRANCE_DETECTED"} for f in findings)
        has_translit = any(e["comparison_result"] == "TRANSLITERATION_VARIATION_REVIEW" for e in evidences)

        if low_ocr or len(raw_txt.strip()) < 20:
            v_status = INSUFFICIENT_INFORMATION
        elif not url_val["valid_official_domain"] or ing.get("incomplete_pdf") or up.get("unverified_authenticity", False):
            v_status = UPLOADED_OFFICIAL_RECORD_MISMATCH if has_mismatch else AUTHENTICATION_NOT_CONFIRMED
        elif has_mismatch:
            v_status = UPLOADED_OFFICIAL_RECORD_MISMATCH
        elif has_translit:
            v_status = HUMAN_REVIEW_REQUIRED
        else:
            v_status = UPLOADED_OFFICIAL_RECORD_MATCH

        verifications.append({
            "document_id": target_doc["document_id"] if target_doc else None,
            "official_document_id": off_doc_id,
            "record_type": rtype,
            "source_name": portal_info["source_name"],
            "source_url": src_url or portal_info["source_url"],
            "verification_method": "GUIDED_MANUAL_PORTAL_UPLOAD",
            "verification_status": v_status,
            "search_period_start": off_fields.get("search_period_start") or up.get("search_period_start") or state.get("search_period_start"),
            "search_period_end": off_fields.get("search_period_end") or up.get("search_period_end") or state.get("search_period_end"),
            "official_record_reference": off_fields.get("document_number") or off_fields.get("patta_number") or fname,
            "retrieved_data": off_fields,
            "findings": findings,
            "evidence_items": evidences,
            "limitations": "User-uploaded record compared deterministically; independent authenticity on official Tamil Nadu portal not confirmed automatically.",
            "human_review_status": HUMAN_REVIEW_REQUIRED,
        })

    # 2. Check Authorised Portal Connector (or report OFFICIAL_SOURCE_UNAVAILABLE honestly)
    for req in state.get("required_records", []):
        rtype = req["record_type"]
        if any(rtype.split(" ")[0].lower() in v["record_type"].lower() for v in verifications):
            continue
        auth_res = OfficialPortalGateway.attempt_authorised_retrieval(
            record_type=rtype,
            query_params={"property_id": state["property_id"], "survey_number": state["property_profile"].get("survey_number")},
            authorised_connector=connector,
        )
        if auth_res.get("available"):
            off_fields = auth_res.get("record_data") or {}
            target_doc = deeds[0] if deeds else (docs[0] if docs else None)
            evidences = []
            if target_doc:
                cmps = json.loads(compare_property_fields.invoke({
                    "doc_fields_json": json.dumps(target_doc["fields"], ensure_ascii=False),
                    "official_fields_json": json.dumps(off_fields, ensure_ascii=False),
                }))
                if any(k in rtype.lower() for k in ("sale", "parent", "deed")):
                    cmps += json.loads(compare_registration_details.invoke({
                        "doc_fields_json": json.dumps(target_doc["fields"], ensure_ascii=False),
                        "official_fields_json": json.dumps(off_fields, ensure_ascii=False),
                    }))
                elif "patta" in rtype.lower():
                    cmps = json.loads(compare_revenue_records.invoke({
                        "deed_fields_json": json.dumps(target_doc["fields"], ensure_ascii=False),
                        "revenue_fields_json": json.dumps(off_fields, ensure_ascii=False),
                    }))
                evidences = [_build_evidence_item(target_doc["document_id"], 1, c) for c in cmps]
            has_mm = any(e["comparison_result"] == "MISMATCH" for e in evidences)
            verifications.append({
                "document_id": target_doc["document_id"] if target_doc else None,
                "official_document_id": None,
                "record_type": rtype,
                "source_name": auth_res["source_name"],
                "source_url": auth_res["source_url"],
                "verification_method": "DIRECT_AUTHORISED_API",
                "verification_status": OFFICIAL_VERIFIED_MISMATCH if has_mm else OFFICIAL_VERIFIED_MATCH,
                "search_period_start": auth_res.get("search_period_start"),
                "search_period_end": auth_res.get("search_period_end"),
                "official_record_reference": auth_res.get("official_record_reference"),
                "retrieved_data": off_fields,
                "findings": [],
                "evidence_items": evidences,
                "limitations": "Verified via authorised official connector. Legal title still requires qualified advocate review.",
                "human_review_status": HUMAN_REVIEW_REQUIRED,
            })
        elif req.get("present_in_portfolio"):
            # Present in uploaded documents only -> honest OFFICIAL_SOURCE_UNAVAILABLE / DOCUMENT_COMPARISON_ONLY
            portal_info = OfficialPortalGateway.get_portal_info(rtype)
            verifications.append({
                "document_id": docs[0]["document_id"] if docs else None,
                "official_document_id": None,
                "record_type": rtype,
                "source_name": portal_info["source_name"],
                "source_url": portal_info["source_url"],
                "verification_method": "DOCUMENT_TO_DOCUMENT_COMPARISON",
                "verification_status": OFFICIAL_SOURCE_UNAVAILABLE,
                "search_period_start": None,
                "search_period_end": None,
                "official_record_reference": None,
                "retrieved_data": {},
                "findings": [{"type": "PORTAL_MANUAL_RETRIEVAL_REQUIRED", "severity": "MEDIUM", "description": auth_res["reason"]}],
                "evidence_items": [],
                "limitations": auth_res["reason"],
                "human_review_status": HUMAN_REVIEW_REQUIRED,
            })

    # 3. Document-to-Document Baseline Comparison (Deeds vs Patta vs EC)
    if deeds and revs:
        deed_d, rev_d = deeds[0], revs[0]
        r_cmps = json.loads(compare_revenue_records.invoke({
            "deed_fields_json": json.dumps(deed_d["fields"], ensure_ascii=False),
            "revenue_fields_json": json.dumps(rev_d["fields"], ensure_ascii=False),
        }))
        evs = [_build_evidence_item(deed_d["document_id"], 1, c) for c in r_cmps]
        findings_d2d = json.loads(generate_verification_findings.invoke({
            "evidences_json": json.dumps(evs, ensure_ascii=False),
            "missing_records_json": "[]",
        }))
        verifications.append({
            "document_id": deed_d["document_id"],
            "official_document_id": rev_d["document_id"],
            "record_type": f"Cross-Document Comparison ({deed_d['document_name']} vs {rev_d['document_name']})",
            "source_name": "Uploaded Property Documents (Phase 4-6 Extractions)",
            "source_url": None,
            "verification_method": "DOCUMENT_TO_DOCUMENT_COMPARISON",
            "verification_status": DOCUMENT_COMPARISON_ONLY,
            "search_period_start": None,
            "search_period_end": None,
            "official_record_reference": None,
            "retrieved_data": rev_d["fields"],
            "findings": findings_d2d,
            "evidence_items": evs,
            "limitations": "Document-to-document comparison only; NOT official government portal verification.",
            "human_review_status": HUMAN_REVIEW_REQUIRED,
        })

    # Also inspect uploaded EC documents in portfolio directly if no EC upload override was provided
    for ec_d in ecs:
        if any("encumbrance" in v["record_type"].lower() and v["verification_method"] == "GUIDED_MANUAL_PORTAL_UPLOAD" for v in verifications):
            continue
        ec_res = evaluate_ec_coverage(
            ec_d["fields"],
            [{"document_number": d["fields"].get("document_number"), "document_name": d["document_name"], "registration_date": d["fields"].get("registration_date"), "execution_date": d["fields"].get("execution_date")} for d in deeds],
            search_start=state.get("search_period_start"),
            search_end=state.get("search_period_end"),
        )
        verifications.append({
            "document_id": ec_d["document_id"],
            "official_document_id": None,
            "record_type": "Uploaded Encumbrance Certificate Analysis",
            "source_name": "Uploaded EC Document (Document Comparison Only)",
            "source_url": "https://tnreginet.gov.in",
            "verification_method": "DOCUMENT_TO_DOCUMENT_COMPARISON",
            "verification_status": DOCUMENT_COMPARISON_ONLY,
            "search_period_start": ec_res["search_period_start"],
            "search_period_end": ec_res["search_period_end"],
            "official_record_reference": ec_d["document_name"],
            "retrieved_data": ec_d["fields"],
            "findings": ec_res["issues"],
            "evidence_items": [],
            "limitations": "EC reflects registered entries only within searched dates; cannot prove absence of unregistered claims.",
            "human_review_status": HUMAN_REVIEW_REQUIRED,
        })

    # Determine overall status cleanly
    statuses = [v["verification_status"] for v in verifications]
    if OFFICIAL_VERIFIED_MISMATCH in statuses:
        overall = OFFICIAL_VERIFIED_MISMATCH
    elif UPLOADED_OFFICIAL_RECORD_MISMATCH in statuses:
        overall = UPLOADED_OFFICIAL_RECORD_MISMATCH
    elif INSUFFICIENT_INFORMATION in statuses and OFFICIAL_VERIFIED_MATCH not in statuses and UPLOADED_OFFICIAL_RECORD_MATCH not in statuses:
        overall = INSUFFICIENT_INFORMATION
    elif AUTHENTICATION_NOT_CONFIRMED in statuses and OFFICIAL_VERIFIED_MATCH not in statuses:
        overall = AUTHENTICATION_NOT_CONFIRMED
    elif OFFICIAL_VERIFIED_MATCH in statuses and OFFICIAL_SOURCE_UNAVAILABLE not in statuses:
        overall = OFFICIAL_VERIFIED_MATCH
    elif UPLOADED_OFFICIAL_RECORD_MATCH in statuses:
        overall = UPLOADED_OFFICIAL_RECORD_MATCH
    elif HUMAN_REVIEW_REQUIRED in statuses:
        overall = HUMAN_REVIEW_REQUIRED
    elif OFFICIAL_SOURCE_UNAVAILABLE in statuses:
        overall = OFFICIAL_SOURCE_UNAVAILABLE
    elif DOCUMENT_COMPARISON_ONLY in statuses:
        overall = DOCUMENT_COMPARISON_ONLY
    else:
        overall = VERIFICATION_PENDING

    log.append({
        "step": "2. verify_and_compare",
        "tools": ["retrieve_authorised_official_record", "ingest_uploaded_official_record", "compare_property_fields", "compare_registration_details", "compare_revenue_records", "generate_verification_findings"],
        "summary": f"Generated {len(verifications)} verification records; overall_status={overall}.",
    })
    return {
        "verification_records": verifications,
        "overall_status": overall,
        "tool_execution_log": log,
    }


def _node_build_report(state: GovVerificationState) -> Dict[str, Any]:
    rep_md = create_verification_report.invoke({
        "summary_payload_json": json.dumps(to_json_serializable({
            "property_profile": state.get("property_profile"),
            "overall_status": state.get("overall_status"),
            "verifications": state.get("verification_records"),
            "missing_records": state.get("missing_records"),
        }), ensure_ascii=False),
    })
    return {
        "report_markdown": rep_md,
        "tool_execution_log": state.get("tool_execution_log", []) + [{
            "step": "3. create_report",
            "tools": ["create_verification_report"],
            "summary": "Generated Markdown Government Record Verification Report.",
        }],
    }


def build_government_verification_agent():
    wf = StateGraph(GovVerificationState)
    wf.add_node("gather_context", _node_gather_context)
    wf.add_node("verify_and_compare", _node_verify_and_compare)
    wf.add_node("build_report", _node_build_report)
    wf.set_entry_point("gather_context")
    wf.add_edge("gather_context", "verify_and_compare")
    wf.add_edge("verify_and_compare", "build_report")
    wf.add_edge("build_report", END)
    return wf.compile()


class GovernmentRecordVerificationAgent:
    """Facade executing the compiled LangGraph Government Record Verification Agent."""

    _compiled = None

    @classmethod
    def get_graph(cls):
        if cls._compiled is None:
            cls._compiled = build_government_verification_agent()
        return cls._compiled

    @classmethod
    def run(
        cls,
        property_id: int,
        document_ids: Optional[List[int]] = None,
        official_uploads: Optional[List[Dict[str, Any]]] = None,
        authorised_connector: Optional[Callable[[str, Dict[str, Any]], Optional[Dict[str, Any]]]] = None,
        search_period_start: Optional[str] = None,
        search_period_end: Optional[str] = None,
    ) -> Dict[str, Any]:
        logger.info(f"Executing GovernmentRecordVerificationAgent for property_id={property_id}...")
        initial: GovVerificationState = {
            "property_id": property_id,
            "document_ids": document_ids,
            "official_uploads": official_uploads or [],
            "authorised_connector": authorised_connector,
            "search_period_start": search_period_start,
            "search_period_end": search_period_end,
            "property_profile": {},
            "documents_bundle": [],
            "ownership_chain": {},
            "required_records": [],
            "missing_records": [],
            "verification_records": [],
            "overall_status": VERIFICATION_PENDING,
            "report_markdown": "",
            "tool_execution_log": [],
        }
        return cls.get_graph().invoke(initial)
