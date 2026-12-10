"""
Legal Vector Database & Hybrid Retrieval Engine (Phase 7).
Combines:
- ChromaDB PersistentClient with deterministic bilingual (Tamil + English) dense embeddings
- Pure-Python BM25Okapi lexical scorer
- Reciprocal Rank Fusion (RRF) + exact section/rule boost
- Metadata & Date-Based Legal Applicability filtering
"""

import hashlib
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings
from chromadb.config import Settings
import numpy as np

import app.config as config
from app.database.connection import get_db_session
from app.database.models import LegalChunk, LegalSource
from app.config import logger


EMBED_DIM = 384
TOKEN_PATTERN = re.compile(r"[\w\u0B80-\u0BFF]+", re.UNICODE)
STOPWORDS = {
    "the", "is", "are", "was", "were", "what", "which", "who", "whom", "this",
    "that", "these", "those", "for", "and", "or", "of", "to", "in", "on", "at",
    "by", "with", "from", "under", "as", "an", "be", "has", "have", "had",
    "do", "does", "did", "can", "could", "may", "might", "shall", "should",
    "will", "would", "not", "no", "if", "into", "about", "how", "when", "where",
    "why", "any", "all", "such", "other", "than", "then", "its", "their", "his", "her",
}


def tokenize_multilingual(text: str) -> List[str]:
    """Tokenize English and Tamil Unicode text into normalized content terms."""
    if not text:
        return []
    return [
        t.lower()
        for t in TOKEN_PATTERN.findall(text)
        if (len(t) >= 2 or t.isdigit()) and t.lower() not in STOPWORDS
    ]


class MultilingualLegalEmbeddingFunction(EmbeddingFunction):
    """
    Deterministic 384-dimensional bilingual (English + Tamil) dense embedding function.
    Uses token hashing + character 3-gram hashing + legal section/rule boosting
    with L2 normalization so ChromaDB runs reliably offline without external downloads.
    """

    def __call__(self, input: Documents) -> Embeddings:
        embeddings: Embeddings = []
        for text in input:
            vec = np.zeros(EMBED_DIM, dtype=np.float32)
            tokens = tokenize_multilingual(text or "")
            for tok in tokens:
                idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % EMBED_DIM
                vec[idx] += 2.0
                # Character 3-grams for morphological & Tamil suffix resilience
                if len(tok) >= 3:
                    for i in range(len(tok) - 2):
                        tri = tok[i : i + 3]
                        t_idx = int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16) % EMBED_DIM
                        vec[t_idx] += 0.5
            norm = float(np.linalg.norm(vec))
            if norm > 0:
                vec = vec / norm
            embeddings.append(vec.tolist())
        return embeddings


class BM25Scorer:
    """Lightweight BM25Okapi scorer for bilingual legal chunks."""

    def __init__(self, docs_tokens: List[List[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.N = len(docs_tokens)
        self.doc_lens = [len(d) for d in docs_tokens]
        self.avgdl = sum(self.doc_lens) / self.N if self.N > 0 else 1.0
        self.doc_freqs: List[Dict[str, int]] = []
        self.idf: Dict[str, float] = {}

        df: Dict[str, int] = {}
        for tokens in docs_tokens:
            freqs: Dict[str, int] = {}
            for t in tokens:
                freqs[t] = freqs.get(t, 0) + 1
            self.doc_freqs.append(freqs)
            for t in freqs:
                df[t] = df.get(t, 0) + 1

        for term, freq in df.items():
            self.idf[term] = math.log(1.0 + (self.N - freq + 0.5) / (freq + 0.5))

    def score(self, query_tokens: List[str], doc_idx: int) -> float:
        if self.N == 0 or doc_idx >= self.N:
            return 0.0
        dl = self.doc_lens[doc_idx]
        freqs = self.doc_freqs[doc_idx]
        total = 0.0
        for q in query_tokens:
            if q not in freqs:
                continue
            tf = freqs[q]
            idf = self.idf.get(q, 0.0)
            denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / max(1.0, self.avgdl)))
            total += idf * ((tf * (self.k1 + 1.0)) / max(1e-6, denom))
        return total


def is_date_applicable(
    effective_from: Optional[str],
    effective_to: Optional[str],
    transaction_date: Optional[str],
) -> bool:
    """Check whether a legal provision was operative on `transaction_date` (YYYY-MM-DD)."""
    if not transaction_date:
        return True
    tx = transaction_date.strip()[:10]
    if effective_from and effective_from.strip() > tx:
        return False
    if effective_to and effective_to.strip() < tx:
        return False
    return True


class LegalVectorStore:
    """ChromaDB + BM25 hybrid retrieval manager for Phase 7 Legal Knowledge Base."""

    COLLECTION_NAME = "tn_legal_knowledge_base"
    _ef = MultilingualLegalEmbeddingFunction()

    @classmethod
    def _get_chroma_dir(cls) -> Path:
        # Derive dynamically from config.STORAGE_DIR so pytest isolated STORAGE_DIR works automatically
        if config.STORAGE_DIR.name == "originals":
            chroma_dir = config.STORAGE_DIR.parent / "chroma_legal_kb"
        else:
            chroma_dir = config.STORAGE_DIR / "chroma_legal_kb"
        chroma_dir.mkdir(parents=True, exist_ok=True)
        return chroma_dir

    @classmethod
    def get_collection(cls):
        client = chromadb.PersistentClient(
            path=str(cls._get_chroma_dir()),
            settings=Settings(anonymized_telemetry=False),
        )
        return client.get_or_create_collection(
            name=cls.COLLECTION_NAME,
            embedding_function=cls._ef,
            metadata={"hnsw:space": "cosine"},
        )

    @classmethod
    def index_chunks(cls, chunks: List[Dict[str, Any]]) -> int:
        """Index a list of LegalChunk dicts into ChromaDB."""
        if not chunks:
            return 0
        col = cls.get_collection()
        ids: List[str] = []
        docs: List[str] = []
        metas: List[Dict[str, Any]] = []

        for c in chunks:
            cid = f"chunk_{c['chunk_id']}"
            ids.append(cid)
            header = f"{c.get('act_name', '')} {c.get('section_number', '')} {c.get('rule_number', '')} {c.get('hierarchy_path', '')}".strip()
            docs.append(f"{header}\n{c.get('extracted_text', '')}")
            metas.append({
                "chunk_id": int(c["chunk_id"]),
                "source_id": int(c["source_id"]),
                "act_name": str(c.get("act_name") or ""),
                "jurisdiction": str(c.get("jurisdiction") or "Central"),
                "section_number": str(c.get("section_number") or ""),
                "rule_number": str(c.get("rule_number") or ""),
                "language": str(c.get("language") or "English"),
                "page_number": int(c["page_number"]) if c.get("page_number") is not None else 0,
                "effective_from": str(c.get("effective_from") or ""),
                "effective_to": str(c.get("effective_to") or ""),
                "legal_status": str(c.get("legal_status") or "ENACTED_OPERATIVE"),
                "verification_status": str(c.get("verification_status") or "AWAITING_VERIFICATION"),
            })

        col.upsert(ids=ids, documents=docs, metadatas=metas)
        return len(ids)

    @classmethod
    def sync_all_from_db(cls) -> int:
        """Sync all LegalChunks from SQLite into ChromaDB."""
        with get_db_session() as session:
            rows = (
                session.query(LegalChunk, LegalSource)
                .join(LegalSource, LegalChunk.source_id == LegalSource.source_id)
                .all()
            )
            payload = []
            for ch, src in rows:
                d = ch.to_dict()
                d["jurisdiction"] = src.jurisdiction
                d["legal_status"] = src.legal_status
                d["verification_status"] = src.verification_status
                payload.append(d)
        return cls.index_chunks(payload)

    @classmethod
    def hybrid_search(
        cls,
        query: str,
        top_k: int = 5,
        jurisdiction: Optional[str] = None,
        transaction_date: Optional[str] = None,
        act_name: Optional[str] = None,
        include_unverified: bool = True,
        include_drafts: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Hybrid Vector + BM25 retrieval with metadata filtering, date-based legal
        applicability filtering, and Reciprocal Rank Fusion (RRF) reranking.
        """
        if not query or not query.strip():
            return []

        # 1. Load candidate chunks from SQLite with Source metadata
        with get_db_session() as session:
            rows = (
                session.query(LegalChunk, LegalSource)
                .join(LegalSource, LegalChunk.source_id == LegalSource.source_id)
                .all()
            )
            candidates: List[Dict[str, Any]] = []
            for ch, src in rows:
                if not include_drafts and src.legal_status in {"DRAFT_NOT_OPERATIVE", "STRUCK_DOWN_ULTRA_VIRES", "REPEALED"}:
                    continue
                if src.verification_status in {"UNOFFICIAL_REJECTED", "OUTDATED", "FLAGGED_OUTDATED", "SOURCE_UNAVAILABLE"}:
                    continue
                if not include_unverified and src.verification_status != "VERIFIED_OFFICIAL":
                    continue
                if jurisdiction and jurisdiction.lower() != "all":
                    if src.jurisdiction.lower() != jurisdiction.lower():
                        continue
                if act_name and act_name.lower() not in (src.act_name or "").lower():
                    continue

                eff_from = ch.effective_from or src.effective_from
                eff_to = ch.effective_to or src.effective_to
                if transaction_date and not is_date_applicable(eff_from, eff_to, transaction_date):
                    continue

                candidates.append({
                    "chunk_id": ch.chunk_id,
                    "source_id": src.source_id,
                    "title": src.title,
                    "act_name": ch.act_name or src.act_name,
                    "jurisdiction": src.jurisdiction,
                    "official_publisher": src.official_publisher,
                    "source_url": src.source_url,
                    "chapter": ch.chapter,
                    "section_number": ch.section_number,
                    "rule_number": ch.rule_number,
                    "subsection": ch.subsection,
                    "hierarchy_path": ch.hierarchy_path,
                    "page_number": ch.page_number,
                    "extracted_text": ch.extracted_text,
                    "language": ch.language,
                    "commencement_date": src.commencement_date,
                    "effective_from": eff_from,
                    "effective_to": eff_to,
                    "amendment_history": src.amendment_history,
                    "legal_status": src.legal_status,
                    "verification_status": src.verification_status,
                    "last_verified_at": src.last_verified_at.isoformat() if src.last_verified_at else None,
                })

        if not candidates:
            return []

        # 2. Vector retrieval via ChromaDB
        col = cls.get_collection()
        if col.count() == 0:
            cls.sync_all_from_db()

        vec_ranks: Dict[int, int] = {}
        vec_scores: Dict[int, float] = {}
        try:
            n_fetch = min(max(top_k * 4, 20), max(1, col.count()))
            q_res = col.query(query_texts=[query], n_results=n_fetch)
            ids_list = (q_res.get("ids") or [[]])[0]
            dists_list = (q_res.get("distances") or [[]])[0]
            for rank, (cid_str, dist) in enumerate(zip(ids_list, dists_list), start=1):
                cid = int(cid_str.replace("chunk_", ""))
                vec_ranks[cid] = rank
                vec_scores[cid] = max(0.0, 1.0 - float(dist))
        except Exception as e:
            logger.warning(f"ChromaDB query fallback to BM25 only: {e}")

        # 3. BM25 lexical scoring over filtered candidates
        docs_tokens = [
            tokenize_multilingual(
                f"{c['act_name']} {c['section_number'] or ''} {c['rule_number'] or ''} {c['extracted_text']}"
            )
            for c in candidates
        ]
        bm25 = BM25Scorer(docs_tokens)
        q_tokens = tokenize_multilingual(query)

        bm25_scored = []
        for idx, c in enumerate(candidates):
            s = bm25.score(q_tokens, idx)
            bm25_scored.append((c["chunk_id"], s))
        bm25_scored.sort(key=lambda x: x[1], reverse=True)
        bm25_ranks = {cid: rank for rank, (cid, sc) in enumerate(bm25_scored, start=1) if sc > 0}
        bm25_score_map = dict(bm25_scored)

        # 4. Reciprocal Rank Fusion (RRF) + exact section/rule boost
        q_lower = query.lower()
        q_unique_tokens = set(q_tokens)
        ranked: List[Dict[str, Any]] = []
        for idx, c in enumerate(candidates):
            cid = c["chunk_id"]
            v_rank = vec_ranks.get(cid, 999)
            b_rank = bm25_ranks.get(cid, 999)
            v_sc = vec_scores.get(cid, 0.0)
            b_sc = bm25_score_map.get(cid, 0.0)

            matched_tokens = len(q_unique_tokens.intersection(docs_tokens[idx]))
            overlap_ratio = matched_tokens / max(1, len(q_unique_tokens))

            # Require meaningful lexical or semantic signal (avoid single-word false positives)
            if b_sc < 1.50 and v_sc < 0.35:
                continue
            if len(q_unique_tokens) >= 4 and v_sc < 0.32 and (matched_tokens < 2 or overlap_ratio < 0.25) and b_sc < 4.5:
                continue

            rrf = (1.0 / (60.0 + v_rank) if cid in vec_ranks else 0.0) + (
                1.0 / (60.0 + b_rank) if cid in bm25_ranks else 0.0
            )
            sec = (c.get("section_number") or "").lower()
            rul = (c.get("rule_number") or "").lower()
            exact_boost = 0.0
            if sec and sec in q_lower:
                exact_boost += 0.05
            if rul and rul in q_lower:
                exact_boost += 0.05

            c_out = dict(c)
            c_out["vector_score"] = round(v_sc, 4)
            c_out["bm25_score"] = round(b_sc, 4)
            c_out["hybrid_score"] = round(rrf + exact_boost, 5)
            c_out["transaction_date"] = transaction_date or "Current / Not Filtered"
            c_out["in_force_on_transaction_date"] = True
            c_out["applicability_status"] = (
                f"IN_FORCE on {transaction_date}" if transaction_date else "OPERATIVE_CURRENT"
            )
            c_out["date_applicability_status"] = c_out["applicability_status"]
            ranked.append(c_out)

        ranked.sort(key=lambda x: x["hybrid_score"], reverse=True)
        return ranked[:top_k]

    @classmethod
    def diagnose_unverified_matches(
        cls,
        query: str,
        jurisdiction: Optional[str] = None,
        transaction_date: Optional[str] = None,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Diagnostic helper called when verified-only retrieval returns 0 results.
        Identifies matching unverified, outdated, rejected, or date-inapplicable
        sources and returns structured source-level refusal reasons without
        exposing unverified text as operative legal advice.
        """
        if not query or not query.strip():
            return []

        q_tokens = tokenize_multilingual(query)
        q_unique = set(q_tokens)
        q_lower = query.lower()

        with get_db_session() as session:
            rows = (
                session.query(LegalChunk, LegalSource)
                .join(LegalSource, LegalChunk.source_id == LegalSource.source_id)
                .all()
            )
            candidates: List[Dict[str, Any]] = []
            docs_tokens: List[List[str]] = []
            for ch, src in rows:
                if jurisdiction and jurisdiction.lower() != "all":
                    if src.jurisdiction.lower() != jurisdiction.lower():
                        continue
                eff_from = ch.effective_from or src.effective_from
                eff_to = ch.effective_to or src.effective_to
                in_force = True if not transaction_date else is_date_applicable(eff_from, eff_to, transaction_date)

                # Only diagnose sources that were excluded from verified retrieval
                is_verified = (
                    src.verification_status == "VERIFIED_OFFICIAL"
                    and src.legal_status not in {"DRAFT_NOT_OPERATIVE", "STRUCK_DOWN_ULTRA_VIRES", "REPEALED"}
                    and in_force
                )
                if is_verified:
                    continue

                text_blob = (
                    f"{src.title or ''} {ch.act_name or src.act_name or ''} "
                    f"{ch.section_number or ''} {ch.rule_number or ''} "
                    f"{ch.hierarchy_path or ''} {ch.extracted_text or ''}"
                )
                toks = tokenize_multilingual(text_blob)
                docs_tokens.append(toks)
                candidates.append({
                    "source_id": src.source_id,
                    "title": src.title,
                    "act_name": ch.act_name or src.act_name,
                    "jurisdiction": src.jurisdiction,
                    "section_number": ch.section_number,
                    "rule_number": ch.rule_number,
                    "verification_status": src.verification_status,
                    "legal_status": src.legal_status,
                    "source_url": src.source_url,
                    "effective_from": eff_from,
                    "effective_to": eff_to,
                    "in_force_on_transaction_date": in_force,
                    "page_number": ch.page_number,
                    "toks": set(toks),
                })

        if not candidates:
            return []

        bm25 = BM25Scorer(docs_tokens)
        scores = [bm25.score(q_tokens, idx) for idx in range(len(candidates))] if q_tokens else [0.0] * len(candidates)

        by_source: Dict[int, Dict[str, Any]] = {}
        for idx, c in enumerate(candidates):
            sc = float(scores[idx])
            overlap = len(q_unique.intersection(c["toks"]))
            sec = (c.get("section_number") or "").lower()
            rul = (c.get("rule_number") or "").lower()
            exact_hit = (sec and sec in q_lower) or (rul and rul in q_lower)
            if sc < 0.8 and overlap < 2 and not exact_hit:
                continue

            vstat = c["verification_status"]
            lstat = c["legal_status"]
            if not c["in_force_on_transaction_date"]:
                reason_code = "NOT_IN_FORCE_ON_DATE"
                reason_detail = (
                    f"Not applicable on transaction date {transaction_date} "
                    f"(effective {c['effective_from'] or 'unknown'} to {c['effective_to'] or 'present'})."
                )
            elif lstat in {"STRUCK_DOWN_ULTRA_VIRES", "REPEALED", "DRAFT_NOT_OPERATIVE"} or vstat in {"OUTDATED", "FLAGGED_OUTDATED"}:
                reason_code = "OUTDATED"
                reason_detail = (
                    f"Source is marked {vstat} / {lstat} and cannot be relied upon as operative law."
                )
            elif vstat == "UNOFFICIAL_REJECTED":
                reason_code = "UNOFFICIAL_REJECTED"
                reason_detail = "Source was rejected as unofficial or unverified."
            elif vstat == "SOURCE_UNAVAILABLE":
                reason_code = "SOURCE_UNAVAILABLE"
                reason_detail = "Official source document or URL is currently unavailable."
            elif vstat == "NEEDS_REVIEW":
                url_note = "no exact page/PDF text verified" if c["page_number"] is None else "awaiting human approval"
                reason_code = "NEEDS_REVIEW"
                reason_detail = (
                    f"Source status is NEEDS_REVIEW ({url_note}; human reviewer approval required before RAG retrieval)."
                )
            else:
                reason_code = vstat or "UNVERIFIED"
                reason_detail = (
                    f"Source status is {reason_code} (generic or unverified URL/text; cannot be cited until verified)."
                )

            sid = c["source_id"]
            if sid not in by_source or sc > by_source[sid]["match_score"]:
                by_source[sid] = {
                    "source_id": sid,
                    "title": c["title"],
                    "act_name": c["act_name"],
                    "jurisdiction": c["jurisdiction"],
                    "section_number": c["section_number"],
                    "rule_number": c["rule_number"],
                    "verification_status": vstat,
                    "legal_status": lstat,
                    "source_url": c["source_url"],
                    "in_force_on_transaction_date": c["in_force_on_transaction_date"],
                    "reason_code": reason_code,
                    "reason_detail": reason_detail,
                    "match_score": round(sc, 4),
                }

        results = sorted(by_source.values(), key=lambda x: x["match_score"], reverse=True)
        return results[:top_k]
