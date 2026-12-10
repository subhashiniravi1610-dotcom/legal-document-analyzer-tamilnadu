"""
Phase 7 Verified-Only Legal Risk Evaluator (Phase 9).
Retrieves applicable statutory provisions strictly from VERIFIED_OFFICIAL
LegalSource entries via LegalVectorStore, validates historical date applicability,
and abstains cleanly when verified legal authority is unavailable.
"""

from typing import Any, Dict, List, Optional

from app.services.legal_rag.legal_agent import INSUFFICIENT_EVIDENCE_MSG
from app.services.legal_rag.vector_store import LegalVectorStore


class VerifiedLegalRiskEvaluator:
    """Evaluates legal provisions for property findings strictly using VERIFIED_OFFICIAL RAG sources."""

    @classmethod
    def evaluate_topics(
        cls,
        topics: List[Dict[str, str]],
        transaction_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        For each legal topic ({topic, query, practice_note}), retrieve VERIFIED_OFFICIAL provisions.
        Never cites NEEDS_REVIEW, UNVERIFIED, or OUTDATED sources as operative law.
        """
        results: List[Dict[str, Any]] = []
        abstained_count = 0

        for item in topics:
            topic = item["topic"]
            query = item["query"]
            practice_note = item["practice_note"]

            verified_hits = LegalVectorStore.hybrid_search(
                query=query,
                top_k=2,
                transaction_date=transaction_date,
                include_unverified=False,
                include_drafts=False,
            )

            if verified_hits:
                h = verified_hits[0]
                loc = h.get("section_number") or h.get("rule_number") or "Provision"
                pg = h.get("page_number")
                pg_str = f"Page {pg}" if pg is not None else "Summary (no PDF page)"
                results.append({
                    "topic": topic,
                    "status": "VERIFIED_STATUTORY_SUPPORT",
                    "act_name": h.get("act_name"),
                    "section_or_rule": loc,
                    "page_number": pg_str,
                    "official_source_url": h.get("source_url"),
                    "effective_from": h.get("effective_from") or "N/A",
                    "historical_applicability": h.get("applicability_status"),
                    "statutory_text": h.get("extracted_text"),
                    "due_diligence_practice_distinction": practice_note,
                    "citation_summary": f"{h.get('act_name')} — {loc} ({pg_str}; {h.get('applicability_status')}; URL: {h.get('source_url')})",
                })
            else:
                abstained_count += 1
                diag = LegalVectorStore.diagnose_unverified_matches(
                    query=query,
                    transaction_date=transaction_date,
                    top_k=2,
                )
                reason = (
                    f"{INSUFFICIENT_EVIDENCE_MSG} Matching source(s) awaiting verification: "
                    + "; ".join(f"{d.get('title')} [{d.get('verification_status')}]" for d in diag)
                    if diag
                    else f"{INSUFFICIENT_EVIDENCE_MSG} No verified source matched this topic."
                )
                results.append({
                    "topic": topic,
                    "status": "ABSTAINED_INSUFFICIENT_VERIFIED_LAW",
                    "act_name": None,
                    "section_or_rule": None,
                    "page_number": None,
                    "official_source_url": None,
                    "effective_from": None,
                    "historical_applicability": f"Date filter: {transaction_date or 'Not Filtered'}",
                    "statutory_text": None,
                    "due_diligence_practice_distinction": practice_note,
                    "citation_summary": reason,
                    "diagnostic_unverified_sources": diag,
                })

        return {
            "legal_findings": results,
            "verified_citations_count": len(results) - abstained_count,
            "abstained_topics_count": abstained_count,
            "has_verified_legal_gaps": abstained_count > 0,
        }
