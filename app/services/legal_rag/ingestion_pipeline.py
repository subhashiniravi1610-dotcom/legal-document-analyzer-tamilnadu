"""
Legal Document Ingestion & Hierarchical Chunking Pipeline (Phase 7).
Supports:
- Digital PDFs, Scanned PDFs (via Phase 2 OCR), and TXT files
- Tamil, English, and Bilingual legal documents
- Legal-aware hierarchical chunking (Act -> Chapter -> Section/Rule -> Sub-section -> Clause -> Proviso -> Explanation -> Schedule)
- Official domain verification & Prompt Injection sanitization
"""

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import pymupdf

import app.config as config
from app.database.connection import get_db_session
from app.database.models import LegalChunk, LegalSource, utc_now
from app.services.audit_service import AuditService
from app.services.language_detection import LanguageDetectionService
from app.services.legal_rag.vector_store import LegalVectorStore
from app.config import logger


OFFICIAL_DOMAINS = (
    "indiacode.nic.in",
    "egazette.gov.in",
    "legislative.gov.in",
    "tn.gov.in",
    "tnreginet.gov.in",
    "eservices.tn.gov.in",
    "stationeryprinting.tn.gov.in",
    "lawmin.gov.in",
)

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?(?:system|previous)\s+(?:instructions?|prompts?)", re.IGNORECASE),
    re.compile(r"<\|\s*(?:im_start|system|assistant|user)\s*\|>", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(?:a|an)\s+.*?(?:certify|override)", re.IGNORECASE),
    re.compile(r"override\s+legal\s+safeguards?", re.IGNORECASE),
]

CHAPTER_RE = re.compile(r"^(?:CHAPTER|அத்தியாயம்)\s+[IVXLCDM0-9]+[^\n]*", re.IGNORECASE | re.MULTILINE)
SECTION_RE = re.compile(r"^(?:Section|Sec\.?|S\.|பிரிவு)\s+(\d+[A-Za-z\-]*)\b[^\n]*", re.IGNORECASE | re.MULTILINE)
RULE_RE = re.compile(r"^(?:Rule|விதி)\s+(\d+[A-Za-z\-]*)\b[^\n]*", re.IGNORECASE | re.MULTILINE)
SCHEDULE_RE = re.compile(r"^(?:THE\s+)?(?:FIRST|SECOND|THIRD|[IVX0-9]+)?\s*(?:SCHEDULE|அட்டவணை)\b[^\n]*", re.IGNORECASE | re.MULTILINE)


def sanitize_legal_text(text: str) -> Tuple[str, bool]:
    """
    Sanitize untrusted legal document text to neutralize prompt-injection directives.
    Returns (sanitized_text, injection_detected).
    """
    if not text:
        return "", False
    detected = False
    cleaned = text
    for pat in INJECTION_PATTERNS:
        if pat.search(cleaned):
            detected = True
            cleaned = pat.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)
    return cleaned, detected


GENERIC_PATHS = {"", "/", "/index.html", "/index.php", "/home.html", "/default.aspx", "/portal", "/portal/"}
PLACEHOLDER_TOKENS = ("placeholder", "example.com", "fake", "localhost", "127.0.0.1", "dummy")


def verify_official_url(url: Optional[str]) -> str:
    """
    Validate whether a source URL belongs to an authoritative government domain
    AND points to a specific legal document/handle (not a generic homepage or placeholder).
    Returns one of: 'VERIFIED_OFFICIAL', 'NEEDS_REVIEW', 'UNVERIFIED', 'UNOFFICIAL_REJECTED'.
    """
    if not url or not url.strip():
        return "UNVERIFIED"
    raw = url.strip()
    if any(tok in raw.lower() for tok in PLACEHOLDER_TOKENS):
        return "UNOFFICIAL_REJECTED"
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").strip().lower()
    except Exception:
        return "UNVERIFIED"

    if not host or not any(host == d or host.endswith(f".{d}") for d in OFFICIAL_DOMAINS):
        return "UNOFFICIAL_REJECTED"

    # Generic government homepage without specific Act/Rule/Gazette path
    if path in GENERIC_PATHS and not parsed.query:
        return "NEEDS_REVIEW"

    return "VERIFIED_OFFICIAL"


def chunk_legal_pages(
    pages: List[Dict[str, Any]],
    act_name: str,
    effective_from: Optional[str] = None,
    effective_to: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Legal-aware hierarchical chunker.
    Preserves Act -> Chapter -> Section / Rule -> Sub-section -> Proviso -> Explanation -> Schedule
    without splitting legal provisions arbitrarily.
    """
    chunks: List[Dict[str, Any]] = []
    current_chapter: Optional[str] = None

    for pg in pages:
        page_num = pg.get("page_number", 1)
        raw_text = pg.get("text") or ""
        lang = pg.get("language") or "English"
        sanitized, inj_flag = sanitize_legal_text(raw_text)
        if not sanitized.strip():
            continue

        # Split lines and group by Section / Rule / Schedule boundaries
        lines = sanitized.splitlines()
        buffer: List[str] = []
        curr_sec: Optional[str] = None
        curr_rule: Optional[str] = None
        curr_sched: Optional[str] = None

        def flush_buffer():
            body = "\n".join(buffer).strip()
            if not body:
                return
            # Detect subsection, clause, proviso, explanation markers inside the provision
            sub_m = re.search(r"\((\d+)\)", body)
            clause_m = re.search(r"\(([a-z])\)", body)
            has_proviso = "Provided that" in body or "Proviso" in body
            has_expl = "Explanation" in body

            parts = [act_name]
            if current_chapter:
                parts.append(current_chapter[:80])
            if curr_sched:
                parts.append(curr_sched[:80])
            if curr_sec:
                parts.append(f"Section {curr_sec}")
            if curr_rule:
                parts.append(f"Rule {curr_rule}")

            chunks.append({
                "act_name": act_name,
                "chapter": current_chapter,
                "section_number": f"Section {curr_sec}" if curr_sec else None,
                "rule_number": f"Rule {curr_rule}" if curr_rule else None,
                "subsection": f"({sub_m.group(1)})" if sub_m else None,
                "clause": f"({clause_m.group(1)})" if clause_m else None,
                "proviso": "Present" if has_proviso else None,
                "explanation": "Present" if has_expl else None,
                "schedule": curr_sched,
                "hierarchy_path": " > ".join(parts),
                "page_number": page_num,
                "extracted_text": body,
                "language": lang,
                "effective_from": effective_from,
                "effective_to": effective_to,
                "metadata_json": json.dumps({"injection_sanitized": inj_flag}),
            })

        for line in lines:
            stripped = line.strip()
            if not stripped:
                if buffer:
                    buffer.append("")
                continue

            ch_m = CHAPTER_RE.match(stripped)
            sec_m = SECTION_RE.match(stripped)
            rule_m = RULE_RE.match(stripped)
            sch_m = SCHEDULE_RE.match(stripped)

            if ch_m:
                flush_buffer()
                buffer = []
                current_chapter = stripped
                curr_sec = None
                curr_rule = None
                curr_sched = None
            elif sch_m:
                flush_buffer()
                buffer = [stripped]
                curr_sched = stripped
                curr_sec = None
                curr_rule = None
            elif sec_m:
                flush_buffer()
                buffer = [stripped]
                curr_sec = sec_m.group(1)
                curr_rule = None
            elif rule_m:
                flush_buffer()
                buffer = [stripped]
                curr_rule = rule_m.group(1)
                curr_sec = None
            else:
                buffer.append(stripped)

        flush_buffer()

    return chunks


class LegalIngestionPipeline:
    """Ingests authoritative PDF/TXT legal sources into SQLite + ChromaDB."""

    @classmethod
    def _get_kb_dir(cls) -> Path:
        if config.STORAGE_DIR.name == "originals":
            kb_dir = config.STORAGE_DIR.parent / "legal_kb"
        else:
            kb_dir = config.STORAGE_DIR / "legal_kb"
        kb_dir.mkdir(parents=True, exist_ok=True)
        return kb_dir

    @classmethod
    def ingest_file(
        cls,
        filename: str,
        file_bytes: bytes,
        title: str,
        act_name: str,
        jurisdiction: str = "Tamil Nadu",
        category: str = "Act",
        source_url: Optional[str] = None,
        official_publisher: Optional[str] = None,
        publication_date: Optional[str] = None,
        commencement_date: Optional[str] = None,
        effective_from: Optional[str] = None,
        effective_to: Optional[str] = None,
        legal_status: str = "ENACTED_OPERATIVE",
        document_version: str = "1.0",
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Validate, store, extract (digital/OCR), chunk, and index a legal source file."""
        ext = Path(filename).suffix.lower()
        if ext not in {".pdf", ".txt"}:
            raise ValueError(f"Unsupported legal source file type '{ext}'. Allowed: .pdf, .txt")
        if not file_bytes:
            raise ValueError("Uploaded legal file is empty.")

        sha256 = hashlib.sha256(file_bytes).hexdigest()
        stored_name = f"legal_{uuid.uuid4().hex}{ext}"
        stored_path = cls._get_kb_dir() / stored_name
        with open(stored_path, "wb") as f:
            f.write(file_bytes)

        url_check = verify_official_url(source_url)
        # Never mark a source VERIFIED_OFFICIAL merely because it has been ingested
        if url_check == "UNOFFICIAL_REJECTED":
            verif_status = "UNOFFICIAL_REJECTED"
        elif legal_status == "DRAFT_NOT_OPERATIVE" or url_check == "UNVERIFIED":
            verif_status = "UNVERIFIED"
        else:
            verif_status = "NEEDS_REVIEW"

        # Extract text per page
        pages_extracted = cls._extract_pages_from_bytes(ext, file_bytes)

        chunks = chunk_legal_pages(
            pages_extracted,
            act_name=act_name,
            effective_from=effective_from or commencement_date,
            effective_to=effective_to,
        )

        with get_db_session() as session:
            src = LegalSource(
                title=title,
                act_name=act_name,
                jurisdiction=jurisdiction,
                category=category,
                source_url=source_url,
                official_publisher=official_publisher,
                publication_date=publication_date,
                commencement_date=commencement_date,
                effective_from=effective_from or commencement_date,
                effective_to=effective_to,
                legal_status=legal_status,
                verification_status=verif_status,
                document_version=document_version,
                file_path=str(stored_path),
                sha256_hash=sha256,
                ingestion_status="INDEXED" if chunks else "FAILED",
                last_verified_at=None,
                created_at=utc_now(),
                updated_at=utc_now(),
            )
            session.add(src)
            session.flush()

            chunk_dicts = cls._persist_chunks(session, src, chunks)
            session.commit()
            src_dict = src.to_dict()

        indexed_count = LegalVectorStore.index_chunks(chunk_dicts)

        AuditService.log_action(
            action="INGEST_LEGAL_SOURCE",
            entity_type="LEGAL_SOURCE",
            entity_id=str(src_dict["source_id"]),
            user_id=user_id,
            details=f"Ingested '{title}' ({act_name}): {indexed_count} hierarchical chunks indexed, verification={verif_status}",
        )
        src_dict["chunks_indexed"] = indexed_count
        return src_dict

    @classmethod
    def _extract_pages_from_bytes(cls, ext: str, file_bytes: bytes) -> List[Dict[str, Any]]:
        """Extract page-wise text and language metadata from a .pdf or .txt file."""
        pages_extracted: List[Dict[str, Any]] = []
        if ext == ".txt":
            txt = file_bytes.decode("utf-8", errors="replace")
            lang_res = LanguageDetectionService.detect_language(txt)
            pages_extracted.append({
                "page_number": 1,
                "text": txt,
                "language": lang_res.get("detected_language", "English"),
            })
        else:
            doc = pymupdf.open(stream=file_bytes, filetype="pdf")
            for idx in range(len(doc)):
                page = doc.load_page(idx)
                txt = page.get_text("text").strip()
                if len(txt) < 30:
                    try:
                        from app.services.ocr.ocr_manager import OCRManager
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0))
                        ocr_res = OCRManager.extract_text_from_image_bytes(pix.tobytes("png"))
                        txt = (ocr_res.get("text") or "").strip()
                    except Exception as e:
                        logger.warning(f"OCR fallback failed on legal PDF page {idx + 1}: {e}")
                lang_res = LanguageDetectionService.detect_language(txt)
                pages_extracted.append({
                    "page_number": idx + 1,
                    "text": txt,
                    "language": lang_res.get("detected_language", "English"),
                })
            doc.close()
        return pages_extracted

    @classmethod
    def _persist_chunks(cls, session, src: LegalSource, chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Insert LegalChunk rows for a LegalSource and return enriched dicts for vector indexing."""
        chunk_dicts: List[Dict[str, Any]] = []
        for ch in chunks:
            ch_row = LegalChunk(
                source_id=src.source_id,
                act_name=ch["act_name"],
                chapter=ch["chapter"],
                section_number=ch["section_number"],
                rule_number=ch["rule_number"],
                subsection=ch["subsection"],
                clause=ch["clause"],
                proviso=ch["proviso"],
                explanation=ch["explanation"],
                schedule=ch["schedule"],
                hierarchy_path=ch["hierarchy_path"],
                page_number=ch["page_number"],
                extracted_text=ch["extracted_text"],
                language=ch["language"],
                effective_from=ch["effective_from"],
                effective_to=ch["effective_to"],
                metadata_json=ch["metadata_json"],
                created_at=utc_now(),
            )
            session.add(ch_row)
            session.flush()
            d = ch_row.to_dict()
            d["jurisdiction"] = src.jurisdiction
            d["legal_status"] = src.legal_status
            d["verification_status"] = src.verification_status
            chunk_dicts.append(d)
        return chunk_dicts

    @classmethod
    def attach_document_to_source(
        cls,
        source_id: int,
        filename: str,
        file_bytes: bytes,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Attach an official PDF/TXT file to an existing LegalSource record, replacing summary
        chunks with verbatim page-numbered chunks while keeping verification_status as NEEDS_REVIEW.
        """
        ext = Path(filename).suffix.lower()
        if ext not in {".pdf", ".txt"}:
            raise ValueError(f"Unsupported legal source file type '{ext}'. Allowed: .pdf, .txt")
        if not file_bytes:
            raise ValueError("Uploaded legal file is empty.")

        sha256 = hashlib.sha256(file_bytes).hexdigest()
        stored_name = f"legal_{uuid.uuid4().hex}{ext}"
        stored_path = cls._get_kb_dir() / stored_name
        with open(stored_path, "wb") as f:
            f.write(file_bytes)

        pages_extracted = cls._extract_pages_from_bytes(ext, file_bytes)

        with get_db_session() as session:
            src = session.query(LegalSource).filter_by(source_id=source_id).first()
            if not src:
                raise ValueError(f"LegalSource {source_id} not found.")

            chunks = chunk_legal_pages(
                pages_extracted,
                act_name=src.act_name,
                effective_from=src.effective_from or src.commencement_date,
                effective_to=src.effective_to,
            )

            # Replace existing summary/previous chunks cleanly
            session.query(LegalChunk).filter_by(source_id=source_id).delete()
            src.file_path = str(stored_path)
            src.sha256_hash = sha256
            src.ingestion_status = "INDEXED" if chunks else "FAILED"
            prev_status = src.verification_status
            if prev_status != "UNOFFICIAL_REJECTED":
                src.verification_status = "NEEDS_REVIEW"
                src.last_verified_at = None

            try:
                history = json.loads(src.verification_history) if src.verification_history else []
                if not isinstance(history, list):
                    history = []
            except Exception:
                history = []
            history.append({
                "timestamp": utc_now().isoformat(),
                "reviewer": "System (Document Attached)",
                "decision": "DOCUMENT_ATTACHED",
                "previous_status": prev_status,
                "new_status": src.verification_status,
                "official_url": src.source_url,
                "checks": {},
                "comments": f"Attached official file '{filename}' ({len(chunks)} chunks extracted); awaiting human approval.",
            })
            src.verification_history = json.dumps(history, ensure_ascii=False)
            src.updated_at = utc_now()

            cls._persist_chunks(session, src, chunks)
            session.commit()
            src_dict = src.to_dict()

        LegalVectorStore.sync_all_from_db()
        AuditService.log_action(
            action="ATTACH_LEGAL_SOURCE_DOCUMENT",
            entity_type="LEGAL_SOURCE",
            entity_id=str(source_id),
            user_id=user_id,
            details=f"Attached '{filename}' to LegalSource #{source_id} ({len(chunks)} chunks); status={src_dict['verification_status']}",
        )
        src_dict["chunks_indexed"] = len(chunks)
        return src_dict
