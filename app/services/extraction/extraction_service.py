"""
Property Data Extraction Service.
Orchestrates document-specific extraction pipelines, deterministic validation,
provenance tracing, manual corrections, verification workflows, and JSON/Excel exports.
"""

import json
import io
from typing import Dict, Any, List, Optional, Callable
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from app.database.connection import get_db_session
from app.database.models import Document, Property, ExtractedPage, Translation, PropertyExtraction, utc_now
from app.services.audit_service import AuditService
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.translation_service import TranslationService
from app.services.extraction.schemas import (
    DocumentCategory,
    FieldCategory,
    ReviewStatus,
    ExtractedFieldResult,
    get_schema_for_category,
)
from app.services.extraction.patta_extractor import PattaExtractor
from app.services.extraction.deed_extractor import DeedExtractor
from app.services.extraction.ec_extractor import ECExtractor
from app.services.extraction.general_extractor import GeneralPropertyExtractor
from app.config import logger


class PropertyExtractionService:
    """Core service for managing document property extractions and verification."""

    @classmethod
    def get_extractor_for_document(cls, document_category: str, filename: str = "", sample_text: str = ""):
        """Select specialized extractor based on document category and heuristics."""
        cat_lower = (document_category or "").lower().strip()
        file_lower = (filename or "").lower().strip()
        text_lower = (sample_text or "").lower()

        if "patta" in cat_lower or "chitta" in cat_lower or "patta" in file_lower or "10(1)" in text_lower:
            return PattaExtractor(document_category=document_category)
        if any(k in cat_lower for k in ["deed", "conveyance", "sale", "mortgage", "partition", "settlement", "gift", "release"]) or \
           any(k in file_lower for k in ["deed", "sale"]):
            return DeedExtractor(document_category=document_category)
        if "encumbrance" in cat_lower or " ec" in cat_lower or cat_lower == "ec" or "ec" in file_lower:
            return ECExtractor(document_category=document_category)

        return GeneralPropertyExtractor(document_category=document_category)

    @classmethod
    def extract_document(
        cls,
        document_id: int,
        force_reextract: bool = False,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Run end-to-end property data extraction for a document.
        
        Args:
            document_id: ID of the document.
            force_reextract: If True, re-runs extraction and overwrites existing records.
            progress_callback: Optional progress reporter (current, total, message).

        Returns:
            List of extraction dictionary records.
        """
        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            if not doc:
                raise ValueError(f"Document with ID {document_id} not found.")

            prop_id = doc.property_id
            doc_category = doc.document_category or "Property Document"
            doc_filename = doc.original_filename or f"doc_{document_id}"

            # Check if already extracted
            existing = session.query(PropertyExtraction).filter_by(document_id=document_id).all()
            if existing and not force_reextract:
                logger.info(f"Returning {len(existing)} existing extractions for document {document_id}")
                return [e.to_dict() for e in existing]

            # Fetch extracted pages from Phase 2
            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )

        # If pages not yet extracted in Phase 2, trigger DocumentIntelligence
        if not pages:
            if progress_callback:
                progress_callback(10, 100, "Extracting document pages and OCR...")
            DocumentIntelligenceService.process_document(document_id)

            with get_db_session() as session:
                pages = (
                    session.query(ExtractedPage)
                    .filter_by(document_id=document_id)
                    .order_by(ExtractedPage.page_number.asc())
                    .all()
                )

        # Ensure translations exist from Phase 3
        with get_db_session() as session:
            translations = session.query(Translation).filter_by(document_id=document_id).all()
        if not translations:
            if progress_callback:
                progress_callback(30, 100, "Running Tamil-to-English translation...")
            TranslationService.translate_document(document_id)

        # Prepare page data payload
        with get_db_session() as session:
            pages = (
                session.query(ExtractedPage)
                .filter_by(document_id=document_id)
                .order_by(ExtractedPage.page_number.asc())
                .all()
            )
            trans_by_page = {t.page_id: t for t in session.query(Translation).filter_by(document_id=document_id).all()}

            pages_data: List[Dict[str, Any]] = []
            page_id_map: Dict[int, int] = {}
            for p in pages:
                t = trans_by_page.get(p.page_id)
                pages_data.append({
                    "page_id": p.page_id,
                    "page_number": p.page_number,
                    "source_text": p.extracted_text or "",
                    "translated_text": t.translated_text if t else (p.translated_text or p.extracted_text or ""),
                    "detected_language": p.detected_language,
                    "is_reviewed": p.is_reviewed,
                    "reviewed_text": p.reviewed_text,
                })
                page_id_map[p.page_number] = p.page_id

        if progress_callback:
            progress_callback(60, 100, f"Analyzing {len(pages_data)} pages with document-specific extractor...")

        # Select specialized extractor
        first_page_src = pages_data[0]["source_text"] if pages_data else ""
        extractor = cls.get_extractor_for_document(
            document_category=doc_category,
            filename=doc_filename,
            sample_text=first_page_src,
        )

        # Run extraction
        extracted_results: List[ExtractedFieldResult] = extractor.extract(
            document_id=document_id,
            pages_data=pages_data,
        )

        if progress_callback:
            progress_callback(85, 100, "Persisting structured field records and evidence...")

        # Save to database
        with get_db_session() as session:
            # Delete old records if force_reextract
            if force_reextract:
                session.query(PropertyExtraction).filter_by(document_id=document_id).delete()
                session.flush()

            saved_entities = []
            for item in extracted_results:
                matched_page_id = page_id_map.get(item.page_number) if item.page_number else None
                rec = PropertyExtraction(
                    property_id=prop_id,
                    document_id=document_id,
                    page_id=matched_page_id,
                    page_number=item.page_number,
                    field_name=item.field_name,
                    field_label=item.field_label,
                    field_category=item.field_category,
                    original_value=item.original_value,
                    english_value=item.english_value,
                    extracted_value=item.extracted_value,
                    source_text=item.source_text,
                    extraction_method=item.extraction_method,
                    confidence_score=item.confidence_score,
                    review_status=item.review_status,
                    discrepancy_flag=item.discrepancy_flag,
                    discrepancy_details=item.discrepancy_details,
                    created_at=utc_now(),
                    updated_at=utc_now(),
                )
                session.add(rec)
                saved_entities.append(rec)

            session.commit()

        # Audit logging
        AuditService.log_action(
            action="EXTRACT_PROPERTY_DATA",
            entity_type="DOCUMENT",
            entity_id=str(document_id),
            details=f"Extracted {len(extracted_results)} structured property fields using {extractor.__class__.__name__}",
        )

        if progress_callback:
            progress_callback(100, 100, "Data extraction completed successfully!")

        return cls.get_document_extractions(document_id)

    @classmethod
    def get_document_extractions(cls, document_id: int) -> List[Dict[str, Any]]:
        """Fetch all extraction records for a document."""
        with get_db_session() as session:
            records = (
                session.query(PropertyExtraction)
                .filter_by(document_id=document_id)
                .order_by(PropertyExtraction.field_category.asc(), PropertyExtraction.extraction_id.asc())
                .all()
            )
            return [r.to_dict() for r in records]

    @classmethod
    def get_property_extractions(cls, property_id: int) -> List[Dict[str, Any]]:
        """Fetch all extraction records across all documents for a property."""
        with get_db_session() as session:
            records = (
                session.query(PropertyExtraction)
                .filter_by(property_id=property_id)
                .order_by(PropertyExtraction.document_id.asc(), PropertyExtraction.field_category.asc())
                .all()
            )
            return [r.to_dict() for r in records]

    @classmethod
    def update_field_value(
        cls,
        extraction_id: int,
        new_value: str,
        user_id: Optional[int] = None,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Update an extracted field value with manual user correction."""
        with get_db_session() as session:
            rec = session.query(PropertyExtraction).filter_by(extraction_id=extraction_id).first()
            if not rec:
                raise ValueError(f"Extraction record {extraction_id} not found.")

            old_val = rec.extracted_value
            rec.extracted_value = new_value.strip()
            rec.review_status = ReviewStatus.MANUALLY_CORRECTED.value
            rec.discrepancy_flag = False
            if notes:
                rec.manual_notes = notes.strip()
            rec.updated_at = utc_now()
            session.commit()

            result = rec.to_dict()

        AuditService.log_action(
            action="CORRECT_EXTRACTION_FIELD",
            entity_type="EXTRACTION",
            entity_id=str(extraction_id),
            user_id=user_id,
            details=f"Field '{result['field_name']}' corrected from '{old_val}' to '{new_value}'",
        )
        return result

    @classmethod
    def verify_field(
        cls,
        extraction_id: int,
        user_id: Optional[int] = None,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Mark an extracted field as manually verified."""
        with get_db_session() as session:
            rec = session.query(PropertyExtraction).filter_by(extraction_id=extraction_id).first()
            if not rec:
                raise ValueError(f"Extraction record {extraction_id} not found.")

            rec.review_status = ReviewStatus.MANUALLY_VERIFIED.value
            rec.discrepancy_flag = False
            if notes:
                rec.manual_notes = notes.strip()
            rec.updated_at = utc_now()
            session.commit()
            result = rec.to_dict()

        AuditService.log_action(
            action="VERIFY_EXTRACTION_FIELD",
            entity_type="EXTRACTION",
            entity_id=str(extraction_id),
            user_id=user_id,
            details=f"Field '{result['field_name']}' marked as MANUALLY_VERIFIED",
        )
        return result

    @classmethod
    def flag_field_uncertain(
        cls,
        extraction_id: int,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Flag a field as uncertain or containing a discrepancy."""
        with get_db_session() as session:
            rec = session.query(PropertyExtraction).filter_by(extraction_id=extraction_id).first()
            if not rec:
                raise ValueError(f"Extraction record {extraction_id} not found.")

            rec.review_status = ReviewStatus.UNCERTAIN.value
            rec.discrepancy_flag = True
            rec.discrepancy_details = reason or "Flagged as uncertain during manual inspection"
            rec.updated_at = utc_now()
            session.commit()
            return rec.to_dict()

    @classmethod
    def batch_verify_document(cls, document_id: int, user_id: Optional[int] = None) -> int:
        """Mark all unflagged AI-extracted fields in a document as manually verified."""
        with get_db_session() as session:
            records = (
                session.query(PropertyExtraction)
                .filter_by(document_id=document_id)
                .filter(PropertyExtraction.review_status.in_([ReviewStatus.AI_EXTRACTED.value, ReviewStatus.MANUALLY_CORRECTED.value]))
                .filter(PropertyExtraction.discrepancy_flag == False)
                .all()
            )
            count = 0
            for r in records:
                r.review_status = ReviewStatus.MANUALLY_VERIFIED.value
                r.updated_at = utc_now()
                count += 1
            session.commit()

        AuditService.log_action(
            action="BATCH_VERIFY_DOCUMENT",
            entity_type="DOCUMENT",
            entity_id=str(document_id),
            user_id=user_id,
            details=f"Batch verified {count} extracted fields for document {document_id}",
        )
        return count

    # -------------------------------------------------------------------------
    # JSON Export
    # -------------------------------------------------------------------------
    @classmethod
    def export_to_json(cls, document_id: int) -> str:
        """Export extracted fields as structured, indented JSON."""
        extractions = cls.get_document_extractions(document_id)

        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            prop = session.query(Property).filter_by(property_id=doc.property_id).first() if doc else None

            payload = {
                "metadata": {
                    "document_id": document_id,
                    "original_filename": doc.original_filename if doc else "N/A",
                    "document_category": doc.document_category if doc else "N/A",
                    "sha256_hash": doc.sha256_hash if doc else "N/A",
                    "property_reference": prop.property_reference if prop else "N/A",
                    "property_name": prop.property_name if prop else "N/A",
                    "total_fields_extracted": len(extractions),
                    "verified_fields": sum(1 for e in extractions if e["review_status"] == ReviewStatus.MANUALLY_VERIFIED.value),
                    "discrepancies_detected": sum(1 for e in extractions if e["discrepancy_flag"]),
                    "export_timestamp": utc_now().isoformat(),
                },
                "extractions": extractions,
            }

        return json.dumps(payload, default=str, indent=2, ensure_ascii=False)

    # -------------------------------------------------------------------------
    # Excel Export (openpyxl)
    # -------------------------------------------------------------------------
    @classmethod
    def export_to_excel(cls, document_id: int) -> bytes:
        """Export extracted property fields into a professionally formatted Excel workbook."""
        extractions = cls.get_document_extractions(document_id)

        with get_db_session() as session:
            doc = session.query(Document).filter_by(document_id=document_id).first()
            prop = session.query(Property).filter_by(property_id=doc.property_id).first() if doc else None

        wb = openpyxl.Workbook()

        # Styles
        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        title_font = Font(name="Calibri", size=16, bold=True, color="0F172A")
        subtitle_font = Font(name="Calibri", size=10, italic=True, color="475569")
        data_font = Font(name="Calibri", size=10)
        bold_data_font = Font(name="Calibri", size=10, bold=True)
        thin_border = Border(
            left=Side(style="thin", color="E2E8F0"),
            right=Side(style="thin", color="E2E8F0"),
            top=Side(style="thin", color="E2E8F0"),
            bottom=Side(style="thin", color="E2E8F0"),
        )

        # Status fills
        verified_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")  # Green
        corrected_fill = PatternFill(start_color="F3E8FF", end_color="F3E8FF", fill_type="solid") # Purple
        uncertain_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid") # Yellow
        na_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")        # Gray
        ai_fill = PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid")        # Blue

        # ---------------------------------------------------------------------
        # Sheet 1: All Extracted Fields
        # ---------------------------------------------------------------------
        ws = wb.active
        ws.title = "Extracted Property Data"

        # Title Block
        ws.merge_cells("A1:H1")
        ws["A1"] = "AI LEGAL PROPERTY DOCUMENT ANALYZER – TAMIL NADU"
        ws["A1"].font = title_font

        ws.merge_cells("A2:H2")
        doc_name = doc.original_filename if doc else f"Document #{document_id}"
        prop_ref = prop.property_reference if prop else "N/A"
        ws["A2"] = f"Document: {doc_name} [{doc.document_category if doc else ''}] | Property Ref: {prop_ref} | Exported: {utc_now().strftime('%d-%m-%Y %H:%M UTC')}"
        ws["A2"].font = subtitle_font

        headers = [
            "Field Name",
            "Category",
            "Extracted Value",
            "Original Tamil Value",
            "English Value",
            "Source Page",
            "Review Status",
            "Evidence / Supporting Context",
        ]

        row_idx = 4
        for col_idx, h in enumerate(headers, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=h)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        ws.row_dimensions[row_idx].height = 24

        row_idx = 5
        for item in extractions:
            ws.cell(row=row_idx, column=1, value=item["field_label"]).font = bold_data_font
            ws.cell(row=row_idx, column=2, value=item["field_category"]).font = data_font
            ws.cell(row=row_idx, column=3, value=item["extracted_value"]).font = bold_data_font
            ws.cell(row=row_idx, column=4, value=item["original_value"]).font = data_font
            ws.cell(row=row_idx, column=5, value=item["english_value"]).font = data_font
            ws.cell(row=row_idx, column=6, value=f"Page {item['page_number']}" if item["page_number"] else "N/A").alignment = Alignment(horizontal="center")

            status_cell = ws.cell(row=row_idx, column=7, value=item["review_status"])
            status_cell.alignment = Alignment(horizontal="center")
            status_val = item["review_status"]
            if status_val == ReviewStatus.MANUALLY_VERIFIED.value:
                status_cell.fill = verified_fill
            elif status_val == ReviewStatus.MANUALLY_CORRECTED.value:
                status_cell.fill = corrected_fill
            elif status_val == ReviewStatus.UNCERTAIN.value:
                status_cell.fill = uncertain_fill
            elif status_val == ReviewStatus.NOT_AVAILABLE.value:
                status_cell.fill = na_fill
            else:
                status_cell.fill = ai_fill

            ev_cell = ws.cell(row=row_idx, column=8, value=item["source_text"])
            ev_cell.font = data_font
            ev_cell.alignment = Alignment(wrap_text=True)

            for c in range(1, 9):
                ws.cell(row=row_idx, column=c).border = thin_border

            ws.row_dimensions[row_idx].height = 20
            row_idx += 1

        # Adjust column widths
        col_widths = {1: 24, 2: 18, 3: 30, 4: 30, 5: 30, 6: 14, 7: 18, 8: 50}
        for col_idx, width in col_widths.items():
            ws.column_dimensions[get_column_letter(col_idx)].width = width

        # ---------------------------------------------------------------------
        # Sheet 2: Executive Summary
        # ---------------------------------------------------------------------
        ws_sum = wb.create_sheet(title="Executive Summary")
        ws_sum["A1"] = "PROPERTY EXTRACTION EXECUTIVE SUMMARY"
        ws_sum["A1"].font = title_font

        sum_metrics = [
            ("Document Name", doc.original_filename if doc else "N/A"),
            ("Document Category", doc.document_category if doc else "N/A"),
            ("Property Reference", prop.property_reference if prop else "N/A"),
            ("District", prop.district if prop else "N/A"),
            ("Total Fields Extracted", len(extractions)),
            ("AI Extracted", sum(1 for e in extractions if e["review_status"] == ReviewStatus.AI_EXTRACTED.value)),
            ("Manually Verified", sum(1 for e in extractions if e["review_status"] == ReviewStatus.MANUALLY_VERIFIED.value)),
            ("Manually Corrected", sum(1 for e in extractions if e["review_status"] == ReviewStatus.MANUALLY_CORRECTED.value)),
            ("Uncertain / Discrepancies", sum(1 for e in extractions if e["discrepancy_flag"] or e["review_status"] == ReviewStatus.UNCERTAIN.value)),
            ("Not Available in Source", sum(1 for e in extractions if e["review_status"] == ReviewStatus.NOT_AVAILABLE.value)),
        ]

        ws_sum.row_dimensions[3].height = 22
        ws_sum.cell(row=3, column=1, value="Attribute").font = header_font
        ws_sum.cell(row=3, column=1).fill = header_fill
        ws_sum.cell(row=3, column=2, value="Value").font = header_font
        ws_sum.cell(row=3, column=2).fill = header_fill

        for r_i, (k, v) in enumerate(sum_metrics, start=4):
            ws_sum.cell(row=r_i, column=1, value=k).font = bold_data_font
            ws_sum.cell(row=r_i, column=2, value=str(v)).font = data_font
            ws_sum.cell(row=r_i, column=1).border = thin_border
            ws_sum.cell(row=r_i, column=2).border = thin_border

        ws_sum.column_dimensions["A"].width = 28
        ws_sum.column_dimensions["B"].width = 45

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.getvalue()
