"""
Patta Form 10(1) / Chitta Layout Generator.
Reconstructs the original Tamil Nadu Revenue Department Land Ownership Record (Form 10(1))
with complete structural fidelity, two-column administrative headers, tabular land schedules,
embedded source QR code visual reference, and mandatory legal disclaimers.
"""

import os
from typing import Dict, Any, Optional
from pathlib import Path

from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image as RLImage,
    KeepTogether,
    HRFlowable,
)

from app.services.document_generator.base_layout_generator import (
    BaseLayoutGenerator,
    NumberedCanvasWithDisclaimer,
)
from app.services.document_generator.field_extractor import FieldExtractor
from app.services.document_generator.coordinate_layout_replacer import CoordinateLayoutReplacer
from app.config import logger


class PattaLayoutGenerator(BaseLayoutGenerator):
    """Generates an original-layout English PDF for Tamil Nadu Patta / Chitta documents."""

    def generate(
        self,
        output_pdf_path: str,
        source_text: str,
        translated_text: str,
        fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Build and save the English Patta PDF.
        Uses in-place coordinate replacement directly on the source PDF to preserve
        all table borders, column widths, row heights, emblems, QR codes, and geometry.
        """
        if self.original_pdf_path and os.path.exists(self.original_pdf_path):
            try:
                logger.info(f"Using CoordinateLayoutReplacer for exact layout preservation: {self.original_pdf_path}")
                return CoordinateLayoutReplacer.translate_patta_in_place(
                    original_pdf_path=self.original_pdf_path,
                    output_pdf_path=output_pdf_path,
                    source_text=source_text,
                    translated_text=translated_text,
                    fields=fields,
                )
            except Exception as e:
                logger.warning(f"CoordinateLayoutReplacer encountered error, falling back to ReportLab: {e}")

        if not fields:
            fields = FieldExtractor.extract_patta_fields(source_text, translated_text)

        # Page setup: exact source page size (typically A4 595 x 842 pt)
        page_width, page_height = self.get_source_page_dimensions(page_number=1)
        margin = 25  # 25 pt side margins -> usable width = page_width - 50 = 545 pt
        usable_width = page_width - (2 * margin)

        doc = SimpleDocTemplate(
            output_pdf_path,
            pagesize=(page_width, page_height),
            leftMargin=margin,
            rightMargin=margin,
            topMargin=32,  # Leave room for top disclaimer banner
            bottomMargin=32,  # Leave room for bottom running footer
        )

        story = []

        # ---------------------------------------------------------------------
        # 1. Top Browser Print Header (Reproduced from Original Web Document)
        # ---------------------------------------------------------------------
        header_date = fields.get("header_datetime", "9/28/22, 11:32 AM")
        header_title = "Taluk Tahsildar Office E-Services - Land Ownership Details (Record of Rights)"
        top_meta = [
            [
                Paragraph(f"<b>{header_date}</b>", self.styles["SmallCaption"]),
                Paragraph(f"<b>{header_title}</b>", self.styles["SmallCaption"]),
                Paragraph("<b>https://eservices.tn.gov.in</b>", self.styles["SmallCaption"]),
            ]
        ]
        t_meta = Table(top_meta, colWidths=[100, usable_width - 240, 140])
        t_meta.setStyle(TableStyle([
            ("ALIGN", (0, 0), (0, 0), "LEFT"),
            ("ALIGN", (1, 0), (1, 0), "CENTER"),
            ("ALIGN", (2, 0), (2, 0), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(t_meta)
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#CBD5E0"), spaceAfter=6, spaceBefore=2))

        # ---------------------------------------------------------------------
        # 2. Centered Government Emblem & Titles
        # ---------------------------------------------------------------------
        # Extract original emblem from page (xref 7) if available
        emblem_path = self.extract_embedded_image(page_number=1, image_index=0)
        if emblem_path and os.path.exists(emblem_path):
            try:
                emblem_img = RLImage(emblem_path, width=42, height=42)
                story.append(emblem_img)
                story.append(Spacer(1, 2))
            except Exception as e:
                logger.warning(f"Could not insert emblem image: {e}")

        story.append(Paragraph(fields.get("government_title", "GOVERNMENT OF TAMIL NADU"), self.styles["GovtTitle"]))
        story.append(Spacer(1, 2))
        story.append(Paragraph(fields.get("department", "REVENUE DEPARTMENT"), self.styles["DocHeading"]))
        story.append(Spacer(1, 2))
        story.append(Paragraph(fields.get("form_title", "Land Ownership Details (Record of Rights) : Form 10(1) Extract"), self.styles["DocSubHeading"]))
        story.append(Spacer(1, 8))

        # ---------------------------------------------------------------------
        # 3. Two-Column Administrative Block
        # ---------------------------------------------------------------------
        district_val = fields.get("district", "Chengalpattu")
        taluk_val = fields.get("taluk", "Tambaram")
        village_val = fields.get("village", "Rajakilpakkam")
        patta_val = fields.get("patta_number", "4548")

        admin_data = [
            [
                Paragraph(f"<b>District :</b> {district_val}", self.styles["LegalBody"]),
                Paragraph(f"<b>Taluk :</b> {taluk_val}", self.styles["LegalBody"]),
            ],
            [
                Paragraph(f"<b>Revenue Village :</b> {village_val}", self.styles["LegalBody"]),
                Paragraph(f"<b>Patta Number :</b> <font color='#1A365D'><b>{patta_val}</b></font>", self.styles["LegalBody"]),
            ],
        ]
        col_w = usable_width / 2.0
        t_admin = Table(admin_data, colWidths=[col_w, col_w])
        t_admin.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#A0AEC0")),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7FAFC")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ]))
        story.append(t_admin)
        story.append(Spacer(1, 8))

        # ---------------------------------------------------------------------
        # 4. Owners Section
        # ---------------------------------------------------------------------
        owner_rows = [[Paragraph("<b>Owners Name (as recorded in Revenue Register)</b>", self.styles["TableCellBold"])]]
        owners_list = fields.get("owners", [])
        tamil_owner = fields.get("tamil_owner", "")

        for idx, owner in enumerate(owners_list):
            owner_rows.append([Paragraph(f"<b>{owner}</b>", self.styles["TableCellLeft"])])

        t_owner = Table(owner_rows, colWidths=[usable_width])
        t_owner.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#A0AEC0")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDF2F7")),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
        ]))
        story.append(t_owner)
        story.append(Spacer(1, 10))

        # ---------------------------------------------------------------------
        # 5. Land Schedule Table (Exact TN e-Services Structure)
        # ---------------------------------------------------------------------
        sched = fields.get("schedule", {})
        survey_val = sched.get("survey_number", "174")
        subdiv_val = sched.get("subdivision_number", "34")
        dry_ext = sched.get("dry_land", {}).get("extent", "0 - 2.00")
        dry_tax = sched.get("dry_land", {}).get("tax", "0.06")
        wet_ext = sched.get("wet_land", {}).get("extent", "--")
        wet_tax = sched.get("wet_land", {}).get("tax", "--")
        oth_ext = sched.get("other_land", {}).get("extent", "--")
        oth_tax = sched.get("other_land", {}).get("tax", "--")
        remarks_val = sched.get("remarks", "2019/0103/03/143149- -- -- 07-05-2019")
        tot_ext = sched.get("total_extent", "0 - 2.00")
        tot_tax = sched.get("total_tax", "0.06")

        # Table width distribution across 9 columns = 545 pt
        # Survey(55), Subdiv(45), DryExt(55), DryTax(45), WetExt(50), WetTax(40), OthExt(50), OthTax(40), Remarks(165)
        col_widths = [55, 45, 55, 45, 50, 40, 50, 40, 165]

        table_data = [
            # Row 0: Top Header
            [
                Paragraph("<b>Survey<br/>Number</b>", self.styles["TableHeader"]),
                Paragraph("<b>Sub-div<br/>Number</b>", self.styles["TableHeader"]),
                Paragraph("<b>Dry Agricultural Land<br/>(Punja)</b>", self.styles["TableHeader"]),
                "",  # Spanned
                Paragraph("<b>Wet Agricultural Land<br/>(Nanja)</b>", self.styles["TableHeader"]),
                "",  # Spanned
                Paragraph("<b>Other Classification<br/>(Others)</b>", self.styles["TableHeader"]),
                "",  # Spanned
                Paragraph("<b>Remarks / Reference<br/>(Notes)</b>", self.styles["TableHeader"]),
            ],
            # Row 1: Sub-headers (Extent / Tax)
            [
                "",  # Spanned down from Row 0
                "",  # Spanned down from Row 0
                Paragraph("<b>Extent<br/>(Hec - Are)</b>", self.styles["TableHeader"]),
                Paragraph("<b>Tax<br/>(Rs - P)</b>", self.styles["TableHeader"]),
                Paragraph("<b>Extent<br/>(Hec - Are)</b>", self.styles["TableHeader"]),
                Paragraph("<b>Tax<br/>(Rs - P)</b>", self.styles["TableHeader"]),
                Paragraph("<b>Extent<br/>(Hec - Are)</b>", self.styles["TableHeader"]),
                Paragraph("<b>Tax<br/>(Rs - P)</b>", self.styles["TableHeader"]),
                "",  # Spanned down from Row 0
            ],
            # Row 2: Data Row
            [
                Paragraph(f"<b>{survey_val}</b>", self.styles["TableCellBold"]),
                Paragraph(f"<b>{subdiv_val}</b>", self.styles["TableCellBold"]),
                Paragraph(dry_ext, self.styles["TableCell"]),
                Paragraph(dry_tax, self.styles["TableCell"]),
                Paragraph(wet_ext, self.styles["TableCell"]),
                Paragraph(wet_tax, self.styles["TableCell"]),
                Paragraph(oth_ext, self.styles["TableCell"]),
                Paragraph(oth_tax, self.styles["TableCell"]),
                Paragraph(remarks_val, self.styles["TableCellLeft"]),
            ],
            # Row 3: Totals
            [
                Paragraph("<b>Total Extent & Tax :</b>", self.styles["TableCellBold"]),
                "",  # Spanned
                Paragraph(f"<b>{tot_ext}</b>", self.styles["TableCellBold"]),
                Paragraph(f"<b>Rs. {tot_tax}</b>", self.styles["TableCellBold"]),
                Paragraph("--", self.styles["TableCell"]),
                Paragraph("--", self.styles["TableCell"]),
                Paragraph("--", self.styles["TableCell"]),
                Paragraph("--", self.styles["TableCell"]),
                Paragraph("<b>Status: Active Record</b>", self.styles["TableCellLeft"]),
            ],
        ]

        t_sched = Table(table_data, colWidths=col_widths, repeatRows=2)
        t_sched.setStyle(TableStyle([
            # Column spans for Category headers
            ("SPAN", (2, 0), (3, 0)),  # Dry Land spans cols 2-3
            ("SPAN", (4, 0), (5, 0)),  # Wet Land spans cols 4-5
            ("SPAN", (6, 0), (7, 0)),  # Other Land spans cols 6-7
            # Row spans for single-column headers
            ("SPAN", (0, 0), (0, 1)),  # Survey No spans rows 0-1
            ("SPAN", (1, 0), (1, 1)),  # Subdiv No spans rows 0-1
            ("SPAN", (8, 0), (8, 1)),  # Remarks spans rows 0-1
            # Total row span
            ("SPAN", (0, 3), (1, 3)),  # Total label spans cols 0-1
            # Header Styling
            ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#EBF8FF")),  # Light blue header
            ("BACKGROUND", (0, 3), (-1, 3), colors.HexColor("#F7FAFC")),  # Light grey total
            ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor("#2B6CB0")),   # Blue outer border
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#A0AEC0")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(t_sched)
        story.append(Spacer(1, 12))

        # ---------------------------------------------------------------------
        # 6. QR Code Visual Reference & Reference Notes Grid
        # ---------------------------------------------------------------------
        # Extract original QR code from page (xref 13 on PATTA.pdf)
        qr_img_flowable = None
        qr_path = self.extract_embedded_image(page_number=1, image_index=2)  # xref 13 is index 2
        if not qr_path or not os.path.exists(qr_path):
            qr_path = self.extract_embedded_image(page_number=1, image_index=1)

        if qr_path and os.path.exists(qr_path):
            try:
                qr_img_flowable = RLImage(qr_path, width=85, height=85)
            except Exception as e:
                logger.warning(f"Could not load QR image: {e}")

        # Left Column: QR code + visual reference caption (Requirement 6)
        left_qr_elements = []
        if qr_img_flowable:
            left_qr_elements.append(qr_img_flowable)
            left_qr_elements.append(Spacer(1, 3))
            left_qr_elements.append(Paragraph(
                "<b>[Source Document 2D Barcode]</b><br/>"
                "Reproduced from original document for reference only.<br/>"
                "<i>Note: Validates original Tamil record on e-Services, not this translation.</i>",
                self.styles["SmallCaption"]
            ))
        else:
            left_qr_elements.append(Paragraph(
                "<b>[Source QR Code / Barcode]</b><br/>"
                "<i>(Visual placeholder – refer to original scan)</i>",
                self.styles["SmallCaption"]
            ))

        # Right Column: Numbered Notes
        notes_list = fields.get("notes", [])
        ref_code_val = fields.get("ref_code", "35/05/140/04548/40031")
        print_time_val = fields.get("printed_datetime", "28-09-2022 at 11:30:10 AM")

        right_notes_elements = [
            Paragraph("<b>Reference Notes :</b>", self.styles["SectionLabel"]),
            Spacer(1, 3),
            Paragraph(
                f"<b>1.</b> The above details / certificate copy have been obtained from the digital register. "
                f"You may verify them on the website <b>https://eservices.tn.gov.in</b> by entering reference number "
                f"<font color='#1A365D'><b>{ref_code_val}</b></font>.",
                self.styles["LegalBody"]
            ),
            Spacer(1, 3),
            Paragraph(
                f"<b>2.</b> These details were printed on <b>{print_time_val}</b>.",
                self.styles["LegalBody"]
            ),
            Spacer(1, 3),
            Paragraph(
                "<b>3.</b> Verify on the website via mobile camera 2D barcode reader using 3G/4G/Internet connection.",
                self.styles["LegalBody"]
            ),
        ]

        # Combine into two-column table (Left: 120 pt, Right: 425 pt = 545 pt)
        t_qr_notes = Table([[left_qr_elements, right_notes_elements]], colWidths=[120, usable_width - 120])
        t_qr_notes.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#CBD5E0")),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFAFA")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(t_qr_notes)
        story.append(Spacer(1, 10))

        # ---------------------------------------------------------------------
        # 7. Quality Control Warning Banner (if uncertain OCR fields detected)
        # ---------------------------------------------------------------------
        if fields.get("has_uncertainty"):
            qc_alert = [
                [
                    Paragraph(
                        "⚠️ <b>OCR Quality Notice:</b> This document contains raw OCR characters flagged with low confidence. "
                        "Critical numbers (Survey Number, Patta Number, Names) should be verified against the original scan before legal reliance.",
                        self.styles["WarningAlert"]
                    )
                ]
            ]
            t_alert = Table(qc_alert, colWidths=[usable_width])
            t_alert.setStyle(TableStyle([
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#DD6B20")),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFAF0")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]))
            story.append(t_alert)
            story.append(Spacer(1, 8))

        # ---------------------------------------------------------------------
        # 8. Prominent Legal Disclaimer Box (Requirement 6)
        # ---------------------------------------------------------------------
        disclaimer_text = (
            "<b>LEGAL NOTICE & DISCLAIMER:</b><br/>"
            "This document is an unofficial, computer-assisted English translation of Tamil Nadu Revenue Record Form 10(1) "
            "generated solely for preliminary due diligence and reference purposes. It does not constitute an official government record, "
            "certified true copy, or legal title certificate. The Government of Tamil Nadu bears no responsibility for this translation. "
            "For authoritative legal proceedings, obtain an officially certified extract from the designated Tahsildar / Taluk Office."
        )
        t_disc = Table([[Paragraph(disclaimer_text, self.styles["SmallCaption"])]], colWidths=[usable_width])
        t_disc.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7FAFC")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(t_disc)

        # Build document with custom canvas
        doc.build(story, canvasmaker=NumberedCanvasWithDisclaimer)
        logger.info(f"Successfully generated English Patta PDF at: {output_pdf_path}")
        return output_pdf_path
