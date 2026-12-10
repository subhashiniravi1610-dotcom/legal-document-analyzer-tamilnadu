"""
Document Intelligence Service.

Coordinates:
- Hybrid PDF extraction (Native digital text first; fallback to image OCR).
- Image file processing (JPG/PNG).
- Page rendering via PyMuPDF at high DPI.
- Image preprocessing via ImagePreprocessingService.
- Multilingual OCR (Tamil, English, Mixed) via OCR engines.
- Page-level language detection via LanguageDetectionService.
- Extraction quality assessment and confidence scoring.
- Database persistence in DocumentProcessing and ExtractedPage models.
"""

import io
import os
import fitz  # PyMuPDF
from PIL import Image
from typing import Optional, Dict, Any, List, Callable
from sqlalchemy.orm import selectinload

from app.database.connection import get_db_session
from app.database.models import Document, DocumentProcessing, ExtractedPage, utc_now
from app.services.image_preprocessing import ImagePreprocessingService
from app.services.language_detection import LanguageDetectionService
from app.services.ocr.ocr_factory import get_ocr_engine
from app.services.audit_service import AuditService
from app.config import logger


class DocumentIntelligenceService:
    """Service orchestrating PDF and image document text extraction and OCR."""

    MIN_DIGITAL_TEXT_CHARS = 40  # Minimum character count to qualify as digital PDF text

    @classmethod
    def process_document(
        cls,
        document_id: int,
        force_ocr: bool = False,
        ocr_engine_name: Optional[str] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> Dict[str, Any]:
        """
        Process an entire document page by page.
        Extracts digital text or runs OCR on scanned pages.
        Persists results to document_processing and extracted_pages.

        Args:
            document_id: ID of the document in database.
            force_ocr: If True, skips digital text extraction and forces OCR.
            ocr_engine_name: Name of preferred OCR engine ('easyocr', 'tesseract').
            progress_callback: Optional callback(current_page, total_pages, status_text).

        Returns:
            Dict containing processing summary and status.
        """
        logger.info(f"Starting document intelligence processing for document_id={document_id} (force_ocr={force_ocr})")

        # 1. Fetch document record
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                raise ValueError(f"Document with ID {document_id} not found.")

            file_path = doc.storage_path
            original_filename = doc.original_filename
            file_type = (doc.file_type or "").lower()

        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Underlying document file not found at: {file_path}")

        # 2. Initialize or update DocumentProcessing record
        processing_id = cls._init_processing_record(document_id)

        try:
            # 3. Determine if file is PDF or image
            is_pdf = file_type == "pdf" or file_path.lower().endswith(".pdf")

            if is_pdf:
                summary = cls._process_pdf(
                    document_id=document_id,
                    processing_id=processing_id,
                    file_path=file_path,
                    original_filename=original_filename,
                    force_ocr=force_ocr,
                    ocr_engine_name=ocr_engine_name,
                    progress_callback=progress_callback,
                )
            else:
                summary = cls._process_single_image(
                    document_id=document_id,
                    processing_id=processing_id,
                    file_path=file_path,
                    original_filename=original_filename,
                    ocr_engine_name=ocr_engine_name,
                    progress_callback=progress_callback,
                )

            # Log audit trail
            AuditService.log_action(
                action="PROCESS_DOCUMENT",
                entity_type="DOCUMENT",
                entity_id=str(document_id),
                details=f"Processed document '{original_filename}': {summary['processed_pages']}/{summary['total_pages']} pages successful.",
            )

            return summary

        except Exception as e:
            logger.error(f"Error during document processing for document_id={document_id}: {str(e)}", exc_info=True)
            cls._update_processing_failure(processing_id, str(e))
            raise

    @classmethod
    def _init_processing_record(cls, document_id: int) -> int:
        """Create or reset DocumentProcessing record in database."""
        with get_db_session() as session:
            proc = session.query(DocumentProcessing).filter_by(document_id=document_id).first()
            if not proc:
                proc = DocumentProcessing(
                    document_id=document_id,
                    processing_status="IN_PROGRESS",
                    total_pages=0,
                    processed_pages=0,
                    failed_pages=0,
                    started_at=utc_now(),
                    completed_at=None,
                    error_message=None,
                )
                session.add(proc)
            else:
                proc.processing_status = "IN_PROGRESS"
                proc.started_at = utc_now()
                proc.completed_at = None
                proc.error_message = None
            session.commit()
            return proc.processing_id

    @classmethod
    def _process_pdf(
        cls,
        document_id: int,
        processing_id: int,
        file_path: str,
        original_filename: str,
        force_ocr: bool,
        ocr_engine_name: Optional[str],
        progress_callback: Optional[Callable[[int, int, str], None]],
    ) -> Dict[str, Any]:
        """Process each page of a PDF document."""
        fitz_doc = fitz.open(file_path)
        total_pages = len(fitz_doc)

        logger.info(f"Opened PDF '{original_filename}' with {total_pages} pages.")

        with get_db_session() as session:
            proc = session.query(DocumentProcessing).filter_by(processing_id=processing_id).first()
            if proc:
                proc.total_pages = total_pages
                session.commit()

        processed_count = 0
        failed_count = 0

        for page_idx in range(total_pages):
            page_num = page_idx + 1
            if progress_callback:
                progress_callback(page_num, total_pages, f"Processing page {page_num} of {total_pages}...")

            try:
                page = fitz_doc.load_page(page_idx)
                extracted_page = cls._extract_page_content(
                    document_id=document_id,
                    page_num=page_num,
                    page=page,
                    force_ocr=force_ocr,
                    ocr_engine_name=ocr_engine_name,
                )
                processed_count += 1
            except Exception as page_err:
                logger.error(f"Failed processing page {page_num} of doc {document_id}: {page_err}", exc_info=True)
                cls._save_failed_page(document_id, page_num, str(page_err))
                failed_count += 1

            # Update progress counts in DocumentProcessing
            with get_db_session() as session:
                proc = session.query(DocumentProcessing).filter_by(processing_id=processing_id).first()
                if proc:
                    proc.processed_pages = processed_count
                    proc.failed_pages = failed_count
                    session.commit()

        fitz_doc.close()

        final_status = "COMPLETED" if failed_count == 0 else ("PARTIAL" if processed_count > 0 else "FAILED")
        with get_db_session() as session:
            proc = session.query(DocumentProcessing).filter_by(processing_id=processing_id).first()
            if proc:
                proc.processing_status = final_status
                proc.completed_at = utc_now()
                session.commit()

        return {
            "processing_id": processing_id,
            "document_id": document_id,
            "processing_status": final_status,
            "total_pages": total_pages,
            "processed_pages": processed_count,
            "failed_pages": failed_count,
        }

    @classmethod
    def _process_single_image(
        cls,
        document_id: int,
        processing_id: int,
        file_path: str,
        original_filename: str,
        ocr_engine_name: Optional[str],
        progress_callback: Optional[Callable[[int, int, str], None]],
    ) -> Dict[str, Any]:
        """Process an image file (PNG/JPG) as page 1."""
        total_pages = 1
        if progress_callback:
            progress_callback(1, 1, f"Preprocessing image '{original_filename}'...")

        with get_db_session() as session:
            proc = session.query(DocumentProcessing).filter_by(processing_id=processing_id).first()
            if proc:
                proc.total_pages = total_pages
                session.commit()

        try:
            with open(file_path, "rb") as f:
                img_bytes = f.read()

            preprocessed_bytes = ImagePreprocessingService.preprocess_for_ocr(img_bytes)

            if progress_callback:
                progress_callback(1, 1, "Running OCR on preprocessed image...")

            ocr_engine = get_ocr_engine(ocr_engine_name)
            ocr_res = ocr_engine.extract_text(preprocessed_bytes)

            text = ocr_res.text.strip()
            confidence = ocr_res.confidence
            lang_info = LanguageDetectionService.detect_language(text)

            extraction_status = "SUCCESS"
            if len(text) == 0:
                extraction_status = "BLANK"
            elif confidence < 35.0:
                extraction_status = "LOW_CONFIDENCE"

            cls._upsert_extracted_page(
                document_id=document_id,
                page_number=1,
                extracted_text=text,
                detected_language=lang_info["detected_language"],
                extraction_method="OCR",
                ocr_engine=ocr_res.engine_name,
                confidence_score=confidence,
                extraction_status=extraction_status,
                error_message=None,
            )

            with get_db_session() as session:
                proc = session.query(DocumentProcessing).filter_by(processing_id=processing_id).first()
                if proc:
                    proc.processing_status = "COMPLETED"
                    proc.processed_pages = 1
                    proc.failed_pages = 0
                    proc.completed_at = utc_now()
                    session.commit()

            return {
                "processing_id": processing_id,
                "document_id": document_id,
                "processing_status": "COMPLETED",
                "total_pages": 1,
                "processed_pages": 1,
                "failed_pages": 0,
            }

        except Exception as e:
            logger.error(f"Image processing failed for document_id={document_id}: {e}", exc_info=True)
            cls._save_failed_page(document_id, 1, str(e))
            cls._update_processing_failure(processing_id, str(e))
            raise

    @classmethod
    def _extract_page_content(
        cls,
        document_id: int,
        page_num: int,
        page: fitz.Page,
        force_ocr: bool = False,
        ocr_engine_name: Optional[str] = None,
    ) -> ExtractedPage:
        """
        Extract content for a single PDF page.
        Attempts native digital extraction first; falls back to OCR if insufficient text.
        """
        extracted_text = ""
        extraction_method = "DIGITAL_PDF"
        ocr_engine_used = None
        confidence_score = 100.0
        extraction_status = "SUCCESS"

        if not force_ocr:
            extracted_text = page.get_text("text").strip()

        # Check if native extraction yielded sufficient meaningful text
        has_sufficient_digital = len(extracted_text) >= cls.MIN_DIGITAL_TEXT_CHARS

        if has_sufficient_digital and not force_ocr:
            # Digital text was successfully extracted
            lang_info = LanguageDetectionService.detect_language(extracted_text)
            detected_lang = lang_info["detected_language"]
            confidence_score = 100.0
        else:
            # Scanned page or force_ocr: render high-res image and run OCR
            extraction_method = "OCR"

            # Render at 1.5 scale (approx 108-120 DPI) for crisp, fast OCR
            matrix = fitz.Matrix(1.5, 1.5)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img_bytes = pix.tobytes("png")

            # Apply OpenCV image preprocessing pipeline
            preprocessed_bytes = ImagePreprocessingService.preprocess_for_ocr(img_bytes)

            # Execute OCR engine
            engine = get_ocr_engine(ocr_engine_name)
            ocr_res = engine.extract_text(preprocessed_bytes)

            extracted_text = ocr_res.text.strip()
            confidence_score = ocr_res.confidence
            ocr_engine_used = ocr_res.engine_name

            lang_info = LanguageDetectionService.detect_language(extracted_text)
            detected_lang = lang_info["detected_language"]

            if len(extracted_text) == 0:
                extraction_status = "BLANK"
            elif confidence_score < 35.0:
                extraction_status = "LOW_CONFIDENCE"

        # Upsert page into database
        return cls._upsert_extracted_page(
            document_id=document_id,
            page_number=page_num,
            extracted_text=extracted_text,
            detected_language=detected_lang,
            extraction_method=extraction_method,
            ocr_engine=ocr_engine_used,
            confidence_score=confidence_score,
            extraction_status=extraction_status,
            error_message=None,
        )

    @classmethod
    def retry_page(
        cls,
        document_id: int,
        page_number: int,
        force_ocr: bool = True,
        ocr_engine_name: Optional[str] = None,
    ) -> ExtractedPage:
        """
        Retry extraction for a specific page without reprocessing the whole document.
        """
        logger.info(f"Retrying extraction for document_id={document_id}, page={page_number}")

        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                raise ValueError(f"Document with ID {document_id} not found.")
            file_path = doc.storage_path
            file_type = (doc.file_type or "").lower()

        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Document file not found at: {file_path}")

        is_pdf = file_type == "pdf" or file_path.lower().endswith(".pdf")

        if is_pdf:
            fitz_doc = fitz.open(file_path)
            if page_number < 1 or page_number > len(fitz_doc):
                fitz_doc.close()
                raise ValueError(f"Page number {page_number} out of range (1..{len(fitz_doc)}).")

            page = fitz_doc.load_page(page_number - 1)
            result = cls._extract_page_content(
                document_id=document_id,
                page_num=page_number,
                page=page,
                force_ocr=force_ocr,
                ocr_engine_name=ocr_engine_name,
            )
            fitz_doc.close()
        else:
            # Single image file
            with open(file_path, "rb") as f:
                img_bytes = f.read()

            preprocessed_bytes = ImagePreprocessingService.preprocess_for_ocr(img_bytes)
            ocr_engine = get_ocr_engine(ocr_engine_name)
            ocr_res = ocr_engine.extract_text(preprocessed_bytes)
            text = ocr_res.text.strip()
            confidence = ocr_res.confidence
            lang_info = LanguageDetectionService.detect_language(text)

            status = "SUCCESS"
            if len(text) == 0:
                status = "BLANK"
            elif confidence < 35.0:
                status = "LOW_CONFIDENCE"

            result = cls._upsert_extracted_page(
                document_id=document_id,
                page_number=1,
                extracted_text=text,
                detected_language=lang_info["detected_language"],
                extraction_method="OCR",
                ocr_engine=ocr_res.engine_name,
                confidence_score=confidence,
                extraction_status=status,
                error_message=None,
            )

        # Update overall DocumentProcessing status
        cls._recalculate_processing_status(document_id)

        AuditService.log_action(
            action="RETRY_PAGE",
            entity_type="DOCUMENT_PAGE",
            entity_id=f"{document_id}:{page_number}",
            details=f"Retried extraction on page {page_number}. Status: {result.extraction_status}",
        )

        return result

    @classmethod
    def _upsert_extracted_page(
        cls,
        document_id: int,
        page_number: int,
        extracted_text: str,
        detected_language: str,
        extraction_method: str,
        ocr_engine: Optional[str],
        confidence_score: float,
        extraction_status: str,
        error_message: Optional[str],
    ) -> ExtractedPage:
        """Insert or update an ExtractedPage record (prevents duplicates)."""
        with get_db_session() as session:
            existing = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id, page_number=page_number)
                .first()
            )

            if existing:
                existing.extracted_text = extracted_text
                existing.detected_language = detected_language
                existing.extraction_method = extraction_method
                existing.ocr_engine = ocr_engine
                existing.confidence_score = confidence_score
                existing.extraction_status = extraction_status
                existing.error_message = error_message
                existing.created_at = utc_now()
                page_record = existing
            else:
                page_record = ExtractedPage(
                    document_id=document_id,
                    page_number=page_number,
                    extracted_text=extracted_text,
                    detected_language=detected_language,
                    extraction_method=extraction_method,
                    ocr_engine=ocr_engine,
                    confidence_score=confidence_score,
                    extraction_status=extraction_status,
                    error_message=error_message,
                    created_at=utc_now(),
                )
                session.add(page_record)

            session.commit()
            session.refresh(page_record)
            session.expunge(page_record)
            return page_record

    @classmethod
    def _save_failed_page(cls, document_id: int, page_number: int, error_msg: str) -> None:
        """Save a failed page extraction record."""
        cls._upsert_extracted_page(
            document_id=document_id,
            page_number=page_number,
            extracted_text="",
            detected_language="Error / Unreadable",
            extraction_method="FAILED",
            ocr_engine=None,
            confidence_score=0.0,
            extraction_status="FAILED",
            error_message=error_msg,
        )

    @classmethod
    def _update_processing_failure(cls, processing_id: int, error_msg: str) -> None:
        """Mark DocumentProcessing as FAILED."""
        with get_db_session() as session:
            proc = session.query(DocumentProcessing).filter_by(processing_id=processing_id).first()
            if proc:
                proc.processing_status = "FAILED"
                proc.error_message = error_msg
                proc.completed_at = utc_now()
                session.commit()

    @classmethod
    def _recalculate_processing_status(cls, document_id: int) -> None:
        """Recalculate and update the overall DocumentProcessing counts and status."""
        with get_db_session() as session:
            pages = session.query(ExtractedPage).filter_by(document_id=document_id).all()
            total = len(pages)
            failed = sum(1 for p in pages if p.extraction_status == "FAILED")
            successful = total - failed

            proc = session.query(DocumentProcessing).filter_by(document_id=document_id).first()
            if proc:
                proc.processed_pages = successful
                proc.failed_pages = failed
                if failed == 0 and successful == proc.total_pages:
                    proc.processing_status = "COMPLETED"
                elif successful > 0:
                    proc.processing_status = "PARTIAL"
                else:
                    proc.processing_status = "FAILED"
                session.commit()

    @classmethod
    def get_processing_status(cls, document_id: int) -> Optional[Dict[str, Any]]:
        """Retrieve DocumentProcessing details for a document."""
        with get_db_session() as session:
            proc = session.query(DocumentProcessing).filter_by(document_id=document_id).first()
            return proc.to_dict() if proc else None

    @classmethod
    def get_extracted_pages(cls, document_id: int) -> List[Dict[str, Any]]:
        """Retrieve all extracted pages for a document ordered by page_number."""
        with get_db_session() as session:
            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )
            return [p.to_dict() for p in pages]

    @classmethod
    def get_page_preview_image(cls, document_id: int, page_number: int, zoom: float = 1.5) -> Optional[bytes]:
        """
        Render a PDF page or image file as JPEG/PNG bytes for UI side-by-side preview.
        """
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                return None
            file_path = doc.storage_path
            file_type = (doc.file_type or "").lower()

        if not os.path.exists(file_path):
            return None

        is_pdf = file_type == "pdf" or file_path.lower().endswith(".pdf")
        if is_pdf:
            try:
                fitz_doc = fitz.open(file_path)
                if 1 <= page_number <= len(fitz_doc):
                    page = fitz_doc.load_page(page_number - 1)
                    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                    img_bytes = pix.tobytes("jpeg")
                    fitz_doc.close()
                    return img_bytes
                fitz_doc.close()
            except Exception as e:
                logger.error(f"Error rendering PDF page preview: {e}")
                return None
        else:
            try:
                with open(file_path, "rb") as f:
                    return f.read()
            except Exception as e:
                logger.error(f"Error reading image preview: {e}")
                return None
        return None

    @classmethod
    def save_page_review(
        cls,
        document_id: int,
        page_number: int,
        reviewed_text: str,
        review_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Save user manual review/correction for an extracted page.
        Preserves original extracted_text permanently without alteration.
        """
        with get_db_session() as session:
            page = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id, page_number=page_number)
                .first()
            )
            if not page:
                raise ValueError(f"Extracted page not found for doc {document_id}, page {page_number}")

            page.reviewed_text = reviewed_text.strip() if reviewed_text else ""
            page.is_reviewed = True
            page.reviewed_at = utc_now()
            page.review_notes = review_notes
            session.commit()
            result_dict = page.to_dict()

        AuditService.log_action(
            action="REVIEW_PAGE",
            entity_type="DOCUMENT_PAGE",
            entity_id=f"{document_id}:{page_number}",
            details=f"Saved manual review for page {page_number}. Original OCR preserved verbatim.",
        )
        return result_dict

    @classmethod
    def reset_page_review(cls, document_id: int, page_number: int) -> Dict[str, Any]:
        """
        Reset user manual review for a page back to unreviewed state.
        """
        with get_db_session() as session:
            page = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id, page_number=page_number)
                .first()
            )
            if not page:
                raise ValueError(f"Extracted page not found for doc {document_id}, page {page_number}")

            page.reviewed_text = None
            page.is_reviewed = False
            page.reviewed_at = None
            page.review_notes = None
            session.commit()
            result_dict = page.to_dict()

        AuditService.log_action(
            action="RESET_PAGE_REVIEW",
            entity_type="DOCUMENT_PAGE",
            entity_id=f"{document_id}:{page_number}",
            details=f"Reset manual review for page {page_number} back to raw OCR.",
        )
        return result_dict

    @classmethod
    def get_page_details(cls, document_id: int, page_number: int) -> Optional[Dict[str, Any]]:
        """Retrieve full details of a single extracted page."""
        with get_db_session() as session:
            page = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id, page_number=page_number)
                .first()
            )
            return page.to_dict() if page else None

