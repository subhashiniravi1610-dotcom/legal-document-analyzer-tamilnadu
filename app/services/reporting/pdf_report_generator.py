"""
Phase 10 Professional PDF Report Generator using ReportLab.
Includes cover summary, styled tables, all 13 sections, page numbers (Page X of Y),
and strict preliminary due-diligence disclaimers.
"""

import io
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


from app.utils.helpers import format_readable_datetime


class _NumberedCanvas(canvas.Canvas):
    """Canvas adding consistent header and 'Page X of Y' footer on every page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_chrome(num_pages)
            super().showPage()
        super().save()

    def _draw_chrome(self, total_pages: int):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))
        self.drawString(16 * mm, 10 * mm, "AI Legal Property Document Analyzer (Tamil Nadu) — Preliminary Due-Diligence Report")
        self.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {self._pageNumber} of {total_pages}")
        self.restoreState()


def _styled_table(rows: List[List[str]], col_widths=None) -> Table:
    t = Table(rows, repeatRows=1, colWidths=col_widths)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def generate_final_pdf_bytes(report: Dict[str, Any]) -> bytes:
    """Render the complete 13-section Phase 10 report as formatted PDF bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title="Final Property Due-Diligence Report",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("P10H1", parent=styles["Heading1"], fontSize=15, spaceAfter=6, textColor=colors.HexColor("#0F172A"))
    h2 = ParagraphStyle("P10H2", parent=styles["Heading2"], fontSize=11, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1E3A8A"))
    body = ParagraphStyle("P10Body", parent=styles["Normal"], fontSize=8.8, leading=12, spaceAfter=3.5)
    disc_style = ParagraphStyle("P10Disc", parent=styles["Normal"], fontSize=8, leading=11, textColor=colors.HexColor("#7F1D1D"))

    story: List[Any] = []
    cov = report.get("1_report_cover") or {}
    exe = report.get("2_executive_summary") or {}
    pdet = report.get("3_property_details") or {}
    inv = report.get("4_document_inventory") or []
    own = report.get("5_ownership_chain_analysis") or {}
    cons = report.get("6_document_consistency_analysis") or {}
    gov = report.get("7_government_record_verification") or {}
    leg = report.get("8_legal_review_findings") or {}
    auth = report.get("9_authenticity_and_fraud_indicators") or {}
    risk = report.get("10_risk_assessment") or {}
    acts = report.get("11_missing_documents_and_recommended_actions") or {}
    appx = report.get("12_evidence_appendix") or []
    disc = report.get("13_disclaimer") or []

    def p(txt: str, st_obj=body):
        story.append(Paragraph(escape(str(txt)), st_obj))

    def bullets(title: str, items: List[str]):
        story.append(Paragraph(escape(title), h2))
        if not items:
            p("None.")
            return
        for it in items:
            story.append(Paragraph(f"&bull; {escape(str(it))}", body))

    # 1. Cover
    story.append(Paragraph("1. Final Property Due-Diligence Report", h1))
    disp_date = cov.get("report_generation_date_display") or format_readable_datetime(cov.get("report_generation_date"))
    p(f"Property: {cov.get('property_name')} ({cov.get('property_reference_id')})")
    p(f"Report Ref: {cov.get('report_reference')} | Version: v{cov.get('report_version', 1)} | Generated: {disp_date}")
    p(f"Assessment Status: {cov.get('assessment_status')}")
    story.append(Paragraph(f"<b>DISCLAIMER:</b> {escape(str(cov.get('disclaimer', '')))}", disc_style))
    story.append(Spacer(1, 3 * mm))

    # 2. Executive Summary
    story.append(Paragraph("2. Executive Summary", h2))
    p(
        f"Overall Risk Category: {exe.get('overall_risk_category')} | "
        f"Discrepancy Risk Score: {exe.get('discrepancy_risk_score', exe.get('risk_score'))}/100 | "
        f"Documentation Gap Score: {exe.get('documentation_gap_score', 0.0)}/100 | "
        f"Confidence: {exe.get('confidence_level')}"
    )
    if exe.get("confidence_explanation"):
        p(f"Confidence Basis: {exe.get('confidence_explanation')}")
    bullets("Key Findings", exe.get("key_findings") or [])
    bullets("Critical Discrepancies", exe.get("critical_discrepancies") or [])
    bullets("Missing Information", exe.get("missing_information") or [])
    bullets("Verification Limitations", exe.get("verification_limitations") or [])

    # 3. Property Details (6-column provenance table)
    story.append(Paragraph("3. Property Details", h2))
    ptbl = pdet.get("property_details_table") or []
    if ptbl:
        p_rows = [["Field Name", "Extracted Value", "Source Document", "Page", "OCR Conf", "Verification Status"]]
        for r in ptbl:
            p_rows.append([
                escape(str(r.get("Field Name", ""))[:24]),
                escape(str(r.get("Extracted Value", ""))[:32]),
                escape(str(r.get("Source Document", ""))[:22]),
                str(r.get("Page Number", "N/A")),
                escape(str(r.get("OCR Confidence", "N/A"))),
                escape(str(r.get("Verification Status", ""))[:28]),
            ])
        story.append(_styled_table(p_rows))
    else:
        p("No property details extracted.")

    # 4. Document Inventory
    story.append(Paragraph("4. Document Inventory", h2))
    if inv:
        d_rows = [["Document", "Type", "Date", "Doc No / SRO", "OCR / Conf", "Extraction / Review"]]
        for d in inv:
            reg = d.get("registration_details") or {}
            d_rows.append([
                escape(str(d.get("document_name"))[:24]),
                escape(str(d.get("document_category"))[:18]),
                escape(str(d.get("document_date"))[:12]),
                escape(f"{reg.get('document_number')} / {reg.get('registration_office')}")[:28],
                escape(f"{d.get('ocr_status')} ({d.get('ocr_confidence')})"),
                escape(f"{d.get('extraction_completeness')} | {d.get('human_review_status')}")[:32],
            ])
        story.append(_styled_table(d_rows))
    else:
        p("No documents supplied.")

    # 5. Ownership Chain
    story.append(Paragraph("5. Ownership Chain Analysis", h2))
    p(f"Status: {own.get('status')} | {own.get('seller_support_summary')}")
    for ev in own.get("chronological_timeline") or []:
        p(f"- {ev.get('transaction_date') or 'Undated'} | {ev.get('transaction_type')} | Doc: {ev.get('registration_number') or 'N/A'} | From: {ev.get('transferor_details')} -> To: {ev.get('transferee_details')}")
    bullets("Missing Parent Documents & Chain Gaps", [m.get("description") if isinstance(m, dict) else str(m) for m in (own.get("ownership_chain_gaps") or own.get("missing_parent_documents") or [])])

    # 6. Consistency Analysis
    story.append(Paragraph("6. Document Consistency Analysis", h2))
    for df in cons.get("discrepancy_findings") or []:
        p(f"[{df.get('risk_category')}] {df.get('risk_description')} (Doc: {df.get('document_name')}, Pg {df.get('page_number')}): {df.get('supporting_evidence')}")
    if not cons.get("discrepancy_findings"):
        p("No cross-document discrepancy findings recorded.")

    # 7. Government Verification
    story.append(Paragraph("7. Government Record Verification", h2))
    p(gov.get("verification_distinction_notice", ""))
    gv_rows = [["Record Check", "Status", "Source", "Verification Date"]]
    for lbl, key in (
        ("Sale Deed Registration", "registration_verification"),
        ("Patta / Revenue", "patta_revenue_verification"),
        ("Encumbrance Certificate (EC)", "ec_verification"),
        ("Survey / FMB", "survey_record_verification"),
    ):
        b = gov.get(key) or {}
        gv_rows.append([lbl, escape(str(b.get("status"))), escape(str(b.get("source"))), escape(str(b.get("verification_date") or "N/A"))[:19]])
    story.append(_styled_table(gv_rows))

    # 8. Legal Review Findings
    story.append(Paragraph("8. Legal Review Findings (Verified Sources Only)", h2))
    p(leg.get("notice", ""))
    for lp in leg.get("provisions") or []:
        p(f"- {lp.get('topic')} [{lp.get('status')}]: {lp.get('citation_summary')}")

    # 9. Authenticity & Fraud Indicators
    story.append(Paragraph("9. Authenticity and Fraud Indicators", h2))
    p(auth.get("safeguard_notice", ""))
    for ai in auth.get("indicators") or []:
        p(f"- [{ai.get('risk_category')}] {ai.get('risk_description')} (Doc: {ai.get('document_name')}, Pg {ai.get('page_number')}): {ai.get('reason_for_concern')}")

    # 10. Risk Assessment
    story.append(Paragraph("10. Risk Assessment & Scoring Methodology", h2))
    p(f"Overall Category: {risk.get('overall_risk_category')} | Score: {risk.get('risk_score')}/100 | Formula: {(risk.get('scoring_methodology') or {}).get('formula', '')}")
    for rf in risk.get("classified_findings") or []:
        p(f"- [{rf.get('risk_category')}] {rf.get('risk_description')} — {rf.get('recommended_action')}")

    # 11. Missing Documents & Recommended Actions
    story.append(Paragraph("11. Missing Documents and Recommended Actions", h2))
    bullets("Documents Required", acts.get("documents_required") or [])
    bullets("Official Verifications Pending", acts.get("official_verifications_pending") or [])
    bullets("Questions for Property Lawyer", acts.get("questions_for_property_lawyer") or [])
    bullets("Recommended SRO / Revenue Actions", acts.get("sro_and_revenue_actions") or [])

    # 12. Evidence Appendix
    story.append(Paragraph("12. Evidence Appendix", h2))
    if appx:
        e_rows = [["Document", "Pg", "Field / Statement", "OCR Conf", "Value", "Comparison / Citation"]]
        for ea in appx[:60]:
            e_rows.append([
                escape(str(ea.get("source_document_name"))[:22]),
                str(ea.get("page_number") or "N/A"),
                escape(str(ea.get("extracted_field_or_statement"))[:24]),
                str(ea.get("ocr_confidence") if ea.get("ocr_confidence") is not None else "—"),
                escape(str(ea.get("original_extracted_value"))[:28]),
                escape(f"{ea.get('comparison_result')} | {ea.get('source_citation')}")[:34],
            ])
        story.append(_styled_table(e_rows))
    else:
        p("No evidence items recorded.")

    # 13. Disclaimer
    bullets("13. Mandatory Legal Disclaimer", disc)

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
