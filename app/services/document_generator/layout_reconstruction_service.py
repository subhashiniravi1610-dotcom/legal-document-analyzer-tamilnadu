"""
Layout Reconstruction Service.
Orchestrates layout-aware English document generation for all Tamil Nadu property documents.
Provides multi-page PDF generation, automatic OCR/translation fallback, PyMuPDF page-to-image
rendering for side-by-side preview, and audit logging.
"""

import json
import os
from pathlib import Path
from typing import Dict, Any, List, Optional
import fitz  # PyMuPDF

from app.database.connection import get_db_session
from app.database.models import Document, ExtractedPage, Translation
from app.services.audit_service import AuditService
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.translation_service import TranslationService
from app.services.document_generator.coordinate_layout_replacer import CoordinateLayoutReplacer
from app.services.document_generator.patta_layout_generator import PattaLayoutGenerator
from app.services.document_generator.deed_layout_generator import DeedLayoutGenerator
from app.services.document_generator.ec_layout_generator import ECLayoutGenerator
from app.services.document_generator.general_layout_generator import GeneralLayoutGenerator
from app.utils.validators import is_safe_path
from app.config import TRANSLATED_PDF_STORAGE_DIR, BASE_DIR, logger


class LayoutReconstructionService:
    """Service for generating and rendering original-layout English PDF documents."""

    @classmethod
    def generate_translated_pdf(
        cls,
        document_id: int,
        force_regenerate: bool = False,
        provider_name: Optional[str] = None,
    ) -> str:
        """
        Generate an English PDF that closely reproduces the original document layout.

        Args:
            document_id: Database ID of the document.
            force_regenerate: If True, re-generates even if a generated PDF already exists.

        Returns:
            Absolute or relative file path to the generated English PDF.
        """
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                raise ValueError(f"Document with ID {document_id} not found.")

            # Check existing generated PDF
            if doc.translated_pdf_path and not force_regenerate:
                full_path = (BASE_DIR / doc.translated_pdf_path).resolve()
                if full_path.exists() and full_path.stat().st_size > 1000:
                    logger.info(f"Reusing existing translated PDF for doc {document_id}: {full_path}")
                    return str(full_path)

            doc_category = doc.document_category or "Property Document"
            orig_filename = doc.original_filename or f"doc_{document_id}.pdf"
            orig_storage_path = str((BASE_DIR / doc.storage_path).resolve()) if not os.path.isabs(doc.storage_path) else doc.storage_path

            # Check if extracted pages exist
            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )

        # Automatic Processing Workflow: Step 3 & 4 (Requirement 1)
        # If pages not yet extracted in Phase 2, extract now
        if not pages:
            logger.info(f"No extracted pages for doc {document_id}. Running DocumentIntelligenceService...")
            DocumentIntelligenceService.process_document(document_id)

        # Check translations
        with get_db_session() as session:
            translations = (
                session.query(Translation)
                .filter_by(document_id=document_id)
                .all()
            )

        # If translations missing, run batch translation now
        if not translations:
            logger.info(f"No translations found for doc {document_id}. Running TranslationService...")
            TranslationService.translate_document(document_id)

        # Refresh pages and translations from database
        with get_db_session() as session:
            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )
            trans_by_page = {
                t.page_id: t
                for t in session.query(Translation).filter_by(document_id=document_id).all()
            }

            pages_data: List[Dict[str, Any]] = []
            for p in pages:
                t = trans_by_page.get(p.page_id)
                # Prioritize manually reviewed text if available
                src_txt = p.reviewed_text if (p.is_reviewed and p.reviewed_text) else (p.extracted_text or "")
                trans_txt = t.translated_text if t else (p.translated_text or src_txt)
                pages_data.append({
                    "page_number": p.page_number,
                    "source_text": src_txt,
                    "translated_text": trans_txt,
                    "source_language": p.detected_language or (t.source_language if t else "Tamil"),
                    "translation_status": t.translation_status if t else (p.translation_status or "COMPLETED"),
                    "confidence_score": p.confidence_score,
                })

        # Destination filename & path
        stem = Path(orig_filename).stem
        out_filename = f"translated_{document_id}_{stem}.pdf"
        out_path = (TRANSLATED_PDF_STORAGE_DIR / out_filename).resolve()

        # Determine document type & select appropriate layout generator
        cat_lower = doc_category.lower()
        first_page_text = pages_data[0]["source_text"] if pages_data else ""
        is_patta = (
            "patta" in cat_lower
            or "chitta" in cat_lower
            or "10(1)" in first_page_text
            or "நில உரிமை விபரங்கள்" in first_page_text
        )

        is_ec = "encumbrance" in cat_lower or " ec" in cat_lower or cat_lower == "ec"

        is_deed = (
            "deed" in cat_lower
            or "conveyance" in cat_lower
            or "mortgage" in cat_lower
            or "power of attorney" in cat_lower
            or len(pages_data) > 1
        )

        if is_patta:
            logger.info(f"Document {document_id} matched as Patta / Chitta Form 10(1) layout.")
            if orig_storage_path and os.path.exists(orig_storage_path):
                CoordinateLayoutReplacer.translate_patta_in_place(
                    original_pdf_path=orig_storage_path,
                    output_pdf_path=str(out_path),
                    source_text=pages_data[0]["source_text"],
                    translated_text=pages_data[0]["translated_text"],
                )
            else:
                gen = PattaLayoutGenerator(original_pdf_path=orig_storage_path)
                gen.generate(
                    output_pdf_path=str(out_path),
                    source_text=pages_data[0]["source_text"],
                    translated_text=pages_data[0]["translated_text"],
                )
        elif is_ec:
            logger.info(f"Document {document_id} matched as Encumbrance Certificate layout.")
            gen = ECLayoutGenerator(original_pdf_path=orig_storage_path)
            gen.generate(
                output_pdf_path=str(out_path),
                pages_data=pages_data,
                document_category=doc_category,
                provider_name=provider_name,
            )
            if getattr(gen, "last_validation_report", None):
                val_path = out_path.with_name(f"{out_path.stem}_validation.json").resolve()
                if is_safe_path(val_path, TRANSLATED_PDF_STORAGE_DIR.resolve()):
                    with open(val_path, "w", encoding="utf-8") as vf:
                        json.dump(gen.last_validation_report, vf, indent=2, ensure_ascii=False)
                else:
                    logger.warning(f"Refused writing validation report outside storage root: {val_path}")
        elif is_deed:
            logger.info(f"Document {document_id} matched as Legal Deed layout ({len(pages_data)} pages).")
            gen = DeedLayoutGenerator(original_pdf_path=orig_storage_path)
            gen.generate(
                output_pdf_path=str(out_path),
                pages_data=pages_data,
                document_category=doc_category,
            )
        else:
            logger.info(f"Document {document_id} matched as General Document layout.")
            gen = GeneralLayoutGenerator(original_pdf_path=orig_storage_path)
            gen.generate(
                output_pdf_path=str(out_path),
                pages_data=pages_data,
                document_category=doc_category,
            )

        # Store generated PDF relative path in Document record
        rel_path = os.path.relpath(out_path, BASE_DIR).replace("\\", "/")
        with get_db_session() as session:
            doc_rec = session.query(Document).filter_by(document_id=document_id).first()
            if doc_rec:
                doc_rec.translated_pdf_path = rel_path
                session.commit()

        AuditService.log_action(
            action="GENERATE_TRANSLATED_PDF",
            entity_type="DOCUMENT",
            entity_id=str(document_id),
            details=f"Generated original-layout English PDF: {out_filename} ({len(pages_data)} pages)",
        )

        return str(out_path)

    @classmethod
    def render_pdf_page_to_image(
        cls,
        pdf_path: str,
        page_number: int = 1,
        dpi: int = 150,
    ) -> Optional[bytes]:
        """
        Render a single page of a PDF document directly into PNG bytes using PyMuPDF.

        Args:
            pdf_path: Path to PDF file.
            page_number: 1-based page number.
            dpi: Resolution (default: 150 dpi for sharp crisp rendering).

        Returns:
            PNG image bytes or None if error.
        """
        full_path = (BASE_DIR / pdf_path).resolve() if not os.path.isabs(pdf_path) else Path(pdf_path)
        if not full_path.exists():
            logger.warning(f"PDF file not found for rendering: {full_path}")
            return None

        try:
            doc = fitz.open(str(full_path))
            idx = max(0, min(page_number - 1, len(doc) - 1))
            page = doc[idx]
            pix = page.get_pixmap(dpi=dpi)
            img_bytes = pix.tobytes("png")
            doc.close()
            return img_bytes
        except Exception as e:
            logger.error(f"Error rendering PDF page {page_number} to image: {e}", exc_info=True)
            return None

    @classmethod
    def get_translated_pdf_path(cls, document_id: int) -> Optional[str]:
        """Get the absolute path to the generated English PDF if it exists."""
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc or not doc.translated_pdf_path:
                return None

            full_path = (BASE_DIR / doc.translated_pdf_path).resolve()
            return str(full_path) if full_path.exists() else None

    @classmethod
    def get_validation_report(cls, document_id: int) -> Optional[Dict[str, Any]]:
        """Load the persisted translation quality validation JSON report if present."""
        pdf_path_str = cls.get_translated_pdf_path(document_id)
        if not pdf_path_str:
            return None
        pdf_path = Path(pdf_path_str).resolve()
        val_path = pdf_path.with_name(f"{pdf_path.stem}_validation.json").resolve()
        if not is_safe_path(val_path, TRANSLATED_PDF_STORAGE_DIR.resolve()):
            logger.warning(f"Blocked unsafe validation report path access: {val_path}")
            return None
        if not val_path.exists():
            return None
        try:
            with open(val_path, "r", encoding="utf-8") as vf:
                return json.load(vf)
        except Exception as e:
            logger.warning(f"Failed to load validation report {val_path}: {e}")
            return None
