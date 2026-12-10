"""
Property Legal Validity & Document Authenticity Assessment Service.
Orchestrates LangGraph agent runs, SQLite persistence, human counsel review,
independent official verification logging, and Markdown/JSON report exports.
"""

import json
from typing import Any, Dict, List, Optional

from app.database.connection import get_db_session
from app.database.models import (
    Document,
    DocumentOfficialVerification,
    PropertyAssessment,
    utc_now,
)
from app.services.audit_service import AuditService
from app.services.assessment.assessment_agent import PropertyAssessmentAgent
from app.utils.helpers import safe_json_dumps, to_json_serializable


class PropertyAssessmentService:
    """Service layer for Phase 8 Property Legal Validity & Document Authenticity Assessment."""

    @classmethod
    def run_assessment(cls, property_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        """Run the LangGraph Assessment Agent and persist the structured report to SQLite."""
        agent_res = PropertyAssessmentAgent.run(property_id)

        with get_db_session() as session:
            rec = PropertyAssessment(
                property_id=property_id,
                primary_category=agent_res["primary_category"],
                assessment_categories=json.dumps(agent_res["assessment_categories"], ensure_ascii=False),
                registration_verification_status=agent_res["registration_verification_status"],
                document_inventory_json=safe_json_dumps(agent_res["inventory"], ensure_ascii=False),
                authenticity_results_json=safe_json_dumps(agent_res["authenticity_findings"], ensure_ascii=False),
                consistency_results_json=safe_json_dumps(agent_res["consistency_results"], ensure_ascii=False),
                findings_json=safe_json_dumps(agent_res["all_findings"], ensure_ascii=False),
                missing_documents_json=safe_json_dumps(agent_res["missing_documents"], ensure_ascii=False),
                report_json=safe_json_dumps(agent_res["report_json"], ensure_ascii=False),
                report_markdown=agent_res["report_markdown"],
                legal_safeguards_json=safe_json_dumps(agent_res["report_json"].get("legal_safeguards", []), ensure_ascii=False),
                human_review_status="AI_ASSESSMENT_PENDING_COUNSEL_REVIEW",
                created_at=utc_now(),
                updated_at=utc_now(),
            )
            session.add(rec)
            session.flush()
            assessment_id = rec.assessment_id
            session.commit()

        AuditService.log_action(
            action="PROPERTY_VALIDITY_ASSESSMENT",
            entity_type="PROPERTY",
            entity_id=str(property_id),
            user_id=user_id,
            details=(
                f"Assessment #{assessment_id}: primary={agent_res['primary_category']}, "
                f"categories={agent_res['assessment_categories']}, findings={len(agent_res['all_findings'])}"
            ),
        )

        return {
            "assessment_id": assessment_id,
            "property_id": property_id,
            "primary_category": agent_res["primary_category"],
            "assessment_categories": agent_res["assessment_categories"],
            "registration_verification_status": agent_res["registration_verification_status"],
            "inventory": agent_res["inventory"],
            "findings": agent_res["all_findings"],
            "missing_documents": agent_res["missing_documents"],
            "consistency_results": agent_res["consistency_results"],
            "report_json": to_json_serializable(agent_res["report_json"]),
            "report_markdown": agent_res["report_markdown"],
            "legal_safeguards": agent_res["report_json"].get("legal_safeguards", []),
            "human_review_status": "AI_ASSESSMENT_PENDING_COUNSEL_REVIEW",
            "tool_execution_log": agent_res.get("tool_execution_log", []),
        }

    @classmethod
    def get_latest_assessment(cls, property_id: int) -> Optional[Dict[str, Any]]:
        """Retrieve the most recent persisted assessment for a property."""
        with get_db_session() as session:
            rec = (
                session.query(PropertyAssessment)
                .filter_by(property_id=property_id)
                .order_by(PropertyAssessment.assessment_id.desc())
                .first()
            )
            if not rec:
                return None
            return cls._deserialize_record(rec)

    @classmethod
    def _deserialize_record(cls, rec: PropertyAssessment) -> Dict[str, Any]:
        return {
            "assessment_id": rec.assessment_id,
            "property_id": rec.property_id,
            "primary_category": rec.primary_category,
            "assessment_categories": json.loads(rec.assessment_categories) if rec.assessment_categories else [],
            "registration_verification_status": rec.registration_verification_status,
            "inventory": json.loads(rec.document_inventory_json) if rec.document_inventory_json else [],
            "authenticity_findings": json.loads(rec.authenticity_results_json) if rec.authenticity_results_json else [],
            "consistency_results": json.loads(rec.consistency_results_json) if rec.consistency_results_json else [],
            "findings": json.loads(rec.findings_json) if rec.findings_json else [],
            "missing_documents": json.loads(rec.missing_documents_json) if rec.missing_documents_json else [],
            "report_json": json.loads(rec.report_json) if rec.report_json else {},
            "report_markdown": rec.report_markdown or "",
            "legal_safeguards": json.loads(rec.legal_safeguards_json) if rec.legal_safeguards_json else [],
            "human_review_status": rec.human_review_status,
            "reviewer_name": rec.reviewer_name,
            "review_comments": rec.review_comments,
            "reviewed_at": rec.reviewed_at.isoformat() if rec.reviewed_at else None,
            "created_at": rec.created_at.isoformat() if rec.created_at else None,
        }

    @classmethod
    def update_human_review(
        cls,
        assessment_id: int,
        review_status: str,
        reviewer_name: str,
        comments: str = "",
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Record human counsel review decision on an AI assessment (never auto-approved)."""
        clean_reviewer = (reviewer_name or "").strip()
        if not clean_reviewer:
            raise ValueError("Reviewer name is required for human legal review.")
        allowed = {
            "AI_ASSESSMENT_PENDING_COUNSEL_REVIEW",
            "REVIEWED_BY_COUNSEL",
            "ESCALATED_FOR_OFFICIAL_VERIFICATION",
            "ADDITIONAL_DOCUMENTS_REQUESTED",
        }
        if review_status not in allowed:
            raise ValueError(f"Invalid review status '{review_status}'.")

        with get_db_session() as session:
            rec = session.query(PropertyAssessment).filter_by(assessment_id=assessment_id).first()
            if not rec:
                raise ValueError(f"PropertyAssessment #{assessment_id} not found.")
            rec.human_review_status = review_status
            rec.reviewer_name = clean_reviewer
            rec.review_comments = (comments or "").strip()
            rec.reviewed_at = utc_now()
            rec.updated_at = utc_now()
            # Keep per-finding human_review_status aligned
            if rec.findings_json:
                findings = json.loads(rec.findings_json)
                for f in findings:
                    f["human_review_status"] = review_status
                rec.findings_json = json.dumps(findings, ensure_ascii=False)
            session.commit()
            res = cls._deserialize_record(rec)

        AuditService.log_action(
            action="ASSESSMENT_HUMAN_REVIEW",
            entity_type="PROPERTY_ASSESSMENT",
            entity_id=str(assessment_id),
            user_id=user_id,
            details=f"Reviewer '{clean_reviewer}' updated status to {review_status}: {comments}",
        )
        return res

    @classmethod
    def record_official_verification(
        cls,
        property_id: int,
        document_id: int,
        official_source_name: str,
        official_reference_number: str,
        verification_status: str,
        verified_by: str,
        notes: str = "",
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Record an explicit external/official portal verification result (never fabricated by AI)."""
        allowed = {"OFFICIAL_VERIFIED", "OFFICIAL VERIFICATION PENDING", "OFFICIAL_MISMATCH"}
        if verification_status not in allowed:
            raise ValueError(f"Invalid official verification status '{verification_status}'.")
        if not (official_source_name or "").strip() or not (verified_by or "").strip():
            raise ValueError("Official source name and verifying officer/counsel name are required.")

        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id, property_id=property_id).first()
            if not doc:
                raise ValueError(f"Document #{document_id} for Property #{property_id} not found.")
            rec = DocumentOfficialVerification(
                property_id=property_id,
                document_id=document_id,
                official_source_name=official_source_name.strip(),
                official_reference_number=(official_reference_number or "").strip() or None,
                verification_status=verification_status,
                verified_by=verified_by.strip(),
                verification_notes=(notes or "").strip() or None,
                verified_at=utc_now() if verification_status != "OFFICIAL VERIFICATION PENDING" else None,
                created_at=utc_now(),
                updated_at=utc_now(),
            )
            session.add(rec)
            session.commit()
            res = rec.to_dict()

        AuditService.log_action(
            action="RECORD_OFFICIAL_DOC_VERIFICATION",
            entity_type="DOCUMENT",
            entity_id=str(document_id),
            user_id=user_id,
            details=f"Official verification via '{official_source_name}': {verification_status} (Ref: {official_reference_number})",
        )
        return res

    @classmethod
    def export_report_json(cls, assessment_id: int) -> str:
        with get_db_session() as session:
            rec = session.query(PropertyAssessment).filter_by(assessment_id=assessment_id).first()
            if not rec:
                raise ValueError(f"PropertyAssessment #{assessment_id} not found.")
            return safe_json_dumps(cls._deserialize_record(rec)["report_json"], indent=2, ensure_ascii=False)
