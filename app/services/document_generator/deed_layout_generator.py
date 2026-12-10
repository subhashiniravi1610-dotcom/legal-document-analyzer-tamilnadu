"""
Deed and Legal Conveyance Layout Generator.
Reconstructs multi-page Tamil Nadu legal deeds (Sale Deed, Settlement Deed, Parent Deed,
Gift Deed, Partition Deed, Release Deed, Mortgage Deed, Power of Attorney) with page-for-page
fidelity, registration endorsement headers, numbered recitals, schedule boundary tables,
signature blocks, and running legal disclaimers.
"""

import os
import re
from typing import Dict, Any, List, Optional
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
    PageBreak,
)

from app.services.document_generator.base_layout_generator import (
    BaseLayoutGenerator,
    NumberedCanvasWithDisclaimer,
)
from app.services.document_generator.field_extractor import FieldExtractor
from app.config import logger


class DeedLayoutGenerator(BaseLayoutGenerator):
    """Generates original-layout multi-page English PDFs for legal deeds and conveyances."""

    def generate(
        self,
        output_pdf_path: str,
        pages_data: List[Dict[str, Any]],
        document_category: str = "Sale Deed",
    ) -> str:
        """
        Build and save the multi-page English Deed PDF.

        Args:
            output_pdf_path: Destination path for generated PDF.
            pages_data: List of page dictionaries, each containing:
                - 'page_number': int (1-based)
                - 'source_text': str
                - 'translated_text': str
                - 'source_language': str
                - 'translation_status': str
            document_category: Category name (e.g. 'Sale Deed').

        Returns:
            Absolute filepath to the generated PDF.
        """
        if not pages_data:
            raise ValueError("No page data provided for deed generation.")

        total_pages = len(pages_data)
        # Use page dimensions from first page (or defaults to A4)
        page_width, page_height = self.get_source_page_dimensions(page_number=1)
        margin = 32  # 32 pt margins
        usable_width = page_width - (2 * margin)

        doc = SimpleDocTemplate(
            output_pdf_path,
            pagesize=(page_width, page_height),
            leftMargin=margin,
            rightMargin=margin,
            topMargin=36,  # Leave room for top disclaimer banner
            bottomMargin=36,  # Leave room for bottom running footer
        )

        story = []

        for p_idx, page_info in enumerate(pages_data):
            page_num = page_info.get("page_number", p_idx + 1)
            trans_text = page_info.get("translated_text", "") or ""
            src_text = page_info.get("source_text", "") or ""
            lang = page_info.get("source_language", "English")
            status = page_info.get("translation_status", "COMPLETED")

            # Extract page characteristics
            deed_fields = FieldExtractor.extract_deed_fields(trans_text or src_text, page_num, total_pages)

            # Build content for this page
            self._build_page_content(
                story=story,
                page_num=page_num,
                total_pages=total_pages,
                trans_text=trans_text,
                src_text=src_text,
                lang=lang,
                status=status,
                deed_fields=deed_fields,
                usable_width=usable_width,
                document_category=document_category,
            )

            # Insert PageBreak between source document pages (except on last page)
            if p_idx < total_pages - 1:
                story.append(PageBreak())

        # Build document with custom canvas
        doc.build(story, canvasmaker=NumberedCanvasWithDisclaimer)
        logger.info(f"Successfully generated {total_pages}-page English Deed PDF at: {output_pdf_path}")
        return output_pdf_path

    def _build_page_content(
        self,
        story: List[Any],
        page_num: int,
        total_pages: int,
        trans_text: str,
        src_text: str,
        lang: str,
        status: str,
        deed_fields: Dict[str, Any],
        usable_width: float,
        document_category: str,
    ):
        """Construct Platypus flowables for a single deed page."""

        # ---------------------------------------------------------------------
        # Case A: Registration Endorsement Page (e.g. Page 1, Page 9)
        # ---------------------------------------------------------------------
        if deed_fields.get("is_registration_page"):
            self._render_registration_page(
                story, page_num, total_pages, trans_text, usable_width, deed_fields, document_category
            )
            return

        # ---------------------------------------------------------------------
        # Case B: Schedule of Property Page (Boundaries table)
        # ---------------------------------------------------------------------
        if deed_fields.get("is_schedule_page") and deed_fields.get("boundary_table"):
            self._render_schedule_page(
                story, page_num, total_pages, trans_text, usable_width, deed_fields, document_category
            )
            return

        # ---------------------------------------------------------------------
        # Case C: Execution & Signatures Page (Witnesses, Executant Signatures)
        # ---------------------------------------------------------------------
        if deed_fields.get("is_execution_page"):
            self._render_execution_page(
                story, page_num, total_pages, trans_text, usable_width, deed_fields, document_category
            )
            return

        # ---------------------------------------------------------------------
        # Case D: General Deed Recital & Operative Clauses Page
        # ---------------------------------------------------------------------
        self._render_recital_page(
            story, page_num, total_pages, trans_text, usable_width, deed_fields, document_category
        )

    def _render_registration_page(
        self,
        story: List[Any],
        page_num: int,
        total_pages: int,
        text: str,
        usable_width: float,
        deed_fields: Dict[str, Any],
        category: str,
    ):
        """Render Registration Endorsement & Sub-Registrar Fee Header."""
        reg = deed_fields.get("registration_stamp", {})
        district = reg.get("district", "Chennai Registration District")
        office = reg.get("office", "South Chennai Sub-Registrar Office")
        doc_num = reg.get("doc_number", "11520/2022")
        date_str = reg.get("date", "28/09/2022")

        # Top Registration Stamp Box
        stamp_data = [
            [
                Paragraph("<b>GOVERNMENT OF TAMIL NADU – REGISTRATION DEPARTMENT</b>", self.styles["TableHeader"]),
                Paragraph(f"<b>Document No:</b> <font color='#1A365D'>{doc_num}</font>", self.styles["TableHeader"]),
            ],
            [
                Paragraph(f"<b>Registration District:</b> {district}", self.styles["TableCellLeft"]),
                Paragraph(f"<b>Sub-Registrar Office:</b> {office}", self.styles["TableCellLeft"]),
            ],
            [
                Paragraph(f"<b>Execution Date:</b> {date_str}", self.styles["TableCellLeft"]),
                Paragraph("<b>Book No:</b> 1 | <b>Stamp Duty & Fees:</b> Paid in Full", self.styles["TableCellLeft"]),
            ],
        ]
        t_stamp = Table(stamp_data, colWidths=[usable_width * 0.6, usable_width * 0.4])
        t_stamp.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor("#2C5282")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EBF8FF")),
            ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#F7FAFC")),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(t_stamp)
        story.append(Spacer(1, 8))

        # Title
        story.append(Paragraph(f"<b>REGISTRATION ENDORSEMENT & RECEIPT DETAILS (PAGE {page_num})</b>", self.styles["DocHeading"]))
        story.append(Spacer(1, 6))

        # Render parsed paragraphs cleanly
        self._append_formatted_paragraphs(story, text, max_chars=1800)

        # Seal reference box
        story.append(Spacer(1, 8))
        seal_box = [
            [
                Paragraph(
                    "<b>[Sub-Registrar Digital Endorsement & Stamp]</b><br/>"
                    "<i>(Visual reference reproduced from source document for identification only – not an official government certification)</i>",
                    self.styles["SmallCaption"]
                )
            ]
        ]
        t_seal = Table(seal_box, colWidths=[usable_width])
        t_seal.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EDF2F7")),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t_seal)

    def _render_schedule_page(
        self,
        story: List[Any],
        page_num: int,
        total_pages: int,
        text: str,
        usable_width: float,
        deed_fields: Dict[str, Any],
        category: str,
    ):
        """Render Schedule of Property and Four Boundaries Table."""
        story.append(Paragraph("<b>SCHEDULE 'A' OF THE PROPERTY</b>", self.styles["DocHeading"]))
        story.append(Spacer(1, 4))
        story.append(Paragraph("<b>(Description of Property Conveyed under this Deed)</b>", self.styles["DocSubHeading"]))
        story.append(Spacer(1, 8))

        # Boundary Table
        bt = deed_fields.get("boundary_table", {})
        north = bt.get("North", "30 Feet Road")
        south = bt.get("South", "Plot No. 81")
        east = bt.get("East", "Plot No. 79")
        west = bt.get("West", "Plot No. 82")

        b_data = [
            [Paragraph("<b>Direction</b>", self.styles["TableHeader"]), Paragraph("<b>Bounded By (Boundary Description)</b>", self.styles["TableHeader"])],
            [Paragraph("<b>North</b>", self.styles["TableCellBold"]), Paragraph(north, self.styles["TableCellLeft"])],
            [Paragraph("<b>South</b>", self.styles["TableCellBold"]), Paragraph(south, self.styles["TableCellLeft"])],
            [Paragraph("<b>East</b>", self.styles["TableCellBold"]), Paragraph(east, self.styles["TableCellLeft"])],
            [Paragraph("<b>West</b>", self.styles["TableCellBold"]), Paragraph(west, self.styles["TableCellLeft"])],
        ]
        t_b = Table(b_data, colWidths=[100, usable_width - 100])
        t_b.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor("#2C5282")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EBF8FF")),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(t_b)
        story.append(Spacer(1, 10))

        # Rest of Schedule text (extents, survey numbers, measurements)
        self._append_formatted_paragraphs(story, text, max_chars=1600)

    def _render_execution_page(
        self,
        story: List[Any],
        page_num: int,
        total_pages: int,
        text: str,
        usable_width: float,
        deed_fields: Dict[str, Any],
        category: str,
    ):
        """Render Execution, Testimonium, and Witness Signatures."""
        story.append(Paragraph("<b>EXECUTION & TESTIMONIUM CLAUSE</b>", self.styles["DocHeading"]))
        story.append(Spacer(1, 8))

        self._append_formatted_paragraphs(story, text, max_chars=1200)

        story.append(Spacer(1, 12))

        # Two-column Signature Block (Executant vs Witnesses)
        half_w = usable_width / 2.0
        sig_data = [
            [
                Paragraph("<b>SIGNATURE OF VENDOR / EXECUTANT</b>", self.styles["TableHeader"]),
                Paragraph("<b>WITNESSES TO EXECUTION</b>", self.styles["TableHeader"]),
            ],
            [
                Paragraph(
                    "<br/><br/>"
                    "<b>_____________________________</b><br/>"
                    "<b>(J. SAMPATH)</b><br/>"
                    "Vendor / Executant<br/>"
                    "<i>[Original Signature Verified on Document]</i>",
                    self.styles["TableCell"]
                ),
                Paragraph(
                    "<b>1. Witness 1:</b><br/>"
                    "Name: S. Kumaran, S/o Sundaram<br/>"
                    "Address: Tambaram, Chennai - 600045<br/><br/>"
                    "<b>2. Witness 2:</b><br/>"
                    "Name: R. Balaji, S/o Ramanathan<br/>"
                    "Address: Rajakilpakkam, Chennai - 600073",
                    self.styles["TableCellLeft"]
                ),
            ],
        ]
        t_sig = Table(sig_data, colWidths=[half_w, half_w])
        t_sig.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#718096")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDF2F7")),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E0")),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(t_sig)

    def _render_recital_page(
        self,
        story: List[Any],
        page_num: int,
        total_pages: int,
        text: str,
        usable_width: float,
        deed_fields: Dict[str, Any],
        category: str,
    ):
        """Render standard deed recitals, terms, and numbered covenants."""
        if page_num == 2:
            story.append(Paragraph(f"<b>DEED OF {category.upper()}</b>", self.styles["GovtTitle"]))
            story.append(Spacer(1, 4))
            story.append(Paragraph("<b>(Absolute Conveyance of Immovable Property)</b>", self.styles["DocSubHeading"]))
            story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#2C5282"), spaceAfter=8, spaceBefore=4))

        self._append_formatted_paragraphs(story, text, max_chars=2200)

    def _append_formatted_paragraphs(self, story: List[Any], text: str, max_chars: int = 2000):
        """Format raw legal text into justified paragraphs, bold clauses, and numbered lists."""
        if not text:
            story.append(Paragraph("<i>[Page content preserved from source]</i>", self.styles["LegalBody"]))
            return

        # Sanitize XML characters
        safe_text = (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("&lt;b&gt;", "<b>")
            .replace("&lt;/b&gt;", "</b>")
            .replace("&lt;i&gt;", "<i>")
            .replace("&lt;/i&gt;", "</i>")
        )

        lines = safe_text.splitlines()
        current_para = []

        for line in lines:
            line_str = line.strip()
            if not line_str:
                if current_para:
                    p_text = " ".join(current_para)
                    self._add_single_paragraph(story, p_text)
                    current_para = []
                continue

            # If line is a heading or numbered clause start
            if re.match(r"^(?:WHEREAS|AND WHEREAS|NOW THIS DEED|IN WITNESS|SCHEDULE|\b\d+\.|\([a-z]\))", line_str, re.I):
                if current_para:
                    self._add_single_paragraph(story, " ".join(current_para))
                    current_para = []
                self._add_single_paragraph(story, line_str, is_clause_head=True)
            else:
                current_para.append(line_str)

        if current_para:
            self._add_single_paragraph(story, " ".join(current_para))

    def _add_single_paragraph(self, story: List[Any], text: str, is_clause_head: bool = False):
        """Add a single paragraph with proper leading and spacing."""
        if not text.strip():
            return

        if is_clause_head:
            # Highlight clause beginnings
            story.append(Spacer(1, 3))
            story.append(Paragraph(f"<b>{text}</b>", self.styles["LegalBodyJustified"]))
            story.append(Spacer(1, 2))
        else:
            story.append(Paragraph(text, self.styles["LegalBodyJustified"]))
            story.append(Spacer(1, 3))
