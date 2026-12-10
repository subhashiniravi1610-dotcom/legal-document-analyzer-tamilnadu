"""
Translation Service for Tamil Nadu Legal Property Documents.
Coordinates LLM and domain translation, persistence in Translation model,
provenance tracking (RAW_OCR_TEXT vs MANUALLY_REVIEWED_TEXT), and multi-format exports.
"""

import json
from typing import Dict, Any, List, Optional, Callable
from sqlalchemy.orm import selectinload

from app.database.connection import get_db_session
from app.database.models import Document, ExtractedPage, Translation, utc_now
from app.services.translation.provider_factory import get_translation_provider
from app.services.translation.base_provider import TranslationResult
from app.services.audit_service import AuditService
from app.config import DEFAULT_OCR_CONFIDENCE_THRESHOLD, logger


class TranslationService:
    """Service orchestrating document-level and page-level legal translations."""

    @classmethod
    def translate_document(
        cls,
        document_id: int,
        confidence_threshold: Optional[float] = None,
        force_retranslate: bool = False,
        force_raw_ocr: bool = False,
        provider_name: Optional[str] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> Dict[str, Any]:
        """
        Translate all pages of a document.

        Args:
            document_id: Database ID of document.
            confidence_threshold: QC threshold (default from config).
            force_retranslate: If True, re-translates even if translation exists.
            force_raw_ocr: If True, bypasses manual review and translates raw OCR.
            provider_name: 'openai', 'domain', or None (auto/hybrid).
            progress_callback: Optional progress callback(current, total, status_text).

        Returns:
            Dict containing batch processing summary and page translation records.
        """
        logger.info(f"Starting batch translation for document_id={document_id}")

        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                raise ValueError(f"Document with ID {document_id} not found.")

            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )
            if not pages:
                raise ValueError(f"No extracted pages found for document {document_id}. Process document first in Phase 2.")

            total_pages = len(pages)
            category = doc.document_category or "Sale Deed"

        translated_count = 0
        not_required_count = 0
        failed_count = 0
        results = []

        for idx, page in enumerate(pages):
            page_num = page.page_number
            if progress_callback:
                progress_callback(
                    idx + 1,
                    total_pages,
                    f"Translating page {page_num} of {total_pages}...",
                )

            try:
                res = cls.translate_page(
                    document_id=document_id,
                    page_number=page_num,
                    confidence_threshold=confidence_threshold,
                    force_retranslate=force_retranslate,
                    force_raw_ocr=force_raw_ocr,
                    provider_name=provider_name,
                )
                results.append(res)
                if res["translation_status"] == "NOT_REQUIRED":
                    not_required_count += 1
                elif res["translation_status"] == "FAILED":
                    failed_count += 1
                else:
                    translated_count += 1

            except Exception as e:
                logger.error(f"Error translating page {page_num} of doc {document_id}: {e}", exc_info=True)
                failed_count += 1
                results.append({
                    "page_number": page_num,
                    "translation_status": "FAILED",
                    "error_message": str(e),
                })

        # Log document-level audit
        AuditService.log_action(
            action="TRANSLATE_DOCUMENT",
            entity_type="DOCUMENT",
            entity_id=str(document_id),
            details=f"Batch translation completed: {translated_count} translated, {not_required_count} English-only, {failed_count} failed.",
        )

        return {
            "document_id": document_id,
            "total_pages": total_pages,
            "translated_pages": translated_count,
            "not_required_pages": not_required_count,
            "failed_pages": failed_count,
            "translations": results,
        }

    @classmethod
    def translate_page(
        cls,
        document_id: int,
        page_number: int,
        confidence_threshold: Optional[float] = None,
        force_retranslate: bool = False,
        force_raw_ocr: bool = False,
        provider_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Translate a single document page with full source provenance tracking.
        """
        threshold = float(confidence_threshold) if confidence_threshold is not None else DEFAULT_OCR_CONFIDENCE_THRESHOLD

        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                raise ValueError(f"Document with ID {document_id} not found.")

            page = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id, page_number=page_number)
                .first()
            )
            if not page:
                raise ValueError(f"Extracted page not found for doc {document_id}, page {page_number}")

            # Check if existing translation is valid and retranslation not forced
            existing_trans = (
                session.query(Translation)
                .filter_by(document_id=document_id, page_id=page.page_id)
                .first()
            )

            # Check if page was manually reviewed after a prior raw OCR translation
            has_new_review = (
                bool(page.is_reviewed)
                and bool(page.reviewed_text)
                and not force_raw_ocr
                and existing_trans is not None
                and existing_trans.confidence_or_review_status != "MANUALLY_REVIEWED"
            )

            if (
                existing_trans
                and not force_retranslate
                and not has_new_review
                and existing_trans.translation_status in ("COMPLETED", "NOT_REQUIRED", "WARNING_LOW_CONFIDENCE")
            ):
                res_dict = existing_trans.to_dict()
                if page:
                    res_dict["translation_warning"] = page.translation_warning
                return res_dict

            document_category = doc.document_category or "Property Document"
            raw_ocr_text = page.extracted_text or ""
            is_reviewed = bool(page.is_reviewed)
            reviewed_text = page.reviewed_text
            confidence = float(page.confidence_score or 0.0)
            source_lang = page.detected_language or "Tamil"
            page_id = page.page_id

        # Determine source text (Requirement 7 & 10)
        use_reviewed = is_reviewed and bool(reviewed_text) and not force_raw_ocr
        if use_reviewed:
            source_text = reviewed_text
            provenance_status = "MANUALLY_REVIEWED"
        else:
            source_text = raw_ocr_text
            provenance_status = "RAW_OCR_LOW_CONF" if confidence < threshold else "RAW_OCR_HIGH_CONF"

        # Check pure English: Requirement 5 (NOT_REQUIRED)
        has_tamil = any(0x0B80 <= ord(c) <= 0x0BFF for c in source_text)
        if not has_tamil or source_lang == "English":
            result = TranslationResult(
                translated_text=source_text,
                source_language="English",
                target_language="English",
                translation_status="NOT_REQUIRED",
                provider_name="system",
                model_name="passthrough",
                requires_manual_review=False,
            )
        else:
            # Execute provider translation
            provider = get_translation_provider(provider_name)
            result = provider.translate(
                text=source_text,
                source_lang=source_lang,
                document_category=document_category,
                is_reviewed=use_reviewed,
                confidence_score=confidence,
                page_num=page_number,
            )

        # Flag low-confidence OCR if applicable (Requirement 6 & 8)
        if provenance_status == "RAW_OCR_LOW_CONF" and result.translation_status != "NOT_REQUIRED":
            result.requires_manual_review = True
            result.translation_status = "WARNING_LOW_CONFIDENCE"
            if not result.warning_message or "PROMINENT" not in result.warning_message:
                result.warning_message = (
                    f"⚠️ PROMINENT OCR UNCERTAINTY WARNING (Confidence: {confidence:.1f}% vs Threshold: {threshold:.1f}%): "
                    f"Page {page_number} was translated directly from unreviewed raw OCR text. "
                    f"Critical entities (Survey Number, Patta Number, Names) may contain misread characters."
                )

        # Persist into Translation model (Requirement 7: Store translations separately)
        with get_db_session() as session:
            trans_record = (
                session.query(Translation)
                .filter_by(document_id=document_id, page_id=page_id)
                .first()
            )
            if not trans_record:
                trans_record = Translation(
                    document_id=document_id,
                    page_id=page_id,
                    source_language=result.source_language,
                    target_language=result.target_language,
                    original_extracted_text=source_text,
                    translated_text=result.translated_text,
                    translation_status=result.translation_status,
                    translation_provider=result.provider_name,
                    translation_model=result.model_name,
                    confidence_or_review_status=provenance_status,
                    requires_manual_review=result.requires_manual_review,
                    error_message=result.error_message,
                    created_at=utc_now(),
                    updated_at=utc_now(),
                )
                session.add(trans_record)
            else:
                trans_record.source_language = result.source_language
                trans_record.target_language = result.target_language
                trans_record.original_extracted_text = source_text
                trans_record.translated_text = result.translated_text
                trans_record.translation_status = result.translation_status
                trans_record.translation_provider = result.provider_name
                trans_record.translation_model = result.model_name
                trans_record.confidence_or_review_status = provenance_status
                trans_record.requires_manual_review = result.requires_manual_review
                trans_record.error_message = result.error_message
                trans_record.updated_at = utc_now()

            # Synchronize ExtractedPage convenience fields without touching raw extracted_text
            page_rec = session.query(ExtractedPage).filter_by(page_id=page_id).first()
            if page_rec:
                page_rec.translated_text = result.translated_text
                page_rec.translation_source = "MANUALLY_REVIEWED_TEXT" if use_reviewed else "RAW_OCR_TEXT"
                page_rec.translation_status = result.translation_status
                page_rec.translation_warning = result.warning_message
                page_rec.translation_engine = f"{result.provider_name} ({result.model_name})"
                page_rec.translated_at = utc_now()

            session.commit()
            out_dict = trans_record.to_dict()
            out_dict["translation_source"] = "MANUALLY_REVIEWED_TEXT" if use_reviewed else "RAW_OCR_TEXT"
            out_dict["translation_warning"] = result.warning_message

        AuditService.log_action(
            action="TRANSLATE_PAGE",
            entity_type="DOCUMENT_PAGE",
            entity_id=f"{document_id}:{page_number}",
            details=f"Page {page_number} translation status: {result.translation_status} (Source: {provenance_status})",
        )

        return out_dict

    @classmethod
    def retry_failed_pages(cls, document_id: int, provider_name: Optional[str] = None) -> Dict[str, Any]:
        """
        Retry translation only for pages that previously failed.
        """
        with get_db_session() as session:
            failed_trans = (
                session.query(Translation)
                .join(ExtractedPage, Translation.page_id == ExtractedPage.page_id)
                .filter(Translation.document_id == document_id, Translation.translation_status == "FAILED")
                .all()
            )
            failed_page_nums = [t.page.page_number for t in failed_trans if t.page]

        retried_count = 0
        for page_num in failed_page_nums:
            res = cls.translate_page(
                document_id=document_id,
                page_number=page_num,
                force_retranslate=True,
                provider_name=provider_name,
            )
            if res["translation_status"] != "FAILED":
                retried_count += 1

        AuditService.log_action(
            action="RETRY_TRANSLATION",
            entity_type="DOCUMENT",
            entity_id=str(document_id),
            details=f"Retried {len(failed_page_nums)} failed pages for document {document_id}. {retried_count} succeeded.",
        )

        return {
            "document_id": document_id,
            "failed_pages_found": len(failed_page_nums),
            "successfully_retried": retried_count,
        }

    @classmethod
    def get_document_translations(cls, document_id: int) -> List[Dict[str, Any]]:
        """Retrieve all translations for a document ordered by page_number."""
        with get_db_session() as session:
            records = (
                session.query(Translation, ExtractedPage.page_number)
                .join(ExtractedPage, Translation.page_id == ExtractedPage.page_id)
                .filter(Translation.document_id == document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )
            results = []
            for trans, p_num in records:
                d = trans.to_dict()
                d["page_number"] = p_num
                results.append(d)
            return results

    @classmethod
    def get_page_translation(cls, document_id: int, page_number: int) -> Optional[Dict[str, Any]]:
        """Retrieve translation record for a specific page."""
        with get_db_session() as session:
            rec = (
                session.query(Translation)
                .join(ExtractedPage, Translation.page_id == ExtractedPage.page_id)
                .filter(Translation.document_id == document_id, ExtractedPage.page_number == page_number)
                .first()
            )
            return rec.to_dict() if rec else None

    # =========================================================================
    # Download & Export Functionality (Section 9)
    # =========================================================================
    @classmethod
    def export_original_txt(cls, document_id: int) -> str:
        """Export original extracted text as formatted plain text."""
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )
            if not doc or not pages:
                return "No document content available."

            out = [f"ORIGINAL EXTRACTED TEXT: {doc.original_filename}"]
            out.append(f"DOCUMENT ID: {doc.document_id} | CATEGORY: {doc.document_category}")
            out.append(f"SHA-256 HASH: {doc.sha256_hash}\n" + "=" * 70 + "\n")

            for p in pages:
                out.append(f"--- PAGE {p.page_number} [{p.detected_language}] [{p.extraction_method}] ---")
                out.append(p.extracted_text or "")
                out.append("")

            return "\n".join(out)

    @classmethod
    def export_translated_txt(cls, document_id: int) -> str:
        """Export English translation as plain text."""
        translations = cls.get_document_translations(document_id)
        if not translations:
            return "No translation content available."

        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            filename = doc.original_filename if doc else f"Document #{document_id}"
            cat = doc.document_category if doc else "N/A"

        out = [f"ENGLISH LEGAL TRANSLATION: {filename}"]
        out.append(f"DOCUMENT ID: {document_id} | CATEGORY: {cat}")
        out.append("=" * 70 + "\n")

        for t in translations:
            p_num = t.get("page_number", "?")
            status = t.get("translation_status", "UNKNOWN")
            prov = t.get("confidence_or_review_status", "")
            out.append(f"--- PAGE {p_num} [STATUS: {status}] [PROVENANCE: {prov}] ---")
            out.append(t.get("translated_text") or "[No translation generated]")
            out.append("")

        return "\n".join(out)

    @classmethod
    def export_bilingual_txt(cls, document_id: int) -> str:
        """Export original Tamil and English translation side-by-side / sequential in text."""
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )
            if not doc or not pages:
                return "No content available."

            out = [f"BILINGUAL AUDIT RECORD (TAMIL & ENGLISH): {doc.original_filename}"]
            out.append(f"DOCUMENT ID: {doc.document_id} | CATEGORY: {doc.document_category}")
            out.append("=" * 70 + "\n")

            translations = {t["page_id"]: t for t in cls.get_document_translations(document_id)}

            for p in pages:
                out.append(f"==================== PAGE {p.page_number} ====================")
                out.append(f"[SOURCE TAMIL TEXT - {'MANUALLY REVIEWED' if p.is_reviewed else 'RAW OCR'}]")
                out.append(p.reviewed_text if (p.is_reviewed and p.reviewed_text) else (p.extracted_text or ""))
                out.append("\n[ENGLISH LEGAL TRANSLATION]")
                t = translations.get(p.page_id)
                if t:
                    out.append(t.get("translated_text") or "[No translation generated]")
                else:
                    out.append("[Translation pending]")
                out.append("\n")

            return "\n".join(out)

    @classmethod
    def export_structured_json(cls, document_id: int) -> str:
        """Export structured translation results as JSON."""
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                return "{}"

            translations = cls.get_document_translations(document_id)
            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )
            page_map = {p.page_id: p for p in pages}

            data = {
                "document_id": doc.document_id,
                "property_id": doc.property_id,
                "original_filename": doc.original_filename,
                "document_category": doc.document_category,
                "sha256_hash": doc.sha256_hash,
                "total_pages": len(pages),
                "translated_pages_count": len(translations),
                "pages": [],
            }

            trans_by_page = {t["page_id"]: t for t in translations}

            for p in pages:
                t = trans_by_page.get(p.page_id)
                page_data = {
                    "page_number": p.page_number,
                    "detected_language": p.detected_language,
                    "extraction_method": p.extraction_method,
                    "ocr_confidence_score": p.confidence_score,
                    "is_reviewed": p.is_reviewed,
                    "reviewed_text": p.reviewed_text,
                    "raw_extracted_text": p.extracted_text,
                    "translation": t if t else None,
                }
                data["pages"].append(page_data)

            return json.dumps(data, ensure_ascii=False, indent=2, default=str)
