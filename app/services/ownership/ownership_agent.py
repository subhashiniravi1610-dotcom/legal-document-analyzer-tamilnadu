"""
Ownership Chain Analysis Agent (Phase 6).
Orchestrated via LangGraph StateGraph with LangChain @tool integrations.

Agent Name: Ownership Chain Analysis Agent
Workflow:
1. Retrieve structured property profile & uploaded documents
2. Extract ownership events from Phase 4 extractions & Phase 2/3 text
3. Establish chronological order & link parent document references
4. Run deterministic validation rules (missing links, transitions, name variations, conflicts)
5. Build NetworkX ownership relationship graph
6. Generate document-derived observations with strict legal safeguards
7. Route to human review when gaps, conflicts, or name variations are detected
"""

import json
from typing import Any, Dict, List, Optional, TypedDict

from langchain_core.tools import tool
from langgraph.graph import StateGraph, END

from app.database.connection import get_db_session
from app.database.models import Property, Document, PropertyExtraction
from app.services.ownership.event_extractor import OwnershipEventExtractor
from app.services.ownership.chronology_validator import OwnershipChronologyValidator
from app.services.ownership.graph_builder import OwnershipGraphBuilder
from app.config import logger


LEGAL_SAFEGUARDS = [
    "Document-Derived Only: Observations reflect only the uploaded documents and do NOT certify clear or marketable title.",
    "Patta / Revenue Records: Patta, Chitta, Adangal, and A-Register are revenue records and are NOT conclusive proof of legal title.",
    "Encumbrance Certificate (EC): An EC reflects registered entries indexed for the search period only and does NOT guarantee absence of unregistered claims, court attachments, or equitable mortgages.",
    "Wills & Succession: A Will does not establish completed ownership transfer without supporting death, probate/letters of administration (where applicable), and mutation records.",
    "Name Variations: Tamil-to-English transliteration variations are flagged for human review and are never automatically merged.",
    "Ownership Shares: Joint ownership shares are never assumed equal unless explicitly stated in the instrument.",
]


# -----------------------------------------------------------------------------
# LangChain @tool Definitions
# -----------------------------------------------------------------------------
@tool
def retrieve_property_profile_tool(property_id: int) -> str:
    """Retrieve property profile metadata and uploaded document inventory for a given property_id."""
    with get_db_session() as session:
        prop = session.query(Property).filter_by(property_id=property_id).first()
        if not prop:
            return json.dumps({"error": f"Property {property_id} not found."})

        docs = session.query(Document).filter_by(property_id=property_id).all()
        ext_count = (
            session.query(PropertyExtraction)
            .filter_by(property_id=property_id)
            .count()
        )
        payload = {
            "property": {
                "property_id": prop.property_id,
                "property_reference": prop.property_reference,
                "property_name": prop.property_name,
                "district": prop.district,
                "taluk": prop.taluk,
                "village": prop.village,
                "survey_number": prop.survey_number,
                "subdivision_number": prop.subdivision_number,
                "patta_number": prop.patta_number,
                "owner_name": prop.owner_name,
            },
            "documents": [
                {
                    "document_id": d.document_id,
                    "original_filename": d.original_filename,
                    "document_category": d.document_category,
                }
                for d in docs
            ],
            "phase4_extraction_count": ext_count,
        }
    return json.dumps(payload, ensure_ascii=False)


@tool
def retrieve_ownership_events_tool(property_id: int) -> str:
    """Extract structured ownership events and party relationships from all uploaded documents of a property."""
    events = OwnershipEventExtractor.extract_events_for_property(property_id)
    return json.dumps(events, ensure_ascii=False)


@tool
def build_chronology_and_validate_tool(events_json: str, property_json: str) -> str:
    """Sort ownership events chronologically, link parent document references, and run deterministic validation checks."""
    events = json.loads(events_json)
    prop_info = json.loads(property_json) if property_json else {}
    result = OwnershipChronologyValidator.analyze_chronology_and_validate(events, prop_info)
    return json.dumps(result, ensure_ascii=False)


@tool
def build_ownership_graph_tool(
    events_json: str,
    parent_links_json: str,
    missing_links_json: str,
    property_json: str,
) -> str:
    """Construct a NetworkX ownership relationship graph connecting parties, parcels, documents, and missing parent links."""
    events = json.loads(events_json)
    parent_links = json.loads(parent_links_json)
    missing_links = json.loads(missing_links_json)
    prop_info = json.loads(property_json) if property_json else {}
    graph_data = OwnershipGraphBuilder.build_graph(events, parent_links, missing_links, prop_info)
    return json.dumps(graph_data, ensure_ascii=False)


# -----------------------------------------------------------------------------
# LangGraph State Definition
# -----------------------------------------------------------------------------
class OwnershipAgentState(TypedDict):
    property_id: int
    property_info: Dict[str, Any]
    documents: List[Dict[str, Any]]
    phase4_extraction_count: int
    events: List[Dict[str, Any]]
    chronology: List[Dict[str, Any]]
    parent_links: List[Dict[str, Any]]
    missing_links: List[Dict[str, Any]]
    conflicts: List[Dict[str, Any]]
    validation_issues: List[Dict[str, Any]]
    name_variations: List[Dict[str, Any]]
    record_classification: Dict[str, Any]
    graph_data: Dict[str, Any]
    observations: List[str]
    evidence_references: List[Dict[str, Any]]
    human_review_required: bool
    analysis_status: str
    tool_execution_log: List[Dict[str, Any]]


# -----------------------------------------------------------------------------
# LangGraph Nodes
# -----------------------------------------------------------------------------
def _node_retrieve_context(state: OwnershipAgentState) -> Dict[str, Any]:
    raw = retrieve_property_profile_tool.invoke({"property_id": state["property_id"]})
    data = json.loads(raw)
    log_entry = {
        "step": "1. retrieve_context",
        "tool": "retrieve_property_profile_tool",
        "status": "ERROR" if "error" in data else "SUCCESS",
        "summary": data.get("error") or f"Loaded {len(data.get('documents', []))} documents and {data.get('phase4_extraction_count', 0)} Phase 4 extractions.",
    }
    return {
        "property_info": data.get("property", {}),
        "documents": data.get("documents", []),
        "phase4_extraction_count": data.get("phase4_extraction_count", 0),
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def _node_extract_events(state: OwnershipAgentState) -> Dict[str, Any]:
    raw = retrieve_ownership_events_tool.invoke({"property_id": state["property_id"]})
    events = json.loads(raw)
    log_entry = {
        "step": "2. extract_events",
        "tool": "retrieve_ownership_events_tool",
        "status": "SUCCESS",
        "summary": f"Extracted {len(events)} ownership/supporting document events.",
    }
    return {
        "events": events,
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def _node_analyze_chronology_and_validate(state: OwnershipAgentState) -> Dict[str, Any]:
    raw = build_chronology_and_validate_tool.invoke({
        "events_json": json.dumps(state.get("events", []), ensure_ascii=False),
        "property_json": json.dumps(state.get("property_info", {}), ensure_ascii=False),
    })
    res = json.loads(raw)
    log_entry = {
        "step": "3. analyze_chronology_and_validate",
        "tool": "build_chronology_and_validate_tool",
        "status": "SUCCESS",
        "summary": (
            f"Sorted {len(res.get('chronology', []))} events | "
            f"Parent links: {len(res.get('parent_links', []))} | "
            f"Missing links: {len(res.get('missing_links', []))} | "
            f"Conflicts: {len(res.get('conflicts', []))} | "
            f"Name variations: {len(res.get('name_variations', []))}"
        ),
    }
    return {
        "chronology": res.get("chronology", []),
        "parent_links": res.get("parent_links", []),
        "missing_links": res.get("missing_links", []),
        "conflicts": res.get("conflicts", []),
        "validation_issues": res.get("validation_issues", []),
        "name_variations": res.get("name_variations", []),
        "record_classification": res.get("record_classification", {}),
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def _node_construct_graph(state: OwnershipAgentState) -> Dict[str, Any]:
    raw = build_ownership_graph_tool.invoke({
        "events_json": json.dumps(state.get("chronology", []), ensure_ascii=False),
        "parent_links_json": json.dumps(state.get("parent_links", []), ensure_ascii=False),
        "missing_links_json": json.dumps(state.get("missing_links", []), ensure_ascii=False),
        "property_json": json.dumps(state.get("property_info", {}), ensure_ascii=False),
    })
    graph_data = json.loads(raw)
    stats = graph_data.get("stats", {})
    log_entry = {
        "step": "4. construct_graph",
        "tool": "build_ownership_graph_tool",
        "status": "SUCCESS",
        "summary": f"Built NetworkX graph with {stats.get('total_nodes', 0)} nodes and {stats.get('total_edges', 0)} edges.",
    }
    return {
        "graph_data": graph_data,
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def _node_synthesize_observations(state: OwnershipAgentState) -> Dict[str, Any]:
    chronology = state.get("chronology", [])
    parent_links = state.get("parent_links", [])
    missing_links = state.get("missing_links", [])
    conflicts = state.get("conflicts", [])
    validation_issues = state.get("validation_issues", [])
    name_variations = state.get("name_variations", [])
    cls_info = state.get("record_classification", {})

    observations: List[str] = []
    evidence_refs: List[Dict[str, Any]] = []

    observations.append(
        f"Examined {len(chronology)} document record(s): "
        f"{cls_info.get('transfer_events', 0)} ownership-transferring instrument(s) and "
        f"{cls_info.get('supporting_records', 0)} supporting/revenue/non-transfer record(s)."
    )

    for ev in chronology:
        tx_label = ev.get("transaction_type", "").replace("_", " ").title()
        reg_no = ev.get("registration_number") or "Unnumbered"
        dt = ev.get("transaction_date") or "Undated"
        t_from = ", ".join(ev.get("transferor_names") or []) or "N/A"
        t_to = ", ".join(ev.get("transferee_names") or []) or "N/A"
        observations.append(
            f"[Order #{ev.get('chronology_order')}] {dt} — {tx_label} ({reg_no}) "
            f"[{ev.get('document_name')}, P.{ev.get('source_page') or 1}]: "
            f"Transferor/Party: {t_from} -> Transferee/Holder: {t_to}."
        )
        evidence_refs.append({
            "document_id": ev.get("document_id"),
            "document_name": ev.get("document_name"),
            "page_number": ev.get("source_page") or 1,
            "transaction_type": ev.get("transaction_type"),
            "snippet": ev.get("supporting_text"),
        })

    if parent_links:
        observations.append(f"Connected {len(parent_links)} parent-to-child document reference(s) within uploaded records.")
    if missing_links:
        observations.append(f"Detected {len(missing_links)} missing ownership link(s) / unuploaded parent deed(s) requiring procurement or review.")
    if conflicts:
        observations.append(f"Flagged {len(conflicts)} potential conflict(s) (date chronology, overlapping transfers, or identifier mismatches).")
    if name_variations:
        observations.append(f"Detected {len(name_variations)} transliteration/spelling variation(s) requiring manual confirmation (not auto-merged).")

    needs_review = bool(missing_links or conflicts or validation_issues or name_variations or not chronology)
    if conflicts:
        status = "NEEDS_HUMAN_REVIEW"
    elif missing_links or validation_issues or name_variations:
        status = "COMPLETED_WITH_GAPS"
    else:
        status = "COMPLETED"

    log_entry = {
        "step": "5. synthesize_observations",
        "tool": "deterministic_legal_synthesizer",
        "status": "SUCCESS",
        "summary": f"Generated {len(observations)} observations. Status={status}, HumanReviewRequired={needs_review}.",
    }
    return {
        "observations": observations,
        "evidence_references": evidence_refs,
        "human_review_required": needs_review,
        "analysis_status": status,
        "tool_execution_log": state.get("tool_execution_log", []) + [log_entry],
    }


def _route_human_review(state: OwnershipAgentState) -> str:
    return "request_human_review" if state.get("human_review_required") else "finalize_analysis"


def _node_request_human_review(state: OwnershipAgentState) -> Dict[str, Any]:
    log_entry = {
        "step": "6. request_human_review",
        "tool": "human_review_gate",
        "status": "ACTION_REQUIRED",
        "summary": "Flagged analysis for Legal Officer review due to missing parent deeds, conflicts, or name variations.",
    }
    return {"tool_execution_log": state.get("tool_execution_log", []) + [log_entry]}


def _node_finalize_analysis(state: OwnershipAgentState) -> Dict[str, Any]:
    log_entry = {
        "step": "6. finalize_analysis",
        "tool": "analysis_finalizer",
        "status": "SUCCESS",
        "summary": "Ownership chain chronology and graph finalized without blocking gaps.",
    }
    return {"tool_execution_log": state.get("tool_execution_log", []) + [log_entry]}


# -----------------------------------------------------------------------------
# Compiled LangGraph Agent
# -----------------------------------------------------------------------------
def build_ownership_chain_agent():
    """Compile and return the LangGraph Ownership Chain Analysis Agent."""
    graph = StateGraph(OwnershipAgentState)
    graph.add_node("retrieve_context", _node_retrieve_context)
    graph.add_node("extract_events", _node_extract_events)
    graph.add_node("analyze_chronology_and_validate", _node_analyze_chronology_and_validate)
    graph.add_node("construct_graph", _node_construct_graph)
    graph.add_node("synthesize_observations", _node_synthesize_observations)
    graph.add_node("request_human_review", _node_request_human_review)
    graph.add_node("finalize_analysis", _node_finalize_analysis)

    graph.set_entry_point("retrieve_context")
    graph.add_edge("retrieve_context", "extract_events")
    graph.add_edge("extract_events", "analyze_chronology_and_validate")
    graph.add_edge("analyze_chronology_and_validate", "construct_graph")
    graph.add_edge("construct_graph", "synthesize_observations")
    graph.add_conditional_edges(
        "synthesize_observations",
        _route_human_review,
        {
            "request_human_review": "request_human_review",
            "finalize_analysis": "finalize_analysis",
        },
    )
    graph.add_edge("request_human_review", END)
    graph.add_edge("finalize_analysis", END)
    return graph.compile()


class OwnershipChainAgent:
    """Facade for executing the compiled LangGraph Ownership Chain Analysis Agent."""

    _compiled_graph = None

    @classmethod
    def get_graph(cls):
        if cls._compiled_graph is None:
            cls._compiled_graph = build_ownership_chain_agent()
        return cls._compiled_graph

    @classmethod
    def run(cls, property_id: int) -> Dict[str, Any]:
        """Execute the Ownership Chain Analysis Agent for `property_id`."""
        logger.info(f"Executing LangGraph Ownership Chain Analysis Agent for Property #{property_id}...")
        app_graph = cls.get_graph()
        initial_state: OwnershipAgentState = {
            "property_id": property_id,
            "property_info": {},
            "documents": [],
            "phase4_extraction_count": 0,
            "events": [],
            "chronology": [],
            "parent_links": [],
            "missing_links": [],
            "conflicts": [],
            "validation_issues": [],
            "name_variations": [],
            "record_classification": {},
            "graph_data": {},
            "observations": [],
            "evidence_references": [],
            "human_review_required": False,
            "analysis_status": "PENDING",
            "tool_execution_log": [],
        }
        final_state = app_graph.invoke(initial_state)
        final_state["legal_safeguards"] = LEGAL_SAFEGUARDS
        return final_state
