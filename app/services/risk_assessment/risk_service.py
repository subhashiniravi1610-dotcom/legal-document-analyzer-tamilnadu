"""
Phase 9 Property Legal Risk Assessment Service.
Handles execution, SQLite persistence (PropertyRiskAssessment, PropertyRiskFinding,
RiskEvidence, RiskReviewHistory), non-destructive human counsel review, audit logging,
and JSON + PDF report exports.
"""

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import app.config as config
from app.database.connection import get_db_session
from app.database.models import (
    PropertyRiskAssessment,
    PropertyRiskFinding,
    RiskEvidence,
    RiskReviewHistory,
    utc_now,
)
from app.services.audit_service import AuditService
from app.services.risk_assessment.constants import PHASE9_LEGAL_SAFEGUARDS
from app.services.risk_assessment.pdf_exporter import generate_risk_report_pdf_bytes
from app.services.risk_assessment.risk_agent import PropertyLegalRiskAgent
from app.utils.helpers import safe_json_dumps, to_json_serializable


class PropertyRiskAssessmentService:
    """Service layer for Phase 9 Property Legal Risk Assessment & Fraud Detection."""

    @staticmethod
    def _get_reports_dir() -> Path:
        d = config.STORAGE_DIR / "risk_reports"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @classmethod
    def run_risk_assessment(
        cls,
        property_id: int,
        custom_weights: Optional[Dict[str, float]] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Run Phase 9 LangGraph Agent, persist findings/evidence/review history, and generate PDF/JSON reports."""
        agent_res = PropertyLegalRiskAgent.run(property_id=property_id, custom_weights=custom_weights)
        scoring = agent_res["scoring_result"]
        report_json = agent_res["report_json"]
        pdf_bytes = generate_risk_report_pdf_bytes(report_json)

        pdf_filename = f"risk_report_prop_{property_id}_{uuid.uuid4().hex[:8]}.pdf"
        pdf_path = cls._get_reports_dir() / pdf_filename
        pdf_path.write_bytes(pdf_bytes)

        with get_db_session() as session:
            ra = PropertyRiskAssessment(
                property_id=property_id,
                overall_risk_category=scoring["overall_risk_category"],
                risk_score=float(scoring["risk_score"]),
                confidence_level=scoring["confidence_level"],
                scoring_methodology_json=safe_json_dumps({
                    **scoring["scoring_methodology"],
                    "discrepancy_risk_score": scoring.get("discrepancy_risk_score", scoring["risk_score"]),
                    "documentation_gap_score": scoring.get("documentation_gap_score", 0.0),
                    "confidence_explanation": scoring.get("confidence_explanation", ""),
                    "factor_breakdown": scoring["factor_breakdown"],
                }, ensure_ascii=False),
                seller_ownership_assessment_json=safe_json_dumps(agent_res["seller_assessment"], ensure_ascii=False),
                legal_research_findings_json=safe_json_dumps(agent_res["legal_evaluation"], ensure_ascii=False),
                gov_verification_summary_json=safe_json_dumps(report_json["4_government_verification_results"], ensure_ascii=False),
                missing_documents_json=safe_json_dumps(agent_res["missing_documents"], ensure_ascii=False),
                report_json=safe_json_dumps(report_json, ensure_ascii=False),
                report_markdown=agent_res["report_markdown"],
                report_pdf_path=str(pdf_path),
                human_review_status="PENDING_COUNSEL_REVIEW",
                assessment_date=utc_now(),
                created_at=utc_now(),
                updated_at=utc_now(),
            )
            session.add(ra)
            session.flush()

            persisted_findings: List[Dict[str, Any]] = []
            for f in agent_res["raw_findings"]:
                rf = PropertyRiskFinding(
                    risk_assessment_id=ra.risk_assessment_id,
                    property_id=property_id,
                    risk_category=f["risk_category"],
                    factor_key=f["factor_key"],
                    weight_applied=float(f.get("weight_applied", 0.0)),
                    risk_description=f["risk_description"],
                    supporting_evidence=f.get("supporting_evidence"),
                    document_name=f.get("document_name"),
                    page_number=str(f.get("page_number") or "N/A"),
                    related_record=f.get("related_record"),
                    applicable_legal_provision=f.get("applicable_legal_provision"),
                    reason_for_concern=f.get("reason_for_concern"),
                    potential_implications=f.get("potential_implications"),
                    recommended_action=f.get("recommended_action"),
                    is_fraud_authenticity_indicator=bool(f.get("is_fraud_authenticity_indicator", False)),
                    human_review_status="AI_OBSERVATION_PENDING_REVIEW",
                    created_at=utc_now(),
                    updated_at=utc_now(),
                )
                session.add(rf)
                session.flush()

                evs: List[Dict[str, Any]] = []
                for ev in f.get("evidences", []):
                    re_row = RiskEvidence(
                        finding_id=rf.finding_id,
                        source_phase=ev.get("source_phase") or "PHASE_9_SYNTHESIS",
                        document_id=ev.get("document_id"),
                        document_name=ev.get("document_name"),
                        page_number=ev.get("page_number") if isinstance(ev.get("page_number"), int) else None,
                        evidence_excerpt=ev.get("evidence_excerpt"),
                        source_reference=ev.get("source_reference"),
                        created_at=utc_now(),
                    )
                    session.add(re_row)
                    session.flush()
                    evs.append(re_row.to_dict())

                fd = rf.to_dict()
                fd["evidences"] = evs
                persisted_findings.append(fd)

            # Initial audit history entry
            session.add(RiskReviewHistory(
                risk_assessment_id=ra.risk_assessment_id,
                finding_id=None,
                reviewer_name="System (Phase 9 Agent)",
                decision="ASSESSMENT_CREATED",
                previous_status=None,
                new_status="PENDING_COUNSEL_REVIEW",
                comments=f"Generated assessment: {scoring['overall_risk_category']} (score={scoring['risk_score']}/100).",
                created_at=utc_now(),
            ))
            session.commit()
            ra_id = ra.risk_assessment_id

        AuditService.log_action(
            action="PROPERTY_RISK_ASSESSMENT",
            entity_type="PROPERTY",
            entity_id=str(property_id),
            user_id=user_id,
            details=f"Risk Assessment #{ra_id}: {scoring['overall_risk_category']} (score={scoring['risk_score']}, findings={len(persisted_findings)})",
        )

        return cls.get_assessment_by_id(ra_id)

    @classmethod
    def _deserialize_assessment(cls, ra: PropertyRiskAssessment) -> Dict[str, Any]:
        findings = []
        for rf in ra.risk_findings:
            fd = rf.to_dict()
            fd["evidences"] = [ev.to_dict() for ev in rf.evidences]
            findings.append(fd)

        return to_json_serializable({
            "risk_assessment_id": ra.risk_assessment_id,
            "property_id": ra.property_id,
            "overall_risk_category": ra.overall_risk_category,
            "risk_score": ra.risk_score,
            "confidence_level": ra.confidence_level,
            "scoring_methodology": json.loads(ra.scoring_methodology_json) if ra.scoring_methodology_json else {},
            "seller_ownership_assessment": json.loads(ra.seller_ownership_assessment_json) if ra.seller_ownership_assessment_json else {},
            "legal_research_findings": json.loads(ra.legal_research_findings_json) if ra.legal_research_findings_json else {},
            "gov_verification_summary": json.loads(ra.gov_verification_summary_json) if ra.gov_verification_summary_json else {},
            "missing_documents": json.loads(ra.missing_documents_json) if ra.missing_documents_json else [],
            "report_json": json.loads(ra.report_json) if ra.report_json else {},
            "report_markdown": ra.report_markdown or "",
            "report_pdf_path": ra.report_pdf_path,
            "human_review_status": ra.human_review_status,
            "assessment_date": ra.assessment_date.isoformat() if ra.assessment_date else None,
            "findings": findings,
            "review_history": [rh.to_dict() for rh in ra.review_history],
            "legal_safeguards": PHASE9_LEGAL_SAFEGUARDS,
        })

    @classmethod
    def get_assessment_by_id(cls, risk_assessment_id: int) -> Dict[str, Any]:
        with get_db_session() as session:
            ra = session.query(PropertyRiskAssessment).filter_by(risk_assessment_id=risk_assessment_id).first()
            if not ra:
                raise ValueError(f"PropertyRiskAssessment #{risk_assessment_id} not found.")
            return cls._deserialize_assessment(ra)

    @classmethod
    def get_latest_assessment(cls, property_id: int) -> Optional[Dict[str, Any]]:
        with get_db_session() as session:
            ra = (
                session.query(PropertyRiskAssessment)
                .filter_by(property_id=property_id)
                .order_by(PropertyRiskAssessment.risk_assessment_id.desc())
                .first()
            )
            return cls._deserialize_assessment(ra) if ra else None

    @classmethod
    def review_finding(
        cls,
        finding_id: int,
        reviewer_name: str,
        decision: str,
        comments: str = "",
        added_evidence_text: str = "",
        added_evidence_ref: str = "",
        corrected_data: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Human Counsel review of a risk finding.
        Preserves original documents and prior findings while logging immutable RiskReviewHistory.
        Decisions: CONFIRM_FINDING, REJECT_FINDING, ADD_EVIDENCE, CORRECT_DATA, MARK_UNRESOLVED.
        """
        clean_reviewer = (reviewer_name or "").strip()
        if not clean_reviewer:
            raise ValueError("Reviewer name is required.")

        decision_map = {
            "CONFIRM_FINDING": "CONFIRMED_BY_COUNSEL",
            "REJECT_FINDING": "REJECTED_BY_COUNSEL",
            "MARK_UNRESOLVED": "UNRESOLVED_ISSUE",
            "ADD_EVIDENCE": "CONFIRMED_BY_COUNSEL",
            "CORRECT_DATA": "CORRECTED_BY_COUNSEL",
        }
        norm_dec = (decision or "").strip().upper()
        if norm_dec not in decision_map:
            raise ValueError(f"Unsupported review decision '{decision}'.")

        with get_db_session() as session:
            rf = session.query(PropertyRiskFinding).filter_by(finding_id=finding_id).first()
            if not rf:
                raise ValueError(f"PropertyRiskFinding #{finding_id} not found.")
            prev_status = rf.human_review_status
            new_status = decision_map[norm_dec] if norm_dec != "ADD_EVIDENCE" else prev_status
            if norm_dec != "ADD_EVIDENCE":
                rf.human_review_status = new_status
            if comments.strip():
                rf.reviewer_comments = comments.strip()
            if corrected_data is not None:
                rf.corrected_value = safe_json_dumps(corrected_data, ensure_ascii=False)
            rf.updated_at = utc_now()

            if added_evidence_text.strip():
                session.add(RiskEvidence(
                    finding_id=rf.finding_id,
                    source_phase="HUMAN_REVIEW",
                    document_id=None,
                    document_name=added_evidence_ref.strip() or "Counsel Supporting Evidence",
                    page_number=None,
                    evidence_excerpt=added_evidence_text.strip(),
                    source_reference=f"Reviewer: {clean_reviewer}",
                    created_at=utc_now(),
                ))

            session.add(RiskReviewHistory(
                risk_assessment_id=rf.risk_assessment_id,
                finding_id=rf.finding_id,
                reviewer_name=clean_reviewer,
                decision=norm_dec,
                previous_status=prev_status,
                new_status=rf.human_review_status,
                comments=comments.strip() or None,
                added_evidence_text=added_evidence_text.strip() or None,
                corrected_data_json=safe_json_dumps(corrected_data, ensure_ascii=False) if corrected_data else None,
                created_at=utc_now(),
            ))

            # Update parent assessment review status without erasing anything
            ra = session.query(PropertyRiskAssessment).filter_by(risk_assessment_id=rf.risk_assessment_id).first()
            if ra:
                ra.human_review_status = "COUNSEL_REVIEW_IN_PROGRESS" if norm_dec == "MARK_UNRESOLVED" else "REVIEWED_BY_COUNSEL"
                ra.updated_at = utc_now()

            session.commit()
            ra_id = rf.risk_assessment_id

        AuditService.log_action(
            action="RISK_FINDING_REVIEWED",
            entity_type="PROPERTY_RISK_FINDING",
            entity_id=str(finding_id),
            user_id=user_id,
            details=f"Reviewer '{clean_reviewer}' recorded {norm_dec} on finding #{finding_id}: {comments}",
        )
        return cls.get_assessment_by_id(ra_id)

    @classmethod
    def export_report_json(cls, risk_assessment_id: int) -> str:
        data = cls.get_assessment_by_id(risk_assessment_id)
        return safe_json_dumps(data["report_json"], indent=2, ensure_ascii=False)

    @classmethod
    def export_report_pdf_bytes(cls, risk_assessment_id: int) -> bytes:
        data = cls.get_assessment_by_id(risk_assessment_id)
        pdf_path = data.get("report_pdf_path")
        if pdf_path and Path(pdf_path).is_file():
            return Path(pdf_path).read_bytes()
        return generate_risk_report_pdf_bytes(data["report_json"])
