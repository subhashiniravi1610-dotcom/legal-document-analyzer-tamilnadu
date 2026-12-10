"""
Encumbrance Certificate (EC) Layout Generator.
Reconstructs Tamil Nadu Registration Department Form 15 / Form 16 Encumbrance Certificates
with search period, schedule of property, tabular search entries, and running disclaimers.
"""

import os
import re
from typing import Dict, Any, List, Optional
import fitz
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)

from app.services.document_generator.base_layout_generator import (
    BaseLayoutGenerator,
    NumberedCanvasWithDisclaimer,
)
from app.services.document_generator.coordinate_layout_replacer import CoordinateLayoutReplacer
from app.services.document_generator.ec_validation import ECTranslationValidator
from app.config import logger, DEFAULT_OCR_CONFIDENCE_THRESHOLD


class ECLayoutGenerator(BaseLayoutGenerator):
    """Generates original-layout English PDFs for Encumbrance Certificates (EC)."""

    def __init__(self, original_pdf_path: Optional[str] = None):
        super().__init__(original_pdf_path=original_pdf_path)
        self.last_validation_report: Optional[Dict[str, Any]] = None

    @staticmethod
    def _escape_html(text: str) -> str:
        return (
            (text or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    def generate(
        self,
        output_pdf_path: str,
        pages_data: List[Dict[str, Any]],
        document_category: str = "Encumbrance Certificate",
        provider_name: Optional[str] = None,
    ) -> str:
        """
        Build and save a complete, un-summarized English EC PDF preserving
        original visual layout whenever the source PDF is available.
        """
        self.last_validation_report = None

        # Primary path: preserve exact visual PDF layout via CoordinateLayoutReplacer
        if self.original_pdf_path and os.path.isfile(self.original_pdf_path):
            can_open_pdf = False
            try:
                with fitz.open(self.original_pdf_path) as src_doc:
                    can_open_pdf = len(src_doc) >= 1
            except Exception as open_err:
                logger.warning(f"Source EC PDF check failed ({self.original_pdf_path}): {open_err}")

            if can_open_pdf:
                out_path, validation_report = CoordinateLayoutReplacer.translate_ec_in_place(
                    original_pdf_path=self.original_pdf_path,
                    output_pdf_path=output_pdf_path,
                    pages_data=pages_data,
                    provider_name=provider_name,
                )
                self.last_validation_report = validation_report
                return out_path

        # Fallback path when no source PDF file is present: render EVERY page & line from pages_data
        os.makedirs(os.path.dirname(os.path.abspath(output_pdf_path)), exist_ok=True)
        page_width, page_height = self.get_source_page_dimensions(page_number=1)
        margin = 28
        usable_width = page_width - (2 * margin)

        doc = SimpleDocTemplate(
            output_pdf_path,
            pagesize=(page_width, page_height),
            leftMargin=margin,
            rightMargin=margin,
            topMargin=42,
            bottomMargin=36,
        )

        story: List[Any] = []
        page_metrics: List[Dict[str, Any]] = []
        pages = pages_data or [{"page_number": 1, "source_text": "", "translated_text": ""}]

        for idx, p in enumerate(pages):
            pnum = int(p.get("page_number") or (idx + 1))
            src_txt = p.get("source_text", "") or ""
            trans_txt = p.get("translated_text") or src_txt
            ocr_conf = float(p.get("confidence_score") or p.get("ocr_confidence") or 100.0)

            story.append(
                Paragraph(
                    "<b>UNOFFICIAL ENGLISH TRANSLATION – FOR REFERENCE ONLY</b>",
                    self.styles["GovtTitle"],
                )
            )
            story.append(
                Paragraph(
                    f"<b>{self._escape_html(document_category)} — Page {pnum}</b>",
                    self.styles["DocSubHeading"],
                )
            )
            story.append(Spacer(1, 6))

            lines = [ln.strip() for ln in trans_txt.splitlines() if ln.strip()]
            if not lines:
                lines = ["[UNREADABLE IN SOURCE]" if src_txt.strip() else "[NO TEXT ON PAGE]"]

            rows = [
                [
                    Paragraph(f"<b>{i + 1}</b>", self.styles["TableCell"]),
                    Paragraph(self._escape_html(line), self.styles["TableCellLeft"]),
                ]
                for i, line in enumerate(lines)
            ]
            table = Table(rows, colWidths=[34, usable_width - 34], repeatRows=0)
            table.setStyle(TableStyle([
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#2C5282")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]))
            story.append(table)

            if idx < len(pages) - 1:
                story.append(PageBreak())

            unreadable_cnt = sum(1 for ln in lines if "[UNREADABLE IN SOURCE]" in ln)
            page_metrics.append({
                "page_number": pnum,
                "mode": "reportlab_fallback",
                "ocr_confidence": round(ocr_conf, 2),
                "translation_confidence": 95.0 if trans_txt.strip() else 0.0,
                "total_source_blocks": len(lines),
                "translated_blocks_count": len(lines),
                "unreadable_blocks": [{"text": "[UNREADABLE IN SOURCE]", "reason": "Source page unavailable or unreadable"}] if unreadable_cnt else [],
                "low_confidence_blocks": (
                    [{"page_number": pnum, "confidence": ocr_conf, "text": src_txt[:180]}]
                    if ocr_conf < DEFAULT_OCR_CONFIDENCE_THRESHOLD
                    else []
                ),
                "inserted_boxes": [],
                "overflow_boxes": [],
                "out_of_bounds_boxes": [],
                "source_text_snapshot": src_txt,
                "translated_text_snapshot": trans_txt,
                "remaining_tamil_blocks": [
                    ln for ln in lines if re.search(r"[\u0B80-\u0BFF]", ln)
                ],
            })

        doc.build(story, canvasmaker=NumberedCanvasWithDisclaimer)
        self.last_validation_report = ECTranslationValidator.validate(
            original_pdf_path=None,
            output_pdf_path=output_pdf_path,
            page_metrics=page_metrics,
            confidence_threshold=DEFAULT_OCR_CONFIDENCE_THRESHOLD,
        )
        logger.info(f"Successfully generated English EC PDF (fallback) at: {output_pdf_path}")
        return output_pdf_path
