"""
Government Record Verification Service (Phase 8).
Handles official file extraction, SQLite persistence (GovernmentVerification &
GovernmentVerificationEvidence), audit logging, human review updates, and report exports.
"""

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pymupdf

import app.config as config
from app.database.connection import get_db_session
from app.database.models import (
    GovernmentVerification,
    GovernmentVerificationEvidence,
    utc_now,
)
from app.services.audit_service import AuditService
from app.services.government_verification.constants import (
    ALL_VERIFICATION_STATUSES,
    GOVERNMENT_PORTAL_CATALOG,
    HUMAN_REVIEW_REQUIRED,
    PHASE8_LEGAL_SAFEGUARDS,
)
from app.services.government_verification.portal_gateway import OfficialPortalGateway
from app.services.government_verification.verification_agent import GovernmentRecordVerificationAgent
from app.utils.helpers import safe_json_dumps, to_json_serializable


class GovernmentVerificationService:
    """Service layer for Phase 8 Government Record Verification."""

    @staticmethod
    def _get_official_dir() -> Path:
        d = config.STORAGE_DIR / "official_records"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @classmethod
    def get_portal_catalog(cls) -> Dict[str, Dict[str, Any]]:
        return GOVERNMENT_PORTAL_CATALOG

    @classmethod
    def extract_official_file(cls, filename: str, file_bytes: bytes) -> Dict[str, Any]:
        """Store uploaded official PDF/TXT in isolated official_records folder and extract text/pages."""
        ext = Path(filename).suffix.lower()
        if ext not in {".pdf", ".txt"}:
            raise ValueError(f"Unsupported official record file type '{ext}'. Allowed: .pdf, .txt")
        if not file_bytes:
            raise ValueError("Uploaded official record file is empty.")

        sha256 = hashlib.sha256(file_bytes).hexdigest()
        stored_name = f"official_{uuid.uuid4().hex}{ext}"
        stored_path = cls._get_official_dir() / stored_name
        stored_path.write_bytes(file_bytes)

        raw_text = ""
        page_count = 1
        ocr_error = False

        if ext == ".txt":
            raw_text = file_bytes.decode("utf-8", errors="replace")
        else:
            doc = pymupdf.open(stream=file_bytes, filetype="pdf")
            page_count = len(doc)
            pages_txt: List[str] = []
            for idx in range(page_count):
                txt = doc.load_page(idx).get_text("text").strip()
                if len(txt) < 20:
                    try:
                        from app.services.ocr.ocr_manager import OCRManager
                        pix = doc.load_page(idx).get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0))
                        ocr_res = OCRManager.extract_text_from_image_bytes(pix.tobytes("png"))
                        txt = (ocr_res.get("text") or "").strip()
                        if (ocr_res.get("confidence") or 0) < 40:
                            ocr_error = True
                    except Exception:
                        ocr_error = True
                pages_txt.append(txt)
            doc.close()
            raw_text = "\n\n".join(pages_txt).strip()

        return {
            "stored_path": str(stored_path),
            "sha256_hash": sha256,
            "physical_page_count": page_count,
            "raw_text": raw_text,
            "ocr_error": ocr_error,
        }

    @classmethod
    def run_verification(
        cls,
        property_id: int,
        document_ids: Optional[List[int]] = None,
        official_uploads: Optional[List[Dict[str, Any]]] = None,
        authorised_connector: Optional[Callable[[str, Dict[str, Any]], Optional[Dict[str, Any]]]] = None,
        search_period_start: Optional[str] = None,
        search_period_end: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run the Phase 8 LangGraph agent and persist verification + evidence records."""
        agent_res = GovernmentRecordVerificationAgent.run(
            property_id=property_id,
            document_ids=document_ids,
            official_uploads=official_uploads,
            authorised_connector=authorised_connector,
            search_period_start=search_period_start,
            search_period_end=search_period_end,
        )

        persisted_items: List[Dict[str, Any]] = []
        with get_db_session() as session:
            for v in agent_res.get("verification_records", []):
                gv = GovernmentVerification(
                    property_id=property_id,
                    document_id=v.get("document_id"),
                    official_document_id=v.get("official_document_id"),
                    record_type=v["record_type"],
                    source_name=v["source_name"],
                    source_url=v.get("source_url"),
                    verification_method=v["verification_method"],
                    verification_status=v["verification_status"],
                    verification_date=utc_now(),
                    search_period_start=v.get("search_period_start"),
                    search_period_end=v.get("search_period_end"),
                    official_record_reference=v.get("official_record_reference"),
                    retrieved_data_json=safe_json_dumps(v.get("retrieved_data") or {}, ensure_ascii=False),
                    findings=safe_json_dumps(v.get("findings") or [], ensure_ascii=False),
                    limitations=v.get("limitations"),
                    human_review_status=v.get("human_review_status") or HUMAN_REVIEW_REQUIRED,
                    agent_trace_json=safe_json_dumps(agent_res.get("tool_execution_log", []), ensure_ascii=False),
                    report_markdown=agent_res.get("report_markdown"),
                    created_at=utc_now(),
                    updated_at=utc_now(),
                )
                session.add(gv)
                session.flush()

                ev_list: List[Dict[str, Any]] = []
                for ev in v.get("evidence_items", []):
                    ev_row = GovernmentVerificationEvidence(
                        verification_id=gv.verification_id,
                        source_document_id=ev.get("source_document_id"),
                        page_number=ev.get("page_number"),
                        field_name=ev.get("field_name"),
                        document_value=ev.get("document_value"),
                        government_record_value=ev.get("government_record_value"),
                        comparison_result=ev.get("comparison_result"),
                        evidence_text=ev.get("evidence_text"),
                        created_at=utc_now(),
                    )
                    session.add(ev_row)
                    session.flush()
                    ev_list.append(ev_row.to_dict())

                d = cls._deserialize_verification(gv, ev_list)
                persisted_items.append(d)

            session.commit()

        AuditService.log_action(
            action="GOVERNMENT_RECORD_VERIFICATION",
            entity_type="PROPERTY",
            entity_id=str(property_id),
            user_id=user_id,
            details=(
                f"Executed Phase 8 Government Record Verification: overall={agent_res['overall_status']}, "
                f"records={len(persisted_items)}, missing={len(agent_res.get('missing_records', []))}"
            ),
        )

        return to_json_serializable({
            "property_id": property_id,
            "property_profile": agent_res.get("property_profile"),
            "overall_status": agent_res["overall_status"],
            "missing_records": agent_res.get("missing_records", []),
            "required_records": agent_res.get("required_records", []),
            "verifications": persisted_items,
            "report_markdown": agent_res.get("report_markdown", ""),
            "legal_safeguards": PHASE8_LEGAL_SAFEGUARDS,
            "tool_execution_log": agent_res.get("tool_execution_log", []),
        })

    @classmethod
    def upload_and_verify_official_record(
        cls,
        property_id: int,
        record_type: str,
        filename: str,
        file_bytes: bytes,
        source_url: Optional[str] = None,
        search_period_start: Optional[str] = None,
        search_period_end: Optional[str] = None,
        explicit_fields: Optional[Dict[str, Any]] = None,
        unverified_authenticity: bool = False,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Extract an uploaded official PDF/TXT and run Phase 8 deterministic verification against property documents."""
        ext_res = cls.extract_official_file(filename, file_bytes)
        upload_payload = {
            "record_type": record_type,
            "filename": filename,
            "raw_text": ext_res["raw_text"],
            "source_url": source_url,
            "physical_page_count": ext_res["physical_page_count"],
            "ocr_error": ext_res["ocr_error"],
            "search_period_start": search_period_start,
            "search_period_end": search_period_end,
            "explicit_fields": explicit_fields or {},
            "unverified_authenticity": unverified_authenticity,
        }
        return cls.run_verification(
            property_id=property_id,
            official_uploads=[upload_payload],
            search_period_start=search_period_start,
            search_period_end=search_period_end,
            user_id=user_id,
        )

    @classmethod
    def _deserialize_verification(
        cls,
        gv: GovernmentVerification,
        ev_list: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        return {
            "verification_id": gv.verification_id,
            "property_id": gv.property_id,
            "document_id": gv.document_id,
            "official_document_id": gv.official_document_id,
            "record_type": gv.record_type,
            "source_name": gv.source_name,
            "source_url": gv.source_url,
            "verification_method": gv.verification_method,
            "verification_status": gv.verification_status,
            "verification_date": gv.verification_date.isoformat() if gv.verification_date else None,
            "search_period_start": gv.search_period_start,
            "search_period_end": gv.search_period_end,
            "official_record_reference": gv.official_record_reference,
            "retrieved_data": json.loads(gv.retrieved_data_json) if gv.retrieved_data_json else {},
            "findings": json.loads(gv.findings) if gv.findings else [],
            "limitations": gv.limitations,
            "human_review_status": gv.human_review_status,
            "reviewer_name": gv.reviewer_name,
            "reviewer_comments": gv.reviewer_comments,
            "reviewed_at": gv.reviewed_at.isoformat() if gv.reviewed_at else None,
            "report_markdown": gv.report_markdown or "",
            "evidence_items": ev_list if ev_list is not None else [e.to_dict() for e in gv.evidence_items],
        }

    @classmethod
    def get_property_verifications(cls, property_id: int) -> List[Dict[str, Any]]:
        """List all persisted GovernmentVerification records for a property."""
        with get_db_session() as session:
            rows = (
                session.query(GovernmentVerification)
                .filter_by(property_id=property_id)
                .order_by(GovernmentVerification.verification_id.desc())
                .all()
            )
            return [cls._deserialize_verification(r) for r in rows]

    @classmethod
    def update_human_review(
        cls,
        verification_id: int,
        review_status: str,
        reviewer_name: str,
        comments: str = "",
        corrected_verification_status: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Allow human counsel review and correction of a GovernmentVerification record."""
        clean_reviewer = (reviewer_name or "").strip()
        if not clean_reviewer:
            raise ValueError("Reviewer name is required.")
        allowed_rev = {"HUMAN_REVIEW_REQUIRED", "REVIEWED_BY_COUNSEL", "DISPUTED_FLAGGED", "CORRECTED_BY_COUNSEL"}
        if review_status not in allowed_rev:
            raise ValueError(f"Unsupported review_status '{review_status}'.")
        if corrected_verification_status and corrected_verification_status not in ALL_VERIFICATION_STATUSES:
            raise ValueError(f"Invalid verification status '{corrected_verification_status}'.")

        with get_db_session() as session:
            gv = session.query(GovernmentVerification).filter_by(verification_id=verification_id).first()
            if not gv:
                raise ValueError(f"GovernmentVerification #{verification_id} not found.")
            gv.human_review_status = review_status
            gv.reviewer_name = clean_reviewer
            gv.reviewer_comments = (comments or "").strip()
            gv.reviewed_at = utc_now()
            if corrected_verification_status:
                gv.verification_status = corrected_verification_status
            gv.updated_at = utc_now()
            session.commit()
            res = cls._deserialize_verification(gv)

        AuditService.log_action(
            action="GOVERNMENT_VERIFICATION_REVIEWED",
            entity_type="GOVERNMENT_VERIFICATION",
            entity_id=str(verification_id),
            user_id=user_id,
            details=f"Reviewer '{clean_reviewer}' recorded {review_status} (status={res['verification_status']}): {comments}",
        )
        return res

    @classmethod
    def build_export_payload(cls, property_id: int) -> Dict[str, Any]:
        """Assemble downloadable JSON and Markdown summary from persisted verifications."""
        items = cls.get_property_verifications(property_id)
        md = items[0]["report_markdown"] if items and items[0].get("report_markdown") else "# Government Record Verification Report\nNo verifications recorded yet."
        return to_json_serializable({
            "property_id": property_id,
            "generated_at": utc_now(),
            "verifications_count": len(items),
            "verifications": items,
            "legal_safeguards": PHASE8_LEGAL_SAFEGUARDS,
            "report_markdown": md,
        })

    @classmethod
    def export_report_json(cls, property_id: int) -> str:
        return safe_json_dumps(cls.build_export_payload(property_id), indent=2, ensure_ascii=False)
