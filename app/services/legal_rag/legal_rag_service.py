"""
Legal Knowledge Base & RAG Service (Phase 7).
High-level orchestrator for registry management, document ingestion, hybrid search,
LangGraph Legal Research Agent execution, research history, and human review.
"""

import json
from typing import Any, Dict, List, Optional

from app.database.connection import get_db_session
from app.database.models import (
    LegalAmendment,
    LegalChunk,
    LegalResearchHistory,
    LegalSource,
    utc_now,
)
from app.services.audit_service import AuditService
from app.services.legal_rag.ingestion_pipeline import LegalIngestionPipeline, verify_official_url
from app.services.legal_rag.legal_agent import LegalResearchAgent
from app.services.legal_rag.source_registry import LegalSourceRegistry
from app.services.legal_rag.vector_store import LegalVectorStore


class LegalRAGService:
    """Core service for Phase 7 Legal Knowledge Base and RAG Research Engine."""

    @classmethod
    def initialize_knowledge_base(cls, refresh_existing: bool = False) -> int:
        """Ensure the authoritative Central & Tamil Nadu legal registry is seeded and indexed."""
        return LegalSourceRegistry.ensure_registry_seeded(refresh_existing=refresh_existing)

    @classmethod
    def get_all_sources(cls) -> List[Dict[str, Any]]:
        """List all registered legal sources."""
        cls.initialize_knowledge_base()
        with get_db_session() as session:
            sources = session.query(LegalSource).order_by(LegalSource.jurisdiction.asc(), LegalSource.source_id.asc()).all()
            return [s.to_dict() for s in sources]

    @classmethod
    def get_source_amendments(cls, source_id: int) -> List[Dict[str, Any]]:
        """Get amendment history records for a legal source."""
        with get_db_session() as session:
            ams = session.query(LegalAmendment).filter_by(source_id=source_id).order_by(LegalAmendment.commencement_date.asc()).all()
            return [a.to_dict() for a in ams]

    @classmethod
    def get_source_chunks(cls, source_id: int) -> List[Dict[str, Any]]:
        """Get all hierarchical chunks for a legal source."""
        with get_db_session() as session:
            chs = session.query(LegalChunk).filter_by(source_id=source_id).order_by(LegalChunk.page_number.asc(), LegalChunk.chunk_id.asc()).all()
            return [c.to_dict() for c in chs]

    @classmethod
    def flag_source_outdated(cls, source_id: int, reason: str, user_id: Optional[int] = None) -> Dict[str, Any]:
        """Flag a legal source as inaccurate or outdated for human/legal review."""
        with get_db_session() as session:
            src = session.query(LegalSource).filter_by(source_id=source_id).first()
            if not src:
                raise ValueError(f"LegalSource {source_id} not found.")
            src.verification_status = "OUTDATED"
            src.amendment_history = f"{src.amendment_history or ''}\n[OUTDATED]: {reason}".strip()
            src.updated_at = utc_now()
            session.commit()
            res = src.to_dict()

        LegalVectorStore.sync_all_from_db()
        AuditService.log_action(
            action="FLAG_LEGAL_SOURCE",
            entity_type="LEGAL_SOURCE",
            entity_id=str(source_id),
            user_id=user_id,
            details=f"Flagged LegalSource #{source_id} as OUTDATED: {reason}",
        )
        return res

    @classmethod
    def mark_source_unavailable(cls, source_id: int, reason: str, user_id: Optional[int] = None) -> Dict[str, Any]:
        """Mark a legal source as SOURCE_UNAVAILABLE when the official document cannot be accessed."""
        with get_db_session() as session:
            src = session.query(LegalSource).filter_by(source_id=source_id).first()
            if not src:
                raise ValueError(f"LegalSource {source_id} not found.")
            src.verification_status = "SOURCE_UNAVAILABLE"
            src.amendment_history = f"{src.amendment_history or ''}\n[SOURCE_UNAVAILABLE]: {reason}".strip()
            src.updated_at = utc_now()
            session.commit()
            res = src.to_dict()

        LegalVectorStore.sync_all_from_db()
        return res

    @classmethod
    def verify_source(
        cls,
        source_id: int,
        official_url: Optional[str] = None,
        text_verified_against_official: bool = True,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Mark a legal source as verified only when both official specific URL and text are confirmed."""
        with get_db_session() as session:
            src = session.query(LegalSource).filter_by(source_id=source_id).first()
            if not src:
                raise ValueError(f"LegalSource {source_id} not found.")
            target_url = official_url or src.source_url
            verif = verify_official_url(target_url)
            if verif == "UNOFFICIAL_REJECTED":
                raise ValueError("Cannot mark an unofficial or placeholder URL as VERIFIED_OFFICIAL.")
            src.source_url = target_url
            if verif == "VERIFIED_OFFICIAL" and text_verified_against_official:
                src.verification_status = "VERIFIED_OFFICIAL"
                src.last_verified_at = utc_now()
            elif verif == "NEEDS_REVIEW":
                src.verification_status = "NEEDS_REVIEW"
            else:
                src.verification_status = "UNVERIFIED"
            src.updated_at = utc_now()
            session.commit()
            res = src.to_dict()

        LegalVectorStore.sync_all_from_db()
        return res

    @classmethod
    def review_legal_source(
        cls,
        source_id: int,
        decision: str,
        reviewer_name: str,
        comments: str = "",
        official_url: Optional[str] = None,
        jurisdiction: Optional[str] = None,
        commencement_date: Optional[str] = None,
        effective_from: Optional[str] = None,
        effective_to: Optional[str] = None,
        checks: Optional[Dict[str, bool]] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Human-in-the-loop source verification workflow.
        Decisions: APPROVE, FLAG_FOR_REVIEW, REJECT, MARK_OUTDATED.
        Requires reviewer confirmation of authenticity (URL), exact legal text,
        section metadata, jurisdiction, and effective dates before approval.
        Preserves all prior verification history entries on the LegalSource record.
        """
        clean_reviewer = (reviewer_name or "").strip()
        if not clean_reviewer:
            raise ValueError("Reviewer name is required to record a verification decision.")

        valid_decisions = {"APPROVE", "FLAG_FOR_REVIEW", "REJECT", "MARK_OUTDATED"}
        norm_decision = (decision or "").strip().upper()
        if norm_decision not in valid_decisions:
            raise ValueError(f"Unsupported review decision '{decision}'. Must be one of {sorted(valid_decisions)}.")

        with get_db_session() as session:
            src = session.query(LegalSource).filter_by(source_id=source_id).first()
            if not src:
                raise ValueError(f"LegalSource {source_id} not found.")

            prev_status = src.verification_status
            target_url = (official_url if official_url is not None else src.source_url) or ""
            url_check = verify_official_url(target_url)

            if jurisdiction is not None and jurisdiction.strip():
                src.jurisdiction = jurisdiction.strip()
            if commencement_date is not None:
                src.commencement_date = commencement_date.strip() or None
            if effective_from is not None:
                eff_from_val = effective_from.strip() or None
                src.effective_from = eff_from_val
                for ch in session.query(LegalChunk).filter_by(source_id=source_id).all():
                    ch.effective_from = eff_from_val
            if effective_to is not None:
                eff_to_val = effective_to.strip() or None
                src.effective_to = eff_to_val
                for ch in session.query(LegalChunk).filter_by(source_id=source_id).all():
                    ch.effective_to = eff_to_val

            if norm_decision == "APPROVE":
                if url_check == "UNOFFICIAL_REJECTED":
                    raise ValueError("Cannot approve a source with an unofficial or placeholder URL.")
                if url_check != "VERIFIED_OFFICIAL":
                    raise ValueError(
                        f"Cannot approve source: URL '{target_url}' did not pass specific official URL check ({url_check}). "
                        "Provide a specific official Act/Rule/Gazette URL before approving."
                    )
                if not checks:
                    raise ValueError(
                        "Reviewer checklist confirmation of source authenticity, exact text, jurisdiction, and effective dates is required before approval."
                    )
                required_keys = ("url_verified", "text_matches_source", "sections_verified", "dates_verified")
                missing = [k for k in required_keys if not checks.get(k)]
                if "jurisdiction_verified" in checks and not checks.get("jurisdiction_verified"):
                    missing.append("jurisdiction_verified")
                if missing:
                    raise ValueError(
                        f"All verification checklist items must be confirmed before approval (missing: {', '.join(missing)})."
                    )
                src.source_url = target_url
                src.verification_status = "VERIFIED_OFFICIAL"
                src.last_verified_at = utc_now()
            elif norm_decision == "FLAG_FOR_REVIEW":
                if official_url is not None:
                    src.source_url = target_url
                src.verification_status = "NEEDS_REVIEW"
            elif norm_decision == "REJECT":
                if official_url is not None:
                    src.source_url = target_url
                src.verification_status = "UNOFFICIAL_REJECTED"
            elif norm_decision == "MARK_OUTDATED":
                if official_url is not None:
                    src.source_url = target_url
                src.verification_status = "OUTDATED"

            try:
                history = json.loads(src.verification_history) if src.verification_history else []
                if not isinstance(history, list):
                    history = []
            except Exception:
                history = []

            history.append({
                "timestamp": utc_now().isoformat(),
                "reviewer": clean_reviewer,
                "decision": norm_decision,
                "previous_status": prev_status,
                "new_status": src.verification_status,
                "official_url": src.source_url,
                "jurisdiction": src.jurisdiction,
                "effective_from": src.effective_from,
                "effective_to": src.effective_to,
                "checks": checks or {},
                "comments": (comments or "").strip(),
            })

            src.reviewer_name = clean_reviewer
            src.review_comments = (comments or "").strip()
            src.verification_history = json.dumps(history, ensure_ascii=False)
            src.updated_at = utc_now()
            session.commit()
            res = src.to_dict()

        LegalVectorStore.sync_all_from_db()
        AuditService.log_action(
            action="LEGAL_SOURCE_REVIEWED",
            entity_type="LEGAL_SOURCE",
            entity_id=str(source_id),
            user_id=user_id,
            details=(
                f"Reviewer '{clean_reviewer}' recorded {norm_decision}: "
                f"{prev_status} -> {res['verification_status']}. Comments: {(comments or '').strip()}"
            ),
        )
        return res

    @classmethod
    def get_readiness_dashboard_metrics(cls) -> Dict[str, Any]:
        """
        Compute Legal Research Readiness Dashboard metrics:
        verified sources eligible for RAG, awaiting review, rejected, outdated,
        and legal topic coverage gaps.
        """
        sources = cls.get_all_sources()
        verified = [
            s for s in sources
            if s.get("verification_status") == "VERIFIED_OFFICIAL"
            and s.get("legal_status") not in {"STRUCK_DOWN_ULTRA_VIRES", "REPEALED", "DRAFT_NOT_OPERATIVE"}
        ]
        needs_review = [s for s in sources if s.get("verification_status") == "NEEDS_REVIEW"]
        unverified = [s for s in sources if s.get("verification_status") in {"UNVERIFIED", "AWAITING_VERIFICATION"}]
        rejected = [s for s in sources if s.get("verification_status") == "UNOFFICIAL_REJECTED"]
        outdated = [
            s for s in sources
            if s.get("verification_status") in {"OUTDATED", "FLAGGED_OUTDATED", "SOURCE_UNAVAILABLE"}
            or s.get("legal_status") in {"STRUCK_DOWN_ULTRA_VIRES", "REPEALED"}
        ]

        topic_keywords = [
            ("Transfer of Property & Title", ("transfer of property", "sale", "gift", "mortgage")),
            ("Registration & Stamp Duty", ("registration", "stamp")),
            ("Patta & Revenue Records", ("patta", "revenue", "survey")),
            ("Succession & Inheritance", ("succession", "heir", "will")),
            ("Planning & RERA", ("planning", "rera", "layout", "building")),
            ("Limitation & Specific Relief", ("limitation", "specific relief")),
        ]
        coverage_gaps: List[Dict[str, Any]] = []
        for topic_name, kws in topic_keywords:
            matching = [
                s for s in sources
                if any(kw in f"{s.get('title', '')} {s.get('act_name', '')}".lower() for kw in kws)
            ]
            verified_matching = [s for s in matching if s in verified]
            coverage_gaps.append({
                "topic": topic_name,
                "total_sources": len(matching),
                "verified_sources": len(verified_matching),
                "status": "COVERED" if verified_matching else "INSUFFICIENT_VERIFIED_COVERAGE",
            })

        return {
            "total_sources": len(sources),
            "verified_count": len(verified),
            "awaiting_review_count": len(needs_review) + len(unverified),
            "needs_review_count": len(needs_review),
            "unverified_count": len(unverified),
            "rejected_count": len(rejected),
            "outdated_count": len(outdated),
            "coverage_gaps": coverage_gaps,
        }

    @classmethod
    def attach_source_document(
        cls,
        source_id: int,
        filename: str,
        file_bytes: bytes,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Attach an official PDF or TXT file to an existing registered legal source."""
        return LegalIngestionPipeline.attach_document_to_source(
            source_id=source_id,
            filename=filename,
            file_bytes=file_bytes,
            user_id=user_id,
        )

    @classmethod
    def ingest_legal_document(cls, **kwargs) -> Dict[str, Any]:
        """Ingest a PDF or TXT legal document into SQLite + ChromaDB."""
        return LegalIngestionPipeline.ingest_file(**kwargs)

    @classmethod
    def search_provisions(
        cls,
        query: str,
        top_k: int = 5,
        jurisdiction: Optional[str] = None,
        transaction_date: Optional[str] = None,
        act_name: Optional[str] = None,
        include_unverified: bool = True,
    ) -> List[Dict[str, Any]]:
        """Execute hybrid Vector + BM25 search with date and jurisdiction filtering."""
        cls.initialize_knowledge_base()
        return LegalVectorStore.hybrid_search(
            query=query,
            top_k=top_k,
            jurisdiction=jurisdiction,
            transaction_date=transaction_date,
            act_name=act_name,
            include_unverified=include_unverified,
        )

    @classmethod
    def ask_legal_question(
        cls,
        question: str,
        property_id: Optional[int] = None,
        jurisdiction: Optional[str] = None,
        transaction_date: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run the LangGraph Legal Research Agent and persist the research session."""
        cls.initialize_knowledge_base()
        agent_out = LegalResearchAgent.run(
            question=question,
            property_id=property_id,
            jurisdiction=jurisdiction,
            transaction_date=transaction_date,
        )

        with get_db_session() as session:
            hist = LegalResearchHistory(
                property_id=property_id,
                question=question,
                transaction_date_filter=transaction_date,
                jurisdiction_filter=jurisdiction,
                retrieved_sources=json.dumps(
                    [{"source_id": c.get("source_id"), "act_name": c.get("act_name"), "page": c.get("page_number")} for c in agent_out.get("retrieved_chunks", [])],
                    ensure_ascii=False,
                ),
                response=agent_out["response"],
                citation_references=json.dumps(agent_out.get("citations", []), ensure_ascii=False),
                review_status=agent_out.get("review_status", "AI_GENERATED_PENDING_REVIEW"),
                created_at=utc_now(),
            )
            session.add(hist)
            session.commit()
            research_id = hist.research_id

        AuditService.log_action(
            action="LEGAL_RAG_RESEARCH",
            entity_type="LEGAL_RESEARCH",
            entity_id=str(research_id),
            user_id=user_id,
            details=f"Legal research query executed (citations={len(agent_out.get('citations', []))}, status={agent_out.get('review_status')})",
        )

        agent_out["research_id"] = research_id
        return agent_out

    @classmethod
    def get_research_history(cls, property_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Retrieve past legal research queries and citations."""
        with get_db_session() as session:
            q = session.query(LegalResearchHistory)
            if property_id:
                q = q.filter_by(property_id=property_id)
            rows = q.order_by(LegalResearchHistory.research_id.desc()).all()
            return [r.to_dict() for r in rows]

    @classmethod
    def update_research_review(
        cls,
        research_id: int,
        review_status: str,
        reviewer_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Update human review status on a persisted LegalResearchHistory record."""
        with get_db_session() as session:
            row = session.query(LegalResearchHistory).filter_by(research_id=research_id).first()
            if not row:
                raise ValueError(f"LegalResearchHistory {research_id} not found.")
            row.review_status = review_status
            if reviewer_notes is not None:
                row.reviewer_notes = reviewer_notes.strip()
            session.commit()
            return row.to_dict()
