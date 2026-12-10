"""
Property Legal Validity & Document Authenticity Assessment Agent (LangGraph).
Orchestrates document authenticity inspection, cross-document consistency checking,
ownership chain integration, Phase 7 verified-only legal linkage, category assignment,
and 10-section Property Assessment Report generation.
"""

import json
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, StateGraph

from app.config import logger
from app.database.connection import get_db_session
from app.database.models import (
    Document,
    DocumentOfficialVerification,
    ExtractedPage,
    OwnershipAnalysis,
    OwnershipEvent,
    Property,
    PropertyExtraction,
)
from app.services.assessment.consistency_checker import CrossDocumentConsistencyChecker
from app.services.assessment.constants import (
    ASSESSMENT_SAFEGUARDS,
    CATEGORY_DOCUMENTATION_INCOMPLETE,
    CATEGORY_DOCUMENTS_CONSISTENT,
    CATEGORY_OFFICIAL_VERIFICATION_PENDING,
    CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
    CATEGORY_POTENTIAL_LEGAL_RISK,
    CATEGORY_UNABLE_TO_ASSESS,
    make_finding,
)
from app.services.assessment.document_inspector import DocumentAuthenticityInspector
from app.services.ownership.ownership_service import OwnershipChainService


class AssessmentAgentState(TypedDict):
    property_id: int
    property_info: Dict[str, Any]
    documents: List[Dict[str, Any]]
    pages_by_doc: Dict[int, List[Dict[str, Any]]]
    extractions_by_doc: Dict[int, List[Dict[str, Any]]]
    official_verifs_by_doc: Dict[int, List[Dict[str, Any]]]
    ownership_analysis: Dict[str, Any]
    inventory: List[Dict[str, Any]]
    authenticity_findings: List[Dict[str, Any]]
    consistency_findings: List[Dict[str, Any]]
    missing_documents: List[str]
    consistency_results: List[Dict[str, Any]]
    unresolved_discrepancies: List[Dict[str, Any]]
    registration_verification_status: str
    assessment_categories: List[str]
    primary_category: str
    all_findings: List[Dict[str, Any]]
    report_json: Dict[str, Any]
    report_markdown: str
    tool_execution_log: List[Dict[str, Any]]


def _node_load_bundle(state: AssessmentAgentState) -> Dict[str, Any]:
    pid = state["property_id"]
    with get_db_session() as session:
        prop = session.query(Property).filter_by(property_id=pid).first()
        if not prop:
            raise ValueError(f"Property #{pid} not found.")
        prop_info = prop.to_dict()

        docs = [
            d.to_dict()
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
                for v in session.query(DocumentOfficialVerification).filter_by(document_id=did).order_by(DocumentOfficialVerification.verification_id.asc()).all()
            ]

        oa = (
            session.query(OwnershipAnalysis)
            .filter_by(property_id=pid)
            .order_by(OwnershipAnalysis.analysis_id.desc())
            .first()
        )
        oa_dict: Dict[str, Any] = {}
        if oa:
            findings_blob = json.loads(oa.findings) if oa.findings else {}
            obs = findings_blob.get("observations") or []
            ev_count = session.query(OwnershipEvent).filter_by(property_id=pid).count()
            oa_dict = {
                "analysis_status": oa.analysis_status,
                "summary": "; ".join(obs) if obs else f"Ownership status: {oa.analysis_status}",
                "chronology": [{} for _ in range(ev_count)],
                "missing_links": json.loads(oa.missing_links) if oa.missing_links else [],
                "conflicts": json.loads(oa.conflicts) if oa.conflicts else [],
                "human_review_required": oa.human_review_status == "PENDING_REVIEW",
            }

    if not oa_dict and docs:
        try:
            oa_res = OwnershipChainService.run_analysis(pid)
            oa_dict = {
                "analysis_status": oa_res.get("analysis_status"),
                "summary": oa_res.get("summary"),
                "chronology": oa_res.get("chronology", []),
                "missing_links": oa_res.get("missing_links", []),
                "conflicts": oa_res.get("conflicts", []),
                "human_review_required": oa_res.get("human_review_required", True),
            }
        except Exception as e:
            logger.warning(f"OwnershipChainService fallback skipped during assessment for property #{pid}: {e}")

    return {
        "property_info": prop_info,
        "documents": docs,
        "pages_by_doc": pages_by_doc,
        "extractions_by_doc": exts_by_doc,
        "official_verifs_by_doc": verifs_by_doc,
        "ownership_analysis": oa_dict,
        "tool_execution_log": state.get("tool_execution_log", []) + [{
            "step": "1. load_bundle",
            "status": "SUCCESS",
            "summary": f"Loaded property #{pid}, {len(docs)} document(s), ownership analysis={bool(oa_dict)}.",
        }],
    }


def _node_inspect_authenticity(state: AssessmentAgentState) -> Dict[str, Any]:
    res = DocumentAuthenticityInspector.inspect_documents(
        documents=state.get("documents", []),
        pages_by_doc=state.get("pages_by_doc", {}),
        extractions_by_doc=state.get("extractions_by_doc", {}),
        official_verifs_by_doc=state.get("official_verifs_by_doc", {}),
    )
    return {
        "inventory": res["inventory"],
        "authenticity_findings": res["authenticity_findings"],
        "registration_verification_status": res["registration_verification_status"],
        "tool_execution_log": state.get("tool_execution_log", []) + [{
            "step": "2. inspect_authenticity",
            "status": "SUCCESS",
            "summary": f"Inspected {len(res['inventory'])} document(s); {len(res['authenticity_findings'])} authenticity/completeness findings.",
        }],
    }


def _node_check_consistency(state: AssessmentAgentState) -> Dict[str, Any]:
    res = CrossDocumentConsistencyChecker.check_property_consistency(
        property_info=state.get("property_info", {}),
        inventory=state.get("inventory", []),
        ownership_analysis=state.get("ownership_analysis"),
    )
    return {
        "consistency_findings": res["consistency_findings"],
        "missing_documents": res["missing_documents"],
        "consistency_results": res["consistency_results"],
        "unresolved_discrepancies": res["unresolved_discrepancies"],
        "tool_execution_log": state.get("tool_execution_log", []) + [{
            "step": "3. check_consistency",
            "status": "SUCCESS",
            "summary": f"Cross-checked records; {len(res['consistency_findings'])} consistency/missing-doc findings.",
        }],
    }


def _node_synthesize_report(state: AssessmentAgentState) -> Dict[str, Any]:
    prop_info = state.get("property_info", {})
    docs = state.get("documents", [])
    inventory = state.get("inventory", [])
    auth_findings = state.get("authenticity_findings", [])
    cons_findings = state.get("consistency_findings", [])
    missing_docs = state.get("missing_documents", [])
    cons_results = state.get("consistency_results", [])
    reg_status = state.get("registration_verification_status", CATEGORY_OFFICIAL_VERIFICATION_PENDING)
    oa = state.get("ownership_analysis") or {}
    exts_by_doc = state.get("extractions_by_doc", {})
    pages_by_doc = state.get("pages_by_doc", {})

    total_exts = sum(len(v) for v in exts_by_doc.values())
    readable_pages = sum(
        1 for pgs in pages_by_doc.values() for p in pgs
        if len((p.get("extracted_text") or "").strip()) >= 20
    )

    all_findings: List[Dict[str, Any]] = auth_findings + cons_findings

    # Determine categories (never use PASS or FAIL)
    categories: List[str] = []
    if not docs or (total_exts == 0 and readable_pages == 0):
        categories = [CATEGORY_UNABLE_TO_ASSESS]
        primary_category = CATEGORY_UNABLE_TO_ASSESS
        if not all_findings:
            all_findings.append(make_finding(
                finding="Insufficient Document Evidence to Assess Property",
                risk_category=CATEGORY_UNABLE_TO_ASSESS,
                document_name="Property Portfolio",
                page_number=None,
                extracted_details=f"Uploaded documents: {len(docs)}, Extracted fields: {total_exts}, Readable pages: {readable_pages}",
                conflicting_record="N/A",
                verified_legal_provision="N/A",
                reason_for_concern="No readable property documents or extracted legal data are available to evaluate.",
                verification_required="Upload Sale Deed, Parent Deed, Patta, and EC and run OCR/Extraction.",
                severity="HIGH",
            ))
    else:
        finding_cats = {f["risk_category"] for f in all_findings}
        if CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN in finding_cats:
            categories.append(CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN)
        if CATEGORY_POTENTIAL_LEGAL_RISK in finding_cats:
            categories.append(CATEGORY_POTENTIAL_LEGAL_RISK)
        if CATEGORY_DOCUMENTATION_INCOMPLETE in finding_cats or missing_docs:
            categories.append(CATEGORY_DOCUMENTATION_INCOMPLETE)
        if reg_status != "OFFICIALLY VERIFIED (ALL SUPPLIED DOCUMENTS)":
            if CATEGORY_OFFICIAL_VERIFICATION_PENDING not in categories:
                categories.append(CATEGORY_OFFICIAL_VERIFICATION_PENDING)
        if (
            CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN not in finding_cats
            and CATEGORY_POTENTIAL_LEGAL_RISK not in finding_cats
        ):
            categories.append(CATEGORY_DOCUMENTS_CONSISTENT)

        # Select primary headline category
        priority = (
            CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
            CATEGORY_POTENTIAL_LEGAL_RISK,
            CATEGORY_DOCUMENTATION_INCOMPLETE,
            CATEGORY_OFFICIAL_VERIFICATION_PENDING,
            CATEGORY_DOCUMENTS_CONSISTENT,
        )
        primary_category = next((c for c in priority if c in categories), CATEGORY_DOCUMENTS_CONSISTENT)

    forgery_indicators = [f for f in all_findings if f["risk_category"] == CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN]
    unresolved_discrepancies = [f for f in all_findings if f["risk_category"] == CATEGORY_POTENTIAL_LEGAL_RISK]

    next_steps = [
        "Engage a qualified Tamil Nadu property advocate to examine original title deeds before paying any balance consideration.",
    ]
    if reg_status != "OFFICIALLY VERIFIED (ALL SUPPLIED DOCUMENTS)":
        next_steps.append("Verify every registered deed directly at the concerned Sub-Registrar Office / TNREGINET (obtain certified copies & latest Form 15 EC).")
    if missing_docs:
        next_steps.append(f"Obtain missing documents before proceeding: {', '.join(missing_docs)}.")
    if forgery_indicators:
        next_steps.append("Inspect original physical documents (stamps, SRO endorsements, signatures, and trailing pages) for flagged authenticity indicators.")
    if unresolved_discrepancies:
        next_steps.append("Resolve cross-document discrepancies (owner/Patta mismatch, survey/subdivision or extent variance, or overlapping transfers) through A-Register/FMB and parent deeds.")

    risk_summary = (
        f"Primary Assessment: **{primary_category}** | Categories: {', '.join(categories)}. "
        f"Evaluated {len(inventory)} document(s): {len(forgery_indicators)} potential authenticity indicator(s), "
        f"{len(unresolved_discrepancies)} unresolved legal discrepancy/risk item(s), "
        f"{len(missing_docs)} missing document item(s). Official verification status: {reg_status}. "
        "Note: This preliminary AI analysis does NOT certify clear title or replace legal counsel."
    )

    ownership_findings = {
        "analysis_status": oa.get("analysis_status") or "NOT_RUN",
        "summary": oa.get("summary") or "Ownership chain analysis not yet executed.",
        "chronology_events_count": len(oa.get("chronology") or []),
        "missing_links": oa.get("missing_links") or [],
        "conflicts": oa.get("conflicts") or [],
    }

    report_json = {
        "property_info": prop_info,
        "primary_category": primary_category,
        "assessment_categories": categories,
        "1_property_document_inventory": inventory,
        "2_ownership_chain_findings": ownership_findings,
        "3_registration_verification_status": reg_status,
        "4_document_consistency_results": cons_results,
        "5_missing_legal_documents": missing_docs,
        "6_potential_forgery_indicators": forgery_indicators,
        "7_unresolved_discrepancies": unresolved_discrepancies,
        "8_official_verification_status": reg_status,
        "9_risk_summary": risk_summary,
        "10_recommended_next_steps": next_steps,
        "evidence_based_findings": all_findings,
        "legal_safeguards": ASSESSMENT_SAFEGUARDS,
    }

    md_lines = [
        f"# Property Legal Validity & Document Authenticity Assessment Report",
        f"**Property:** {prop_info.get('property_name')} (Survey: {prop_info.get('survey_number') or 'N/A'}, District: {prop_info.get('district') or 'N/A'})",
        f"**Primary Category:** `{primary_category}`",
        f"**Applicable Categories:** {', '.join(f'`{c}`' for c in categories)}",
        f"**Human Review Status:** `AI_ASSESSMENT_PENDING_COUNSEL_REVIEW`",
        "",
        "## 1. Property Document Inventory",
    ]
    for inv in inventory:
        md_lines.append(
            f"- **{inv['document_name']}** ({inv['document_category']}) — Pages: {inv['page_count']} | "
            f"Doc No: {inv.get('document_number') or 'N/A'} | SRO: {inv.get('registration_office') or 'N/A'} | "
            f"Official Verification: `{inv['registration_verification_status']}`"
        )
    if not inventory:
        md_lines.append("- No documents uploaded.")

    md_lines += [
        "",
        "## 2. Ownership Chain Findings",
        f"- Status: `{ownership_findings['analysis_status']}` | Events: {ownership_findings['chronology_events_count']}",
        f"- Summary: {ownership_findings['summary']}",
        "",
        "## 3. Registration Verification Status",
        f"- **{reg_status}**",
        "",
        "## 4. Document Consistency Results",
    ]
    for cc in cons_results:
        md_lines.append(f"- **{cc['check']}**: `{cc['status']}`")

    md_lines += ["", "## 5. Missing Legal Documents"]
    if missing_docs:
        for m in missing_docs:
            md_lines.append(f"- {m}")
    else:
        md_lines.append("- None identified in baseline checklist.")

    md_lines += ["", "## 6. Potential Forgery / Authenticity Indicators"]
    if forgery_indicators:
        for fi in forgery_indicators:
            md_lines.append(f"- **{fi['finding']}** ({fi['document_name']}, Page {fi['page_number']}): {fi['reason_for_concern']}")
    else:
        md_lines.append("- No automated authenticity alteration cues flagged (independent SRO verification still required).")

    md_lines += ["", "## 7. Unresolved Discrepancies"]
    if unresolved_discrepancies:
        for ud in unresolved_discrepancies:
            md_lines.append(f"- **{ud['finding']}** ({ud['document_name']}, Page {ud['page_number']}): {ud['reason_for_concern']}")
    else:
        md_lines.append("- None detected across supplied documents.")

    md_lines += [
        "",
        "## 8. Official Verification Status",
        f"- `{reg_status}`",
        "",
        "## 9. Risk Summary",
        risk_summary,
        "",
        "## 10. Recommended Next Steps (Property Lawyer / Registration Authority)",
    ]
    for ns in next_steps:
        md_lines.append(f"- {ns}")

    md_lines += ["", "## Non-Negotiable Legal Safeguards"]
    for sg in ASSESSMENT_SAFEGUARDS:
        md_lines.append(f"- {sg}")

    return {
        "assessment_categories": categories,
        "primary_category": primary_category,
        "all_findings": all_findings,
        "report_json": report_json,
        "report_markdown": "\n".join(md_lines),
        "tool_execution_log": state.get("tool_execution_log", []) + [{
            "step": "4. synthesize_report",
            "status": "SUCCESS",
            "summary": f"Synthesized assessment: primary={primary_category}, findings={len(all_findings)}.",
        }],
    }


def build_property_assessment_agent():
    """Compile LangGraph StateGraph for Property Legal Validity & Document Authenticity Assessment."""
    workflow = StateGraph(AssessmentAgentState)
    workflow.add_node("load_bundle", _node_load_bundle)
    workflow.add_node("inspect_authenticity", _node_inspect_authenticity)
    workflow.add_node("check_consistency", _node_check_consistency)
    workflow.add_node("synthesize_report", _node_synthesize_report)

    workflow.set_entry_point("load_bundle")
    workflow.add_edge("load_bundle", "inspect_authenticity")
    workflow.add_edge("inspect_authenticity", "check_consistency")
    workflow.add_edge("check_consistency", "synthesize_report")
    workflow.add_edge("synthesize_report", END)
    return workflow.compile()


class PropertyAssessmentAgent:
    """Facade executing the compiled Property Validity & Authenticity LangGraph agent."""

    _compiled = None

    @classmethod
    def get_graph(cls):
        if cls._compiled is None:
            cls._compiled = build_property_assessment_agent()
        return cls._compiled

    @classmethod
    def run(cls, property_id: int) -> Dict[str, Any]:
        logger.info(f"Executing PropertyAssessmentAgent for property_id={property_id}...")
        initial_state: AssessmentAgentState = {
            "property_id": property_id,
            "property_info": {},
            "documents": [],
            "pages_by_doc": {},
            "extractions_by_doc": {},
            "official_verifs_by_doc": {},
            "ownership_analysis": {},
            "inventory": [],
            "authenticity_findings": [],
            "consistency_findings": [],
            "missing_documents": [],
            "consistency_results": [],
            "unresolved_discrepancies": [],
            "registration_verification_status": CATEGORY_OFFICIAL_VERIFICATION_PENDING,
            "assessment_categories": [],
            "primary_category": "",
            "all_findings": [],
            "report_json": {},
            "report_markdown": "",
            "tool_execution_log": [],
        }
        return cls.get_graph().invoke(initial_state)
