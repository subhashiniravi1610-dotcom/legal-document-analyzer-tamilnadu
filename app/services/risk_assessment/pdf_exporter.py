"""
Professional PDF Report Exporter for Phase 9 Property Legal Risk Assessment.
Generates structured PDF due-diligence reports using ReportLab without altering
existing property PDFs.
"""

import io
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_risk_report_pdf_bytes(report_json: Dict[str, Any]) -> bytes:
    """Render the complete 14-section Phase 9 Risk Assessment Report as formatted PDF bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="Property Legal Risk & Authenticity Assessment Report",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=15, spaceAfter=6, textColor=colors.HexColor("#0F172A"))
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=11, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1E3A8A"))
    body = ParagraphStyle("Body", parent=styles["Normal"], fontSize=9, leading=12.5, spaceAfter=4)
    small = ParagraphStyle("Small", parent=styles["Normal"], fontSize=8, leading=10.5, textColor=colors.HexColor("#334155"))

    story: List[Any] = []
    prop = report_json.get("1_property_identification") or {}

    story.append(Paragraph("Property Legal Risk &amp; Fraud Indicator Assessment Report (Phase 9)", h1))
    story.append(Paragraph(
        f"<b>Property:</b> {escape(str(prop.get('property_name', 'N/A')))} | "
        f"<b>Survey:</b> {escape(str(prop.get('survey_number') or 'N/A'))} | "
        f"<b>District:</b> {escape(str(prop.get('district') or 'N/A'))}",
        body,
    ))
    story.append(Paragraph(
        f"<b>Assessment Date:</b> {escape(str(report_json.get('13_assessment_date', 'N/A')))} | "
        f"<b>Overall Risk Category:</b> {escape(str(report_json.get('overall_risk_category', 'N/A')))} | "
        f"<b>Risk Score:</b> {escape(str(report_json.get('risk_score', 0)))}/100 "
        f"(Confidence: {escape(str(report_json.get('confidence_level', 'N/A')))})",
        body,
    ))
    story.append(Spacer(1, 4 * mm))

    # Legal Disclaimer banner
    story.append(Paragraph(
        "<b>LEGAL DISCLAIMER:</b> Preliminary AI due-diligence assistance ONLY. Does NOT certify clear or marketable title, "
        "guarantee safe purchase, or declare any document forged. Unresolved risks require verification by a qualified "
        "Tamil Nadu property lawyer and official registration/revenue authorities.",
        small,
    ))
    story.append(Spacer(1, 3 * mm))

    def add_list_section(title: str, items: List[str]):
        story.append(Paragraph(escape(title), h2))
        if not items:
            story.append(Paragraph("None.", body))
            return
        for it in items:
            story.append(Paragraph(f"&bull; {escape(str(it))}", body))

    # 2. Document Inventory
    inv = report_json.get("2_document_inventory") or []
    story.append(Paragraph("2. Document Inventory", h2))
    if inv:
        rows = [["Document", "Category", "Pages", "Doc No", "Survey"]]
        for d in inv:
            rows.append([
                escape(str(d.get("document_name", ""))[:32]),
                escape(str(d.get("document_category", ""))[:22]),
                str(d.get("page_count", 0)),
                escape(str(d.get("document_number") or "N/A")[:18]),
                escape(str(d.get("survey_number") or "N/A")[:18]),
            ])
        t = Table(rows, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(t)
    else:
        story.append(Paragraph("No documents uploaded.", body))

    # 3. Ownership-Chain & Seller Assessment
    seller = report_json.get("3_ownership_chain_and_seller_assessment") or {}
    story.append(Paragraph("3. Seller &amp; Ownership-Chain Assessment", h2))
    story.append(Paragraph(f"<b>Summary:</b> {escape(str(seller.get('summary', 'N/A')))}", body))
    add_list_section("Unresolved Ownership Questions", seller.get("unresolved_questions") or [])

    # 4. Government Verification Results
    gov = report_json.get("4_government_verification_results") or {}
    story.append(Paragraph("4. Government Verification Results", h2))
    story.append(Paragraph(
        f"<b>Status:</b> {escape(str(gov.get('overall_status', 'VERIFICATION PENDING')))} | "
        f"<b>Official Verified Matches:</b> {gov.get('official_verified_matches', 0)} | "
        f"<b>Mismatches:</b> {gov.get('mismatches', 0)}",
        body,
    ))

    # 5. Legal Source Findings
    legal = report_json.get("5_legal_source_findings") or {}
    story.append(Paragraph("5. Legal-Source Findings (Phase 7 Verified-Only RAG)", h2))
    for lf in legal.get("legal_findings") or []:
        story.append(Paragraph(
            f"&bull; <b>{escape(str(lf.get('topic')))}</b> [{escape(str(lf.get('status')))}]: "
            f"{escape(str(lf.get('citation_summary')))}",
            body,
        ))

    # 6-10. Risk Findings Table
    findings = report_json.get("8_risk_classifications") or []
    story.append(Paragraph("6. Risk Findings, Authenticity Indicators &amp; Consistency Issues", h2))
    if findings:
        for f in findings:
            story.append(Paragraph(
                f"<b>[{escape(str(f.get('risk_category')))}]</b> {escape(str(f.get('risk_description')))} "
                f"<i>(Doc: {escape(str(f.get('document_name')))}, Pg: {escape(str(f.get('page_number')))}, "
                f"Review: {escape(str(f.get('human_review_status')))})</i><br/>"
                f"<b>Reason:</b> {escape(str(f.get('reason_for_concern')))}<br/>"
                f"<b>Recommended Action:</b> {escape(str(f.get('recommended_action')))}",
                body,
            ))
    else:
        story.append(Paragraph("No risk findings generated.", body))

    add_list_section("7. Missing Documentation", report_json.get("9_missing_documentation") or [])
    add_list_section("8. Recommended Next Steps", report_json.get("11_recommended_next_steps") or [])
    add_list_section("9. Legal Safeguards &amp; Limitations", report_json.get("14_limitations_and_disclaimer") or [])

    doc.build(story)
    return buf.getvalue()
