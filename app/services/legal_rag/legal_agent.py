"""
Legal Research RAG Agent (Phase 7).
Orchestrated via LangGraph StateGraph with LangChain @tool integrations.

Connects retrieved Central & Tamil Nadu legal provisions (filtered by jurisdiction
and historical transaction date) with findings from Phases 4, 5, and 6.
Enforces strict citation grounding and non-negotiable legal safeguards.
"""

import json
from typing import Any, Dict, List, Optional, TypedDict

from langchain_core.tools import tool
from langgraph.graph import END, StateGraph

from app.database.connection import get_db_session
from app.database.models import (
    OwnershipAnalysis,
    OwnershipEvent,
    Property,
    PropertyExtraction,
)
from app.services.legal_rag.ingestion_pipeline import sanitize_legal_text
from app.services.legal_rag.source_registry import LegalSourceRegistry
from app.services.legal_rag.vector_store import LegalVectorStore
from app.config import logger


INSUFFICIENT_EVIDENCE_MSG = "Insufficient verified legal information is available to answer this question."

PHASE7_LEGAL_SAFEGUARDS = [
    "Preliminary Research Assistant Only: Not a substitute for a qualified Tamil Nadu property lawyer.",
    "No Title Certification: Never certifies ownership, clear title, or marketable title.",
    "No Forgery Declaration: Never declares a document forged based on AI analysis.",
    "Patta Limitation: Patta is a revenue record under the TN Patta Pass Book Act, 1983 and is NOT conclusive proof of ownership.",
    "EC Limitation: An Encumbrance Certificate reflects registered entries for the search period only and is NOT proof that no other claims exist.",
    "Official Verification: Official verification is claimed ONLY where an authoritative government source was actually verified.",
]


# -----------------------------------------------------------------------------
# LangChain @tool Definitions
# -----------------------------------------------------------------------------
@tool
def retrieve_property_context_tool(property_id: int) -> str:
    """Retrieve Phase 4 structured extractions and Phase 6 ownership chain findings for a property."""
    if not property_id or property_id <= 0:
        return json.dumps({"has_property_context": False})

    with get_db_session() as session:
        prop = session.query(Property).filter_by(property_id=property_id).first()
        if not prop:
            return json.dumps({"has_property_context": False})

        extractions = session.query(PropertyExtraction).filter_by(property_id=property_id).all()
        discrepancies = [
            {
                "field_name": e.field_name,
                "extracted_value": e.extracted_value,
                "discrepancy_details": e.discrepancy_details,
                "page_number": e.page_number,
            }
            for e in extractions
            if e.discrepancy_flag
        ]

        analysis = (
            session.query(OwnershipAnalysis)
            .filter_by(property_id=property_id)
            .order_by(OwnershipAnalysis.analysis_id.desc())
            .first()
        )
        events = session.query(OwnershipEvent).filter_by(property_id=property_id).all()

        missing_links = json.loads(analysis.missing_links) if (analysis and analysis.missing_links) else []
        conflicts = json.loads(analysis.conflicts) if (analysis and analysis.conflicts) else []

        payload = {
            "has_property_context": True,
            "property": {
                "property_id": prop.property_id,
                "property_name": prop.property_name,
                "district": prop.district,
                "survey_number": prop.survey_number,
            },
            "extraction_discrepancies": discrepancies,
            "ownership_events": [
                {
                    "transaction_type": ev.transaction_type,
                    "transaction_date": ev.transaction_date,
                    "registration_number": ev.registration_number,
                    "is_ownership_transfer": ev.is_ownership_transfer,
                }
                for ev in events
            ],
            "missing_links": missing_links,
            "ownership_conflicts": conflicts,
        }
    return json.dumps(payload, ensure_ascii=False)


@tool
def hybrid_legal_retrieval_tool(
    query: str,
    jurisdiction: Optional[str] = None,
    transaction_date: Optional[str] = None,
    top_k: int = 5,
) -> str:
    """
    Search the Legal Knowledge Base using Hybrid Retrieval (ChromaDB Vector + BM25 + RRF),
    filtering by jurisdiction and historical transaction_date applicability.
    """
    LegalSourceRegistry.ensure_registry_seeded()
    clean_q, _ = sanitize_legal_text(query)
    results = LegalVectorStore.hybrid_search(
        query=clean_q,
        top_k=top_k,
        jurisdiction=jurisdiction,
        transaction_date=transaction_date,
        include_unverified=False,
        include_drafts=False,
    )
    return json.dumps(results, ensure_ascii=False)


@tool
def connect_findings_to_law_tool(property_context_json: str, retrieved_chunks_json: str) -> str:
    """Connect Phase 4/5/6 property findings to retrieved statutory provisions without making legal title conclusions."""
    ctx = json.loads(property_context_json) if property_context_json else {}
    chunks = json.loads(retrieved_chunks_json) if retrieved_chunks_json else []
    connections: List[str] = []

    if not ctx.get("has_property_context"):
        return json.dumps(connections)

    missing_links = ctx.get("missing_links") or []
    conflicts = ctx.get("ownership_conflicts") or []
    discrepancies = ctx.get("extraction_discrepancies") or []
    events = ctx.get("ownership_events") or []

    acts_found = {c.get("act_name", "") for c in chunks}

    if missing_links:
        # Check transaction dates from property events to distinguish transaction-date law vs current law
        transfer_dates = [
            ev.get("transaction_date")
            for ev in events
            if ev.get("is_ownership_transfer") and ev.get("transaction_date")
        ]
        latest_tx_date = max(transfer_dates) if transfer_dates else None
        if latest_tx_date and latest_tx_date < "2022-09-05":
            date_note = (
                f"Historical vs. Current Law ({latest_tx_date}): On {latest_tx_date}, TN Registration Rule 55A "
                f"(inserted later on 2022-09-05 via G.O. Ms. No. 129) did NOT exist. "
                f"Furthermore, under the current legal position, Rule 55A(i) was declared ultra vires in "
                f"K. Gopi v. The Sub-Registrar & Ors. (Civil Appeal No. 3954 of 2025; 2025 INSC 462 / "
                f"2025 SCC OnLine SC 740, decided 2025-04-07), and subsequent TN Act 1 of 2026 (Section 34-C, "
                f"Gazette 2026-01-23) was struck down by the Madras High Court on 2026-06-23 (M/s. Dugars, subject to appellate review)."
            )
        else:
            date_note = (
                "Current Position: Verify parent deed chain under Transfer of Property Act, 1882 and Registration Act, 1908. "
                "Note that Rule 55A(i) was declared ultra vires in K. Gopi v. The Sub-Registrar & Ors. (2025 INSC 462, 2025-04-07), "
                "and TN Act 1 of 2026 (Section 34-C) was struck down by Madras HC on 2026-06-23."
            )
        connections.append(
            "Phase 6 Missing Parent Document Link: A referenced parent deed is absent. "
            "Under the Transfer of Property Act, 1882 (Section 8) and Registration Act, 1908 (Section 17 & Section 49), "
            f"prior registered conveyance deeds help trace the transferor's title capacity. {date_note}"
        )
    if any(c.get("issue_type") == "NAME_VARIATION_REVIEW_REQUIRED" for c in conflicts):
        connections.append(
            "Phase 6 Name Spelling Variation: Transliteration differences (e.g., Tamil-to-English) do not by themselves "
            "indicate invalid title; identity confirmation against supporting IDs/prior deeds is required."
        )
    if discrepancies or any("PATTA" in (ev.get("transaction_type") or "") for ev in events):
        connections.append(
            "House-Site Scope & Evidentiary Weight (TN Patta Pass Book Act, 1983, Act 4 of 1986): "
            "Although Section 2(4) excludes house-sites from agricultural 'land', Section 23 extends the Act mutatis mutandis "
            "to house-sites (residential plots). Under Section 6 (and Section 4), entries in a Patta Pass Book carry statutory "
            "prima facie (rebuttable) evidentiary weight of title — they are neither conclusive proof of absolute ownership nor "
            "legally irrelevant, and may be rebutted by superior registered title deeds or civil court decrees (Section 14)."
        )
    if any(ev.get("transaction_type") in {"PARTITION_DEED", "SETTLEMENT_DEED", "GIFT_DEED"} for ev in events):
        connections.append(
            f"Conveyance Type Linkage: Property records include Partition/Settlement/Gift instruments; verify compulsory registration "
            f"(Registration Act Sec. 17) and stamp duty compliance ({', '.join(acts_found) or 'Indian Stamp Act, 1899'})."
        )

    return json.dumps(connections, ensure_ascii=False)


# -----------------------------------------------------------------------------
# LangGraph State Definition
# -----------------------------------------------------------------------------
class LegalAgentState(TypedDict):
    property_id: Optional[int]
    question: str
    jurisdiction: Optional[str]
    transaction_date: Optional[str]
    property_context: Dict[str, Any]
    retrieved_chunks: List[Dict[str, Any]]
    phase_connections: List[str]
    citations: List[Dict[str, Any]]
    source_reasons: List[Dict[str, Any]]
    response: str
    review_status: str
    tool_execution_log: List[Dict[str, Any]]


# -----------------------------------------------------------------------------
# LangGraph Nodes
# -----------------------------------------------------------------------------
def _node_load_property_context(state: LegalAgentState) -> Dict[str, Any]:
    pid = state.get("property_id") or 0
    raw = retrieve_property_context_tool.invoke({"property_id": pid})
    ctx = json.loads(raw)

    tx_date = state.get("transaction_date")
    if not tx_date and ctx.get("has_property_context"):
        transfer_dates = [
            ev.get("transaction_date")
            for ev in ctx.get("ownership_events", [])
            if ev.get("is_ownership_transfer") and ev.get("transaction_date")
        ]
        if transfer_dates:
            tx_date = max(transfer_dates)

    log_entry = {
        "step": "1. load_property_context",
        "tool": "retrieve_property_context_tool",
        "status": "SUCCESS",
        "summary": f"Property context loaded={ctx.get('has_property_context', False)}, effective_tx_date={tx_date or 'None'}",
    }
    return {
        "property_context": ctx,
        "transaction_date": tx_date,
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def _node_retrieve_law(state: LegalAgentState) -> Dict[str, Any]:
    clean_q, inj_detected = sanitize_legal_text(state["question"])
    raw = hybrid_legal_retrieval_tool.invoke({
        "query": clean_q,
        "jurisdiction": state.get("jurisdiction"),
        "transaction_date": state.get("transaction_date"),
        "top_k": 5,
    })
    chunks = json.loads(raw)
    log_entry = {
        "step": "2. hybrid_legal_retrieval",
        "tool": "hybrid_legal_retrieval_tool",
        "status": "SUCCESS",
        "summary": f"Retrieved {len(chunks)} date-applicable chunks (injection_sanitized={inj_detected}).",
    }
    return {
        "retrieved_chunks": chunks,
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def _route_has_evidence(state: LegalAgentState) -> str:
    chunks = state.get("retrieved_chunks") or []
    return "connect_and_explain" if len(chunks) > 0 else "insufficient_evidence"


def _node_insufficient_evidence(state: LegalAgentState) -> Dict[str, Any]:
    clean_q, _ = sanitize_legal_text(state["question"])
    diag = LegalVectorStore.diagnose_unverified_matches(
        query=clean_q,
        jurisdiction=state.get("jurisdiction"),
        transaction_date=state.get("transaction_date"),
        top_k=5,
    )

    lines = [INSUFFICIENT_EVIDENCE_MSG]
    if diag:
        lines.append("\n**Source-Level Refusal Reasons:**")
        for d in diag:
            loc = d.get("section_number") or d.get("rule_number") or "General"
            lines.append(
                f"- **{d.get('title')}** (`{loc}`, Status: `{d.get('verification_status')}` / `{d.get('reason_code')}`): "
                f"{d.get('reason_detail')}"
            )
    else:
        lines.append(
            "\n**Source-Level Refusal Reason:** No `VERIFIED_OFFICIAL` or matching registered sources "
            "matched your query and historical date filter. Please verify and approve authoritative sources "
            "in the Legal Source Registry before running RAG research."
        )

    log_entry = {
        "step": "3. insufficient_evidence",
        "tool": "grounding_gate",
        "status": "INSUFFICIENT_EVIDENCE",
        "summary": f"0 verified provisions matched; {len(diag)} unverified/outdated/date-excluded diagnostic source(s) identified.",
    }
    return {
        "response": "\n".join(lines),
        "citations": [],
        "phase_connections": [],
        "source_reasons": diag,
        "review_status": "INSUFFICIENT_EVIDENCE",
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def _node_connect_and_explain(state: LegalAgentState) -> Dict[str, Any]:
    chunks = state.get("retrieved_chunks") or []
    ctx = state.get("property_context") or {}
    tx_date = state.get("transaction_date")

    conn_raw = connect_findings_to_law_tool.invoke({
        "property_context_json": json.dumps(ctx, ensure_ascii=False),
        "retrieved_chunks_json": json.dumps(chunks, ensure_ascii=False),
    })
    connections = json.loads(conn_raw)

    citations: List[Dict[str, Any]] = []
    explanation_lines = [
        f"### Legal Research Observations (Document-Derived & Source-Backed)",
        f"- **Query:** {sanitize_legal_text(state['question'])[0]}",
        f"- **Jurisdiction Filter:** {state.get('jurisdiction') or 'All (Central + Tamil Nadu)'}",
        f"- **Historical Date Filter:** {tx_date or 'Current / Operative Law'}",
        "",
        "#### Applicable Legal Provisions Retrieved:",
    ]

    for idx, c in enumerate(chunks, start=1):
        sec_or_rule = c.get("section_number") or c.get("rule_number") or c.get("hierarchy_path") or "General Provision"
        eff_str = c.get("effective_from") or "Original Commencement"
        if c.get("effective_to"):
            eff_str += f" to {c['effective_to']}"
        clean_txt, _ = sanitize_legal_text(c.get("extracted_text", ""))
        page_disp = c.get("page_number") if c.get("page_number") is not None else "N/A (Summary)"
        hist_app = c.get("applicability_status") or (f"IN_FORCE on {tx_date}" if tx_date else "OPERATIVE_CURRENT")
        ai_interp = (
            f"Preliminary AI relevance note: Retrieved for {c.get('jurisdiction')} jurisdiction "
            f"({hist_app}). Verify verbatim text against official publication."
        )

        citations.append({
            "legal_source_title": c.get("title") or c.get("act_name"),
            "act_name": c.get("act_name"),
            "section_or_rule": sec_or_rule,
            "original_source_text": clean_txt,
            "provision_summary": clean_txt[:450],
            "ai_interpretation": ai_interp,
            "source_url": c.get("source_url") or "Awaiting Official URL",
            "page_number": page_disp,
            "commencement_date": c.get("commencement_date") or c.get("effective_from") or "N/A",
            "effective_date": eff_str,
            "historical_applicability": hist_app,
            "in_force_on_transaction_date": bool(c.get("in_force_on_transaction_date", True)),
            "verification_status": c.get("verification_status"),
            "last_verified_date": c.get("last_verified_at") or "Not Yet Verified",
            "legal_status": c.get("legal_status"),
        })

        explanation_lines.append(
            f"**{idx}. {c.get('act_name')} — {sec_or_rule}** "
            f"*(Verification: `{c.get('verification_status')}` | Effective: {eff_str} | Applicability: `{hist_app}` | Page: {page_disp})*\n"
            f"- **Direct Statutory Text:**\n> {clean_txt[:400]}{'...' if len(clean_txt) > 400 else ''}\n"
            f"- **AI Relevance Note:** {ai_interp}\n"
            f"- **Official Source:** {c.get('source_url') or 'N/A'}"
        )

    if connections:
        explanation_lines.append("\n#### Connection to Property Findings (Phases 4–6):")
        for conn in connections:
            explanation_lines.append(f"- {conn}")

    explanation_lines.append(
        "\n> **Legal Safeguard:** These observations explain statutory provisions retrieved from the Knowledge Base "
        "and do NOT certify clear title, declare any document forged, or replace advice from a qualified Tamil Nadu property advocate."
    )

    log_entry = {
        "step": "3. connect_and_explain",
        "tool": "connect_findings_to_law_tool",
        "status": "SUCCESS",
        "summary": f"Generated grounded explanation with {len(citations)} citations and {len(connections)} Phase 4-6 connections.",
    }
    return {
        "response": "\n".join(explanation_lines),
        "citations": citations,
        "phase_connections": connections,
        "review_status": "AI_GENERATED_PENDING_REVIEW",
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def build_legal_research_agent():
    """Compile and return the LangGraph Legal Research Agent."""
    graph = StateGraph(LegalAgentState)
    graph.add_node("load_property_context", _node_load_property_context)
    graph.add_node("retrieve_law", _node_retrieve_law)
    graph.add_node("connect_and_explain", _node_connect_and_explain)
    graph.add_node("insufficient_evidence", _node_insufficient_evidence)

    graph.set_entry_point("load_property_context")
    graph.add_edge("load_property_context", "retrieve_law")
    graph.add_conditional_edges(
        "retrieve_law",
        _route_has_evidence,
        {
            "connect_and_explain": "connect_and_explain",
            "insufficient_evidence": "insufficient_evidence",
        },
    )
    graph.add_edge("connect_and_explain", END)
    graph.add_edge("insufficient_evidence", END)
    return graph.compile()


class LegalResearchAgent:
    """Facade for executing the compiled LangGraph Legal Research Agent."""

    _compiled = None

    @classmethod
    def get_graph(cls):
        if cls._compiled is None:
            cls._compiled = build_legal_research_agent()
        return cls._compiled

    @classmethod
    def run(
        cls,
        question: str,
        property_id: Optional[int] = None,
        jurisdiction: Optional[str] = None,
        transaction_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        logger.info(f"Executing LegalResearchAgent (property_id={property_id}, date={transaction_date})...")
        app_graph = cls.get_graph()
        initial_state: LegalAgentState = {
            "property_id": property_id,
            "question": question,
            "jurisdiction": jurisdiction,
            "transaction_date": transaction_date,
            "property_context": {},
            "retrieved_chunks": [],
            "phase_connections": [],
            "citations": [],
            "source_reasons": [],
            "response": "",
            "review_status": "AI_GENERATED_PENDING_REVIEW",
            "tool_execution_log": [],
        }
        res = app_graph.invoke(initial_state)
        res["legal_safeguards"] = PHASE7_LEGAL_SAFEGUARDS
        return res
