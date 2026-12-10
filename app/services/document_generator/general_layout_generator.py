"""
General Document Layout Generator.
Reconstructs any supported Tamil Nadu property document into a clean,
structured multi-page English PDF with preserved page order, headings,
paragraphs, and running legal disclaimers.
"""

from typing import Dict, Any, List, Optional
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
    PageBreak,
)

from app.services.document_generator.base_layout_generator import (
    BaseLayoutGenerator,
    NumberedCanvasWithDisclaimer,
)
from app.config import logger


class GeneralLayoutGenerator(BaseLayoutGenerator):
    """Fallback / general layout generator for any property document category."""

    def generate(
        self,
        output_pdf_path: str,
        pages_data: List[Dict[str, Any]],
        document_category: str = "Property Document",
    ) -> str:
        """Build and save the English PDF."""
        total_pages = len(pages_data)
        page_width, page_height = self.get_source_page_dimensions(page_number=1)
        margin = 32
        usable_width = page_width - (2 * margin)

        doc = SimpleDocTemplate(
            output_pdf_path,
            pagesize=(page_width, page_height),
            leftMargin=margin,
            rightMargin=margin,
            topMargin=36,
            bottomMargin=36,
        )

        story = []

        for p_idx, page_info in enumerate(pages_data):
            page_num = page_info.get("page_number", p_idx + 1)
            text = page_info.get("translated_text", "") or page_info.get("source_text", "")

            # Header on each page
            story.append(Paragraph(f"<b>TAMIL NADU PROPERTY DOCUMENT – {document_category.upper()}</b>", self.styles["GovtTitle"]))
            story.append(Spacer(1, 2))
            story.append(Paragraph(f"<b>(English Translation – Page {page_num} of {total_pages})</b>", self.styles["DocSubHeading"]))
            story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#2C5282"), spaceAfter=8, spaceBefore=4))

            # Split text into paragraphs
            safe_text = (
                text.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            for line in safe_text.splitlines():
                line_str = line.strip()
                if not line_str:
                    continue
                story.append(Paragraph(line_str, self.styles["LegalBodyJustified"]))
                story.append(Spacer(1, 4))

            if p_idx < total_pages - 1:
                story.append(PageBreak())

        doc.build(story, canvasmaker=NumberedCanvasWithDisclaimer)
        logger.info(f"Successfully generated {total_pages}-page General English PDF at: {output_pdf_path}")
        return output_pdf_path
