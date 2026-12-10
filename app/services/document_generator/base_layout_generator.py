"""
Base Layout Generator for Original-Layout English Document Generation.
Provides custom ReportLab canvas with two-pass page numbering, running disclaimers,
diagonal watermarks, styling systems, and image extraction utilities.
"""

import os
from typing import Optional, Tuple, List, Dict, Any
from pathlib import Path
import fitz  # PyMuPDF

from reportlab.lib.pagesizes import A4, landscape, portrait
from reportlab.lib import colors
from reportlab.lib.units import inch, cm, mm
pt = 1.0
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas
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

from app.config import logger, BASE_DIR


class NumberedCanvasWithDisclaimer(canvas.Canvas):
    """
    Two-pass ReportLab canvas that calculates total pages and draws
    mandatory legal disclaimers, running headers, and running footers.
    """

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
            self.draw_disclaimers_and_footers(num_pages)
            super().showPage()
        super().save()

    def draw_disclaimers_and_footers(self, total_pages: int):
        self.saveState()
        w, h = self._pagesize

        # ---------------------------------------------------------------------
        # 1. Subtle Diagonal Background Watermark
        # ---------------------------------------------------------------------
        self.setFont("Helvetica-Bold", 42)
        self.setFillColor(colors.Color(0.85, 0.85, 0.85, alpha=0.25))
        self.translate(w / 2.0, h / 2.0)
        self.rotate(45)
        self.drawCentredString(0, 0, "UNOFFICIAL TRANSLATION")
        self.restoreState()

        self.saveState()
        # ---------------------------------------------------------------------
        # 2. Top Header Disclaimer Banner (Requirement 6)
        # ---------------------------------------------------------------------
        # Top banner background box
        self.setFillColor(colors.HexColor("#FFF5F5"))  # Light crimson tint
        self.setStrokeColor(colors.HexColor("#E53E3E"))  # Muted red border
        self.setLineWidth(0.75)
        self.rect(20, h - 26, w - 40, 18, fill=True, stroke=True)

        self.setFont("Helvetica-Bold", 8.5)
        self.setFillColor(colors.HexColor("#9B2C2C"))  # Dark red
        self.drawCentredString(
            w / 2.0,
            h - 20,
            "UNOFFICIAL ENGLISH TRANSLATION – FOR REFERENCE ONLY | NOT AN OFFICIAL GOVERNMENT DOCUMENT",
        )

        # ---------------------------------------------------------------------
        # 3. Bottom Footer (Requirement 6)
        # ---------------------------------------------------------------------
        self.setStrokeColor(colors.HexColor("#CBD5E0"))
        self.setLineWidth(0.5)
        self.line(25, 26, w - 25, 26)

        self.setFont("Helvetica", 7.5)
        self.setFillColor(colors.HexColor("#4A5568"))
        self.drawString(
            25,
            16,
            "Source Document Translation | AI Legal Property Document Analyzer – Tamil Nadu",
        )

        page_str = f"Page {self._pageNumber} of {total_pages}"
        self.drawRightString(w - 25, 16, page_str)

        self.restoreState()


class BaseLayoutGenerator:
    """Base class for layout-aware PDF generation."""

    def __init__(self, original_pdf_path: Optional[str] = None):
        self.original_pdf_path = original_pdf_path
        self.styles = getSampleStyleSheet()
        self._init_custom_styles()

    def _init_custom_styles(self):
        """Register custom typography styles matching legal and government formats."""
        # Top Government Title
        self.styles.add(ParagraphStyle(
            name="GovtTitle",
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            alignment=1,  # Center
            textColor=colors.HexColor("#1A365D"),  # Navy blue
        ))
        # Document Heading
        self.styles.add(ParagraphStyle(
            name="DocHeading",
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            alignment=1,
            textColor=colors.HexColor("#2C5282"),
        ))
        # Sub-heading
        self.styles.add(ParagraphStyle(
            name="DocSubHeading",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=12,
            alignment=1,
            textColor=colors.HexColor("#2D3748"),
        ))
        # Section Label
        self.styles.add(ParagraphStyle(
            name="SectionLabel",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#1A202C"),
        ))
        # Body / Normal Legal Text
        self.styles.add(ParagraphStyle(
            name="LegalBody",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.5,
            textColor=colors.HexColor("#2D3748"),
        ))
        # Legal Body Justified
        self.styles.add(ParagraphStyle(
            name="LegalBodyJustified",
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            alignment=4,  # Justified
            textColor=colors.HexColor("#2D3748"),
        ))
        # Table Header
        self.styles.add(ParagraphStyle(
            name="TableHeader",
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=9.5,
            alignment=1,
            textColor=colors.HexColor("#1A365D"),
        ))
        # Table Cell
        self.styles.add(ParagraphStyle(
            name="TableCell",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            alignment=1,
            textColor=colors.HexColor("#2D3748"),
        ))
        # Table Cell Left
        self.styles.add(ParagraphStyle(
            name="TableCellLeft",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            alignment=0,
            textColor=colors.HexColor("#2D3748"),
        ))
        # Table Cell Bold
        self.styles.add(ParagraphStyle(
            name="TableCellBold",
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            alignment=1,
            textColor=colors.HexColor("#1A202C"),
        ))
        # Small Caption / Disclaimer
        self.styles.add(ParagraphStyle(
            name="SmallCaption",
            fontName="Helvetica-Oblique",
            fontSize=6.5,
            leading=8.5,
            alignment=1,
            textColor=colors.HexColor("#718096"),
        ))
        # Legal Warning Alert Text
        self.styles.add(ParagraphStyle(
            name="WarningAlert",
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=colors.HexColor("#975A16"),
        ))

    def get_source_page_dimensions(self, page_number: int = 1) -> Tuple[float, float]:
        """
        Extract page dimensions and orientation directly from source PDF using PyMuPDF.
        Ensures 100% page size fidelity. Defaults to standard A4 (595.28, 841.89).
        """
        if self.original_pdf_path and os.path.exists(self.original_pdf_path):
            try:
                doc = fitz.open(self.original_pdf_path)
                idx = max(0, min(page_number - 1, len(doc) - 1))
                page = doc[idx]
                rect = page.rect
                width = float(rect.width)
                height = float(rect.height)
                doc.close()
                return (width, height)
            except Exception as e:
                logger.warning(f"Failed to read source dimensions: {e}. Falling back to A4.")
        return A4

    def extract_embedded_image(self, page_number: int, image_index: int = 0) -> Optional[str]:
        """
        Extract an embedded image (emblem, QR code, barcode) from original PDF and save to disk.
        Returns the absolute filepath to the extracted PNG image.
        """
        if not self.original_pdf_path or not os.path.exists(self.original_pdf_path):
            return None

        try:
            doc = fitz.open(self.original_pdf_path)
            idx = max(0, min(page_number - 1, len(doc) - 1))
            page = doc[idx]
            images = page.get_images()
            if not images or image_index >= len(images):
                doc.close()
                return None

            img_info = images[image_index]
            xref = img_info[0]
            base_image = doc.extract_image(xref)
            image_bytes = base_image["image"]
            ext = base_image["ext"]

            out_dir = BASE_DIR / "storage" / "extracted_assets"
            out_dir.mkdir(parents=True, exist_ok=True)
            doc_stem = Path(self.original_pdf_path).stem
            out_file = out_dir / f"{doc_stem}_p{page_number}_img{image_index}.{ext}"
            with open(out_file, "wb") as f:
                f.write(image_bytes)

            doc.close()
            return str(out_file)
        except Exception as e:
            logger.warning(f"Error extracting image {image_index} from page {page_number}: {e}")
            return None
