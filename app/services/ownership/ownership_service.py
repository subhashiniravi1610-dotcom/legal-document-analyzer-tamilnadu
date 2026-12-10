"""
Ownership Chain Analysis Service (Phase 6).
Coordinates LangGraph agent execution, SQLAlchemy persistence, human review
workflows, audit logging, and JSON/Excel/Markdown report exports.
"""

import io
import json
from typing import Any, Dict, List, Optional

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from app.database.connection import get_db_session
from app.database.models import (
    OwnershipAnalysis,
    OwnershipEvent,
    OwnershipRelationship,
    Property,
    utc_now,
)
from app.services.audit_service import AuditService
from app.services.ownership.ownership_agent import LEGAL_SAFEGUARDS, OwnershipChainAgent
from app.config import logger


class OwnershipChainService:
    """Orchestrates Phase 6 Ownership Chain Analysis, persistence, review, and exports."""

    @classmethod
    def run_analysis(cls, property_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        """Run the LangGraph Ownership Chain Analysis Agent and persist results to SQLite."""
        agent_result = OwnershipChainAgent.run(property_id)

        chronology = agent_result.get("chronology", [])
        missing_links = agent_result.get("missing_links", [])
        conflicts = agent_result.get("conflicts", []) + agent_result.get("validation_issues", []) + agent_result.get("name_variations", [])
        evidence_refs = agent_result.get("evidence_references", [])
        graph_data = agent_result.get("graph_data", {})
        observations = agent_result.get("observations", [])
        analysis_status = agent_result.get("analysis_status", "COMPLETED")
        human_review_required = agent_result.get("human_review_required", False)

        findings_payload = {
            "observations": observations,
            "parent_links": agent_result.get("parent_links", []),
            "record_classification": agent_result.get("record_classification", {}),
            "tool_execution_log": agent_result.get("tool_execution_log", []),
            "legal_safeguards": LEGAL_SAFEGUARDS,
        }

        with get_db_session() as session:
            # Idempotent refresh of ownership events & relationships for this property
            session.query(OwnershipRelationship).filter_by(property_id=property_id).delete()
            session.query(OwnershipEvent).filter_by(property_id=property_id).delete()
            session.flush()

            for ev in chronology:
                ev_row = OwnershipEvent(
                    property_id=property_id,
                    document_id=ev["document_id"],
                    transaction_type=ev["transaction_type"],
                    is_ownership_transfer=bool(ev.get("is_ownership_transfer", True)),
                    transaction_date=ev.get("transaction_date"),
                    execution_date=ev.get("execution_date"),
                    registration_date=ev.get("registration_date"),
                    registration_number=ev.get("registration_number"),
                    registration_year=ev.get("registration_year"),
                    registration_office=ev.get("registration_office"),
                    transferor_details=ev.get("transferor_details"),
                    transferee_details=ev.get("transferee_details"),
                    other_parties=ev.get("other_parties"),
                    survey_number=ev.get("survey_number"),
                    subdivision_number=ev.get("subdivision_number"),
                    village=ev.get("village"),
                    extent=ev.get("extent"),
                    extent_unit=ev.get("extent_unit"),
                    parent_document_reference=ev.get("parent_document_reference"),
                    source_page=ev.get("source_page") or 1,
                    supporting_text=ev.get("supporting_text"),
                    verification_status=ev.get("verification_status", "AI_EXTRACTED"),
                    created_at=utc_now(),
                    updated_at=utc_now(),
                )
                session.add(ev_row)
                session.flush()

                share_note = ev.get("share_details") or "Not Specified"
                tx_type = ev["transaction_type"]
                for name in ev.get("transferor_names") or []:
                    session.add(OwnershipRelationship(
                        property_id=property_id,
                        event_id=ev_row.event_id,
                        person_reference=name,
                        relationship_type=cls._map_role(tx_type, "TRANSFEROR"),
                        supporting_document_id=ev["document_id"],
                        share_details=share_note,
                        created_at=utc_now(),
                    ))
                for name in ev.get("transferee_names") or []:
                    session.add(OwnershipRelationship(
                        property_id=property_id,
                        event_id=ev_row.event_id,
                        person_reference=name,
                        relationship_type=cls._map_role(tx_type, "TRANSFEREE"),
                        supporting_document_id=ev["document_id"],
                        share_details=share_note,
                        created_at=utc_now(),
                    ))
                for name in ev.get("other_party_names") or []:
                    session.add(OwnershipRelationship(
                        property_id=property_id,
                        event_id=ev_row.event_id,
                        person_reference=name,
                        relationship_type="PRIOR_OR_OTHER_PARTY",
                        supporting_document_id=ev["document_id"],
                        share_details=share_note,
                        created_at=utc_now(),
                    ))

            analysis_row = OwnershipAnalysis(
                property_id=property_id,
                analysis_status=analysis_status,
                findings=json.dumps(findings_payload, ensure_ascii=False),
                missing_links=json.dumps(missing_links, ensure_ascii=False),
                conflicts=json.dumps(conflicts, ensure_ascii=False),
                evidence_references=json.dumps(evidence_refs, ensure_ascii=False),
                graph_data=json.dumps(graph_data, ensure_ascii=False),
                human_review_status="PENDING_REVIEW" if human_review_required else "PENDING_REVIEW",
                created_at=utc_now(),
                updated_at=utc_now(),
            )
            session.add(analysis_row)
            session.commit()

        AuditService.log_action(
            action="OWNERSHIP_CHAIN_ANALYSIS",
            entity_type="PROPERTY",
            entity_id=str(property_id),
            user_id=user_id,
            details=f"Completed Ownership Chain Analysis: {len(chronology)} events, {len(missing_links)} missing links, {len(conflicts)} alerts/conflicts.",
        )

        return cls.get_latest_analysis(property_id)

    @staticmethod
    def _map_role(tx_type: str, side: str) -> str:
        if side == "TRANSFEROR":
            return {
                "SALE_DEED": "SELLER",
                "PARENT_DEED": "SELLER",
                "GIFT_DEED": "DONOR",
                "SETTLEMENT_DEED": "SETTLOR",
                "RELEASE_DEED": "RELEASOR",
                "MORTGAGE_DEED": "MORTGAGOR",
                "POWER_OF_ATTORNEY": "PRINCIPAL",
                "WILL": "TESTATOR",
                "DEATH_CERTIFICATE": "DECEASED",
                "LEGAL_HEIR_CERTIFICATE": "DECEASED",
            }.get(tx_type, "TRANSFEROR")
        return {
            "SALE_DEED": "PURCHASER",
            "PARENT_DEED": "PURCHASER",
            "GIFT_DEED": "DONEE",
            "SETTLEMENT_DEED": "SETTLEE",
            "RELEASE_DEED": "RELEASEE",
            "MORTGAGE_DEED": "MORTGAGEE",
            "POWER_OF_ATTORNEY": "ATTORNEY",
            "WILL": "BENEFICIARY",
            "LEGAL_HEIR_CERTIFICATE": "LEGAL_HEIR",
            "PATTA_REVENUE_RECORD": "REVENUE_HOLDER",
        }.get(tx_type, "TRANSFEREE")

    @classmethod
    def get_latest_analysis(cls, property_id: int) -> Optional[Dict[str, Any]]:
        """Retrieve latest persisted OwnershipAnalysis, OwnershipEvents, and OwnershipRelationships."""
        with get_db_session() as session:
            analysis = (
                session.query(OwnershipAnalysis)
                .filter_by(property_id=property_id)
                .order_by(OwnershipAnalysis.analysis_id.desc())
                .first()
            )
            if not analysis:
                return None

            events = (
                session.query(OwnershipEvent)
                .filter_by(property_id=property_id)
                .order_by(OwnershipEvent.transaction_date.asc(), OwnershipEvent.event_id.asc())
                .all()
            )
            rels = (
                session.query(OwnershipRelationship)
                .filter_by(property_id=property_id)
                .order_by(OwnershipRelationship.relationship_id.asc())
                .all()
            )

            findings = json.loads(analysis.findings) if analysis.findings else {}
            missing_links = json.loads(analysis.missing_links) if analysis.missing_links else []
            conflicts = json.loads(analysis.conflicts) if analysis.conflicts else []
            evidence_refs = json.loads(analysis.evidence_references) if analysis.evidence_references else []
            graph_data = json.loads(analysis.graph_data) if analysis.graph_data else {}

            return {
                "analysis_id": analysis.analysis_id,
                "property_id": property_id,
                "analysis_status": analysis.analysis_status,
                "human_review_status": analysis.human_review_status,
                "human_review_notes": analysis.human_review_notes,
                "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
                "updated_at": analysis.updated_at.isoformat() if analysis.updated_at else None,
                "events": [e.to_dict() for e in events],
                "relationships": [r.to_dict() for r in rels],
                "observations": findings.get("observations", []),
                "parent_links": findings.get("parent_links", []),
                "record_classification": findings.get("record_classification", {}),
                "tool_execution_log": findings.get("tool_execution_log", []),
                "legal_safeguards": findings.get("legal_safeguards", LEGAL_SAFEGUARDS),
                "missing_links": missing_links,
                "conflicts": conflicts,
                "evidence_references": evidence_refs,
                "graph_data": graph_data,
            }

    # -------------------------------------------------------------------------
    # Human Review Workflows (Never modifies original Property/Document records)
    # -------------------------------------------------------------------------
    @classmethod
    def update_event_review(
        cls,
        event_id: int,
        transferor_details: Optional[str] = None,
        transferee_details: Optional[str] = None,
        verification_status: str = "VERIFIED_AGAINST_DOCUMENT",
        human_notes: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Allow human reviewer to confirm/correct party spellings, verify against document, or flag unresolved."""
        with get_db_session() as session:
            ev = session.query(OwnershipEvent).filter_by(event_id=event_id).first()
            if not ev:
                raise ValueError(f"OwnershipEvent {event_id} not found.")

            if transferor_details is not None:
                ev.transferor_details = transferor_details.strip()
            if transferee_details is not None:
                ev.transferee_details = transferee_details.strip()
            ev.verification_status = verification_status
            if human_notes is not None:
                ev.human_notes = human_notes.strip()
            ev.updated_at = utc_now()
            session.commit()
            result = ev.to_dict()

        AuditService.log_action(
            action="REVIEW_OWNERSHIP_EVENT",
            entity_type="OWNERSHIP_EVENT",
            entity_id=str(event_id),
            user_id=user_id,
            details=f"OwnershipEvent #{event_id} updated to {verification_status}",
        )
        return result

    @classmethod
    def update_analysis_review(
        cls,
        analysis_id: int,
        human_review_status: str,
        human_review_notes: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Update overall human review status and comments on an OwnershipAnalysis."""
        with get_db_session() as session:
            an = session.query(OwnershipAnalysis).filter_by(analysis_id=analysis_id).first()
            if not an:
                raise ValueError(f"OwnershipAnalysis {analysis_id} not found.")
            an.human_review_status = human_review_status
            if human_review_notes is not None:
                an.human_review_notes = human_review_notes.strip()
            an.updated_at = utc_now()
            session.commit()
            prop_id = an.property_id

        AuditService.log_action(
            action="REVIEW_OWNERSHIP_ANALYSIS",
            entity_type="OWNERSHIP_ANALYSIS",
            entity_id=str(analysis_id),
            user_id=user_id,
            details=f"OwnershipAnalysis #{analysis_id} marked as {human_review_status}",
        )
        return cls.get_latest_analysis(prop_id) or {}

    # -------------------------------------------------------------------------
    # Exports (JSON, Markdown, Excel)
    # -------------------------------------------------------------------------
    @classmethod
    def export_to_json(cls, property_id: int) -> str:
        """Export complete ownership chain analysis as structured JSON."""
        data = cls.get_latest_analysis(property_id)
        if not data:
            return json.dumps({"error": "No ownership analysis available."}, indent=2)
        return json.dumps(data, default=str, indent=2, ensure_ascii=False)

    @classmethod
    def export_to_markdown(cls, property_id: int) -> str:
        """Export human-readable ownership chain report in Markdown."""
        data = cls.get_latest_analysis(property_id)
        if not data:
            return "# Ownership Chain Analysis\n\nNo analysis found for this property."

        with get_db_session() as session:
            prop = session.query(Property).filter_by(property_id=property_id).first()
            prop_name = prop.property_name if prop else f"Property #{property_id}"
            prop_ref = prop.property_reference if prop else "N/A"

        lines = [
            f"# Ownership Chain Analysis Report — {prop_name} ({prop_ref})",
            f"- **Analysis Status:** {data['analysis_status']}",
            f"- **Human Review Status:** {data['human_review_status']}",
            f"- **Generated At:** {data['created_at']}",
            "",
            "> **LEGAL SAFEGUARD:** Observations below are derived strictly from uploaded documents and do NOT certify clear title or declare ownership legally valid.",
            "",
            "## 1. Chronological Ownership & Document Timeline",
            "| # | Date | Type | Transfer? | Reg. No | Transferor | Transferee | Survey / Extent | Source |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for idx, ev in enumerate(data.get("events", []), start=1):
            lines.append(
                f"| {idx} | {ev.get('transaction_date') or 'Undated'} | {ev.get('transaction_type')} | "
                f"{'Yes' if ev.get('is_ownership_transfer') else 'Supporting'} | {ev.get('registration_number') or 'N/A'} | "
                f"{ev.get('transferor_details') or 'N/A'} | {ev.get('transferee_details') or 'N/A'} | "
                f"{ev.get('survey_number') or 'N/A'} / {ev.get('extent') or 'N/A'} | "
                f"{ev.get('document_name')} (P.{ev.get('source_page') or 1}) |"
            )

        lines.extend(["", "## 2. Missing Links & Parent Document Gaps"])
        if data.get("missing_links"):
            for ml in data["missing_links"]:
                lines.append(f"- **[{ml.get('severity')}] {ml.get('issue_type')}:** {ml.get('description')} *(Source: {ml.get('source_document')} P.{ml.get('source_page')})*")
        else:
            lines.append("- None detected in uploaded documents.")

        lines.extend(["", "## 3. Conflicts, Name Variations & Validation Alerts"])
        if data.get("conflicts"):
            for cf in data["conflicts"]:
                lines.append(f"- **[{cf.get('severity')}] {cf.get('issue_type')}:** {cf.get('description')}")
        else:
            lines.append("- None detected.")

        lines.extend(["", "## 4. Legal Safeguards"])
        for s in data.get("legal_safeguards", LEGAL_SAFEGUARDS):
            lines.append(f"- {s}")

        return "\n".join(lines)

    @classmethod
    def export_to_excel(cls, property_id: int) -> bytes:
        """Export Ownership Chain Analysis to a formatted multi-sheet Excel workbook."""
        data = cls.get_latest_analysis(property_id) or {}
        wb = openpyxl.Workbook()

        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        bold_font = Font(name="Calibri", size=10, bold=True)

        # Sheet 1: Ownership Timeline
        ws1 = wb.active
        ws1.title = "Ownership Timeline"
        headers1 = [
            "Order", "Date", "Transaction Type", "Ownership Transfer?", "Reg. Number",
            "Transferor", "Transferee", "Survey No", "Extent", "Parent Doc Ref",
            "Source Document", "Page", "Verification Status",
        ]
        for col, h in enumerate(headers1, start=1):
            c = ws1.cell(row=1, column=col, value=h)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(horizontal="center", vertical="center")

        for r_idx, ev in enumerate(data.get("events", []), start=2):
            vals = [
                r_idx - 1,
                ev.get("transaction_date") or "Undated",
                ev.get("transaction_type"),
                "Yes" if ev.get("is_ownership_transfer") else "Supporting Record",
                ev.get("registration_number") or "N/A",
                ev.get("transferor_details") or "N/A",
                ev.get("transferee_details") or "N/A",
                ev.get("survey_number") or "N/A",
                f"{ev.get('extent') or ''} {ev.get('extent_unit') or ''}".strip() or "N/A",
                ev.get("parent_document_reference") or "N/A",
                ev.get("document_name"),
                ev.get("source_page") or 1,
                ev.get("verification_status"),
            ]
            for c_idx, v in enumerate(vals, start=1):
                ws1.cell(row=r_idx, column=c_idx, value=v)

        # Sheet 2: Missing Links & Conflicts
        ws2 = wb.create_sheet("Gaps & Conflicts")
        headers2 = ["Category", "Issue Type", "Severity", "Description", "Source Document", "Page"]
        for col, h in enumerate(headers2, start=1):
            c = ws2.cell(row=1, column=col, value=h)
            c.fill = header_fill
            c.font = header_font

        row_ptr = 2
        for ml in data.get("missing_links", []):
            ws2.cell(row=row_ptr, column=1, value="Missing Link")
            ws2.cell(row=row_ptr, column=2, value=ml.get("issue_type"))
            ws2.cell(row=row_ptr, column=3, value=ml.get("severity"))
            ws2.cell(row=row_ptr, column=4, value=ml.get("description"))
            ws2.cell(row=row_ptr, column=5, value=ml.get("source_document") or "N/A")
            ws2.cell(row=row_ptr, column=6, value=ml.get("source_page") or 1)
            row_ptr += 1

        for cf in data.get("conflicts", []):
            ws2.cell(row=row_ptr, column=1, value="Conflict / Validation")
            ws2.cell(row=row_ptr, column=2, value=cf.get("issue_type"))
            ws2.cell(row=row_ptr, column=3, value=cf.get("severity"))
            ws2.cell(row=row_ptr, column=4, value=cf.get("description"))
            ws2.cell(row=row_ptr, column=5, value=cf.get("source_document") or "N/A")
            ws2.cell(row=row_ptr, column=6, value=cf.get("source_page") or 1)
            row_ptr += 1

        # Sheet 3: Legal Safeguards
        ws3 = wb.create_sheet("Legal Safeguards")
        ws3["A1"] = "LEGAL SAFEGUARDS & DISCLAIMER"
        ws3["A1"].font = bold_font
        for idx, s in enumerate(data.get("legal_safeguards", LEGAL_SAFEGUARDS), start=2):
            ws3.cell(row=idx, column=1, value=s)

        for ws in (ws1, ws2, ws3):
            for col in ws.columns:
                max_len = max((len(str(cell.value or "")) for cell in col), default=12)
                ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 4, 14), 55)

        bio = io.BytesIO()
        wb.save(bio)
        return bio.getvalue()
