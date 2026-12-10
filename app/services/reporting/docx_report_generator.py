"""
Phase 10 Editable DOCX Report Generator using python-docx.
Produces a clean, structured Microsoft Word document containing all 13 sections,
styled tables, footer page numbers, and mandatory legal disclaimers.
"""

import io
from typing import Any, Dict, List

from docx import Document as DocxDocument
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from app.utils.helpers import format_readable_datetime


def _add_page_number_footer(section) -> None:
    footer = section.footer
    p = footer.paragraphs[0]
    p.text = "AI Legal Property Document Analyzer (Tamil Nadu) — Preliminary Due-Diligence Report   |   Page "
    run = p.add_run()
    fld1 = OxmlElement("w:fldSimple")
    fld1.set(qn("w:instr"), "PAGE")
    run._r.append(fld1)
    p.add_run(" of ")
    run2 = p.add_run()
    fld2 = OxmlElement("w:fldSimple")
    fld2.set(qn("w:instr"), "NUMPAGES")
    run2._r.append(fld2)


def _add_table(doc: DocxDocument, headers: List[str], rows: List[List[str]]) -> None:
    tbl = doc.add_table(rows=1, cols=len(headers))
    tbl.style = "Table Grid"
    hdr_cells = tbl.rows[0].cells
    for idx, h in enumerate(headers):
        hdr_cells[idx].text = str(h)
        for run in hdr_cells[idx].paragraphs[0].runs:
            run.bold = True
            run.font.size = Pt(9)
    for r in rows:
        row_cells = tbl.add_row().cells
        for idx, val in enumerate(r):
            row_cells[idx].text = str(val if val is not None else "N/A")
            for run in row_cells[idx].paragraphs[0].runs:
                run.font.size = Pt(8.5)


def generate_final_docx_bytes(report: Dict[str, Any]) -> bytes:
    """Render the complete 13-section Phase 10 report as editable DOCX bytes."""
    doc = DocxDocument()
    _add_page_number_footer(doc.sections[0])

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

    # 1. Cover
    title = doc.add_heading("1. Final Property Due-Diligence Report (Tamil Nadu)", level=0)
    title.runs[0].font.color.rgb = RGBColor(15, 23, 42)
    disp_date = cov.get("report_generation_date_display") or format_readable_datetime(cov.get("report_generation_date"))
    doc.add_paragraph(
        f"Property: {cov.get('property_name')} ({cov.get('property_reference_id')})\n"
        f"Report Reference: {cov.get('report_reference')} | Version: v{cov.get('report_version', 1)}\n"
        f"Generated Date: {disp_date} | Assessment Status: {cov.get('assessment_status')}"
    )
    p_disc = doc.add_paragraph(f"DISCLAIMER: {cov.get('disclaimer', '')}")
    p_disc.runs[0].bold = True

    def add_bullets(heading: str, items: List[str]):
        doc.add_heading(heading, level=2)
        if not items:
            doc.add_paragraph("None.")
            return
        for it in items:
            doc.add_paragraph(str(it), style="List Bullet")

    # 2. Executive Summary
    doc.add_heading("2. Executive Summary", level=1)
    doc.add_paragraph(
        f"Overall Risk Category: {exe.get('overall_risk_category')} | "
        f"Discrepancy Risk Score: {exe.get('discrepancy_risk_score', exe.get('risk_score'))}/100 | "
        f"Documentation Gap Score: {exe.get('documentation_gap_score', 0.0)}/100 | "
        f"Confidence: {exe.get('confidence_level')}\n"
        f"Confidence Basis: {exe.get('confidence_explanation', '')}"
    )
    add_bullets("Key Findings", exe.get("key_findings") or [])
    add_bullets("Critical Discrepancies", exe.get("critical_discrepancies") or [])
    add_bullets("Missing Information", exe.get("missing_information") or [])
    add_bullets("Verification Limitations", exe.get("verification_limitations") or [])

    # 3. Property Details (6-column provenance table)
    doc.add_heading("3. Property Details", level=1)
    ptbl = pdet.get("property_details_table") or []
    if ptbl:
        _add_table(
            doc,
            ["Field Name", "Extracted Value", "Source Document", "Page Number", "OCR Confidence", "Verification Status"],
            [
                [
                    r.get("Field Name"),
                    r.get("Extracted Value"),
                    r.get("Source Document"),
                    r.get("Page Number"),
                    r.get("OCR Confidence"),
                    r.get("Verification Status"),
                ]
                for r in ptbl
            ],
        )
    else:
        doc.add_paragraph("No property details extracted.")

    # 4. Document Inventory
    doc.add_heading("4. Document Inventory", level=1)
    if inv:
        _add_table(
            doc,
            ["Document", "Type", "Date", "Doc No / SRO", "OCR / Confidence", "Extraction / Human Review"],
            [
                [
                    d.get("document_name"),
                    d.get("document_category"),
                    d.get("document_date"),
                    f"{(d.get('registration_details') or {}).get('document_number')} / {(d.get('registration_details') or {}).get('registration_office')}",
                    f"{d.get('ocr_status')} ({d.get('ocr_confidence')})",
                    f"{d.get('extraction_completeness')} | {d.get('human_review_status')}",
                ]
                for d in inv
            ],
        )
    else:
        doc.add_paragraph("No documents supplied.")

    # 5. Ownership Chain Analysis
    doc.add_heading("5. Ownership Chain Analysis", level=1)
    doc.add_paragraph(f"Status: {own.get('status')} | {own.get('seller_support_summary')}")
    for ev in own.get("chronological_timeline") or []:
        doc.add_paragraph(
            f"{ev.get('transaction_date') or 'Undated'} | {ev.get('transaction_type')} | "
            f"Doc: {ev.get('registration_number') or 'N/A'} | "
            f"From: {ev.get('transferor_details')} -> To: {ev.get('transferee_details')}",
            style="List Bullet",
        )
    add_bullets(
        "Missing Parent Documents & Ownership Gaps",
        [m.get("description") if isinstance(m, dict) else str(m) for m in (own.get("ownership_chain_gaps") or own.get("missing_parent_documents") or [])],
    )

    # 6. Document Consistency Analysis
    doc.add_heading("6. Document Consistency Analysis", level=1)
    for df in cons.get("discrepancy_findings") or []:
        doc.add_paragraph(
            f"[{df.get('risk_category')}] {df.get('risk_description')} "
            f"(Doc: {df.get('document_name')}, Pg {df.get('page_number')}): {df.get('supporting_evidence')}",
            style="List Bullet",
        )
    if not cons.get("discrepancy_findings"):
        doc.add_paragraph("No cross-document discrepancies detected.")

    # 7. Government Record Verification
    doc.add_heading("7. Government Record Verification", level=1)
    doc.add_paragraph(gov.get("verification_distinction_notice", ""))
    _add_table(
        doc,
        ["Record Type", "Verification Status", "Source", "Verification Date"],
        [
            [
                lbl,
                (gov.get(key) or {}).get("status"),
                (gov.get(key) or {}).get("source"),
                (gov.get(key) or {}).get("verification_date") or "N/A",
            ]
            for lbl, key in (
                ("Sale Deed Registration", "registration_verification"),
                ("Patta / Revenue", "patta_revenue_verification"),
                ("Encumbrance Certificate (EC)", "ec_verification"),
                ("Survey / FMB", "survey_record_verification"),
            )
        ],
    )

    # 8. Legal Review Findings
    doc.add_heading("8. Legal Review Findings", level=1)
    doc.add_paragraph(leg.get("notice", ""))
    for lp in leg.get("provisions") or []:
        doc.add_paragraph(f"{lp.get('topic')} [{lp.get('status')}]: {lp.get('citation_summary')}", style="List Bullet")

    # 9. Authenticity & Fraud Indicators
    doc.add_heading("9. Authenticity and Fraud Indicators", level=1)
    doc.add_paragraph(auth.get("safeguard_notice", ""))
    for ai in auth.get("indicators") or []:
        doc.add_paragraph(
            f"[{ai.get('risk_category')}] {ai.get('risk_description')} "
            f"(Doc: {ai.get('document_name')}, Pg {ai.get('page_number')}): {ai.get('reason_for_concern')}",
            style="List Bullet",
        )

    # 10. Risk Assessment
    doc.add_heading("10. Risk Assessment", level=1)
    doc.add_paragraph(
        f"Overall Category: {risk.get('overall_risk_category')} | "
        f"Risk Index Score: {risk.get('risk_score')}/100 | "
        f"Methodology: {(risk.get('scoring_methodology') or {}).get('formula', '')}"
    )
    for rf in risk.get("classified_findings") or []:
        doc.add_paragraph(
            f"[{rf.get('risk_category')}] {rf.get('risk_description')} — Action: {rf.get('recommended_action')}",
            style="List Bullet",
        )

    # 11. Missing Documents & Recommended Actions
    doc.add_heading("11. Missing Documents and Recommended Actions", level=1)
    add_bullets("Documents Required", acts.get("documents_required") or [])
    add_bullets("Official Verification Pending", acts.get("official_verifications_pending") or [])
    add_bullets("Questions for a Property Lawyer", acts.get("questions_for_property_lawyer") or [])
    add_bullets("Recommended SRO / Revenue Verification", acts.get("sro_and_revenue_actions") or [])

    # 12. Evidence Appendix
    doc.add_heading("12. Evidence Appendix", level=1)
    if appx:
        _add_table(
            doc,
            ["Document", "Page", "Field / Statement", "OCR Conf", "Value", "Comparison / Citation"],
            [
                [
                    ea.get("source_document_name"),
                    ea.get("page_number"),
                    ea.get("extracted_field_or_statement"),
                    ea.get("ocr_confidence") if ea.get("ocr_confidence") is not None else "—",
                    ea.get("original_extracted_value"),
                    f"{ea.get('comparison_result')} | {ea.get('source_citation')}",
                ]
                for ea in appx[:80]
            ],
        )
    else:
        doc.add_paragraph("No evidence records available.")

    # 13. Disclaimer
    add_bullets("13. Mandatory Legal Disclaimer", disc)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
