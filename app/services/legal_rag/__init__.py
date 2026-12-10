"""
Legal Knowledge Base and RAG Engine Package (Phase 7).
"""

from app.services.legal_rag.vector_store import LegalVectorStore, is_date_applicable
from app.services.legal_rag.ingestion_pipeline import (
    LegalIngestionPipeline,
    chunk_legal_pages,
    sanitize_legal_text,
    verify_official_url,
)
from app.services.legal_rag.source_registry import LegalSourceRegistry
from app.services.legal_rag.legal_agent import (
    INSUFFICIENT_EVIDENCE_MSG,
    PHASE7_LEGAL_SAFEGUARDS,
    LegalResearchAgent,
)
from app.services.legal_rag.legal_rag_service import LegalRAGService

__all__ = [
    "LegalVectorStore",
    "LegalIngestionPipeline",
    "LegalSourceRegistry",
    "LegalResearchAgent",
    "LegalRAGService",
    "INSUFFICIENT_EVIDENCE_MSG",
    "PHASE7_LEGAL_SAFEGUARDS",
    "chunk_legal_pages",
    "sanitize_legal_text",
    "verify_official_url",
    "is_date_applicable",
]
