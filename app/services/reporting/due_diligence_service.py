"""
Phase 10 Due-Diligence Report Service.
Orchestrates 13-section assembly, PDF/DOCX/JSON generation, versioned SQLite
persistence (DueDiligenceReport), audit logging, and export downloads.
"""

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import app.config as config
from app.database.connection import get_db_session
from app.database.models import DueDiligenceReport, utc_now
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.reporting.docx_report_generator import generate_final_docx_bytes
from app.services.reporting.pdf_report_generator import generate_final_pdf_bytes
from app.services.reporting.report_assembler import DueDiligenceReportAssembler
from app.utils.helpers import safe_json_dumps, to_json_serializable
from app.utils.validators import is_safe_path


class DueDiligenceReportService:
    """Service layer for Phase 10 Final Property Due-Diligence Report Generator."""

    @staticmethod
    def _get_output_dir() -> Path:
        d = config.STORAGE_DIR / "final_reports"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @classmethod
    def get_completeness(
        cls,
        property_id: int,
        selected_document_ids: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        return DueDiligenceReportAssembler.inspect_module_completeness(property_id, selected_document_ids)

    @classmethod
    def generate_report(
        cls,
        property_id: int,
        selected_document_ids: Optional[List[int]] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Assemble, export (PDF, DOCX, JSON), persist, and audit a versioned Due-Diligence Report."""
        with get_db_session() as session:
            prev_count = session.query(DueDiligenceReport).filter_by(property_id=property_id).count()
        version = prev_count + 1

        report = DueDiligenceReportAssembler.assemble(
            property_id=property_id,
            selected_document_ids=selected_document_ids,
            report_version=version,
        )

        pdf_bytes = generate_final_pdf_bytes(report)
        docx_bytes = generate_final_docx_bytes(report)

        uid = uuid.uuid4().hex[:8]
        out_dir = cls._get_output_dir()
        pdf_path = out_dir / f"due_diligence_prop_{property_id}_v{version}_{uid}.pdf"
        docx_path = out_dir / f"due_diligence_prop_{property_id}_v{version}_{uid}.docx"
        pdf_path.write_bytes(pdf_bytes)
        docx_path.write_bytes(docx_bytes)

        cov = report["1_report_cover"]
        exe = report["2_executive_summary"]
        comp = report["completeness"]

        with get_db_session() as session:
            rec = DueDiligenceReport(
                property_id=property_id,
                report_reference=cov["report_reference"],
                report_version=version,
                selected_document_ids=safe_json_dumps(report.get("selected_document_ids") or [], ensure_ascii=False),
                completeness_percentage=float(comp["completeness_percentage"]),
                module_status_json=safe_json_dumps(comp, ensure_ascii=False),
                assessment_status=cov["assessment_status"],
                overall_risk_category=exe["overall_risk_category"],
                report_json=safe_json_dumps(report, ensure_ascii=False),
                pdf_path=str(pdf_path),
                docx_path=str(docx_path),
                assessment_date=utc_now(),
                created_at=utc_now(),
            )
            session.add(rec)
            session.flush()
            report_id = rec.report_id
            session.commit()

        AuditService.log_action(
            action="GENERATE_DUE_DILIGENCE_REPORT",
            entity_type="PROPERTY",
            entity_id=str(property_id),
            user_id=user_id,
            details=f"Generated Final Due-Diligence Report #{report_id} (v{version}, {cov['report_reference']}, risk={exe['overall_risk_category']})",
        )
        return cls.get_report_by_id(report_id)

    @classmethod
    def _deserialize(cls, rec: DueDiligenceReport) -> Dict[str, Any]:
        return to_json_serializable({
            "report_id": rec.report_id,
            "property_id": rec.property_id,
            "report_reference": rec.report_reference,
            "report_version": rec.report_version,
            "selected_document_ids": json.loads(rec.selected_document_ids) if rec.selected_document_ids else [],
            "completeness_percentage": rec.completeness_percentage,
            "module_status": json.loads(rec.module_status_json) if rec.module_status_json else {},
            "assessment_status": rec.assessment_status,
            "overall_risk_category": rec.overall_risk_category,
            "report_json": json.loads(rec.report_json) if rec.report_json else {},
            "pdf_path": rec.pdf_path,
            "docx_path": rec.docx_path,
            "assessment_date": rec.assessment_date.isoformat() if rec.assessment_date else None,
            "created_at": rec.created_at.isoformat() if rec.created_at else None,
        })

    @classmethod
    def get_report_by_id(cls, report_id: int) -> Dict[str, Any]:
        with get_db_session() as session:
            rec = session.query(DueDiligenceReport).filter_by(report_id=report_id).first()
            if not rec:
                raise ValueError(f"DueDiligenceReport #{report_id} not found.")
            return cls._deserialize(rec)

    @classmethod
    def get_property_reports(
        cls,
        property_id: int,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if acting_role is not None or acting_user_id is not None:
            AuthService.assert_property_access(property_id, user_id=acting_user_id, role=acting_role)
        with get_db_session() as session:
            rows = (
                session.query(DueDiligenceReport)
                .filter_by(property_id=property_id)
                .order_by(DueDiligenceReport.report_version.desc(), DueDiligenceReport.report_id.desc())
                .all()
            )
            return [cls._deserialize(r) for r in rows]

    @classmethod
    def export_pdf_bytes(
        cls,
        report_id: int,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> bytes:
        data = cls.get_report_by_id(report_id)
        if acting_role is not None or acting_user_id is not None:
            AuthService.assert_property_access(data["property_id"], user_id=acting_user_id, role=acting_role)
        p = data.get("pdf_path")
        if p and Path(p).is_file() and is_safe_path(Path(p), cls._get_output_dir()):
            return Path(p).read_bytes()
        return generate_final_pdf_bytes(data["report_json"])

    @classmethod
    def export_docx_bytes(
        cls,
        report_id: int,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> bytes:
        data = cls.get_report_by_id(report_id)
        if acting_role is not None or acting_user_id is not None:
            AuthService.assert_property_access(data["property_id"], user_id=acting_user_id, role=acting_role)
        p = data.get("docx_path")
        if p and Path(p).is_file() and is_safe_path(Path(p), cls._get_output_dir()):
            return Path(p).read_bytes()
        return generate_final_docx_bytes(data["report_json"])

    @classmethod
    def export_json_str(
        cls,
        report_id: int,
        acting_user_id: Optional[int] = None,
        acting_role: Optional[str] = None,
    ) -> str:
        data = cls.get_report_by_id(report_id)
        if acting_role is not None or acting_user_id is not None:
            AuthService.assert_property_access(data["property_id"], user_id=acting_user_id, role=acting_role)
        return safe_json_dumps(data["report_json"], indent=2, ensure_ascii=False)
