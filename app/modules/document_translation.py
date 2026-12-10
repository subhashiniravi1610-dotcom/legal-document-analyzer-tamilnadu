"""
Document Translation Module for Streamlit Frontend (Phase 3 Enhancement).
Provides:
- Property and Document selectors.
- Automatic Processing Workflow & Batch translation.
- Original-Layout English Document Generation with ReportLab & PyMuPDF.
- High-fidelity Side-by-Side visual comparison:
    * Left Panel: Original Tamil Document Scan / Page Image & Raw OCR.
    * Right Panel: Reconstructed English Document Page Image (Original Layout with Tables, QR code & Disclaimers).
- Direct English PDF Download button & Text/JSON exports.
- OCR Quality Control, low-confidence uncertainty warnings, and manual review workflow.
- Page navigation controls.
"""

import os
import json
from pathlib import Path
import streamlit as st
from typing import Optional, List, Dict, Any

from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.translation_service import TranslationService
from app.services.document_generator.layout_reconstruction_service import LayoutReconstructionService
from app.utils.helpers import format_file_size, format_timestamp
from app.config import BASE_DIR


def render_document_translation():
    """Render the Document Translation interface."""
    st.title("🌐 Document Translation & Layout Reconstruction (Phase 3)")
    st.caption(
        "Automated Tamil-to-English translation and original-layout PDF reconstruction for Tamil Nadu legal & property documents."
    )

    doc_service = DocumentService()
    properties = PropertyService.get_all_properties()

    if not properties:
        st.warning("⚠️ No property profiles found. Please create a property profile first in 'Property Management'.")
        return

    # -------------------------------------------------------------------------
    # 1. Property & Document Selection
    # -------------------------------------------------------------------------
    col_prop, col_doc = st.columns([1, 1])

    with col_prop:
        prop_options = {
            f"{p.property_reference} – {p.property_name} ({p.district})": p.property_id
            for p in properties
        }
        selected_prop_label = st.selectbox(
            "1. Select Property Profile",
            options=list(prop_options.keys()),
            key="trans_prop_select",
        )
        selected_prop_id = prop_options[selected_prop_label]

    # Fetch documents for this property
    documents = doc_service.get_documents_by_property(selected_prop_id)

    with col_doc:
        if not documents:
            st.info("ℹ️ No documents uploaded for this property. Upload files in 'Upload Documents'.")
            return

        doc_options = {
            f"Doc #{d.document_id}: {d.original_filename} [{d.document_category}]": d.document_id
            for d in documents
        }
        selected_doc_label = st.selectbox(
            "2. Select Uploaded Document",
            options=list(doc_options.keys()),
            key="trans_doc_select",
        )
        selected_doc_id = doc_options[selected_doc_label]

    # Selected document details
    selected_doc = doc_service.get_document_by_id(selected_doc_id)
    if not selected_doc:
        st.error("Selected document could not be retrieved.")
        return

    # Fetch extracted pages and existing translations
    extracted_pages = DocumentIntelligenceService.get_extracted_pages(selected_doc_id)
    translations = TranslationService.get_document_translations(selected_doc_id)
    trans_by_page = {t["page_number"]: t for t in translations}

    # If not yet extracted in Phase 2, offer 1-click automatic workflow
    if not extracted_pages:
        st.warning(
            "⚠️ This document has not been processed for text extraction yet. "
            "Click below to start the automatic end-to-end processing workflow (Extraction -> Translation -> English PDF)."
        )
        auto_btn = st.button("⚡ Start Automatic Processing Workflow", type="primary")
        if auto_btn:
            with st.spinner("Extracting text and running OCR intelligence..."):
                DocumentIntelligenceService.process_document(selected_doc_id)
            with st.spinner("Translating document to English..."):
                TranslationService.translate_document(selected_doc_id)
            with st.spinner("Reconstructing original layout into English PDF..."):
                LayoutReconstructionService.generate_translated_pdf(selected_doc_id, force_regenerate=True)
            st.success("Workflow completed successfully!")
            st.rerun()
        return

    total_pages = len(extracted_pages)
    completed_trans = sum(1 for t in translations if t["translation_status"] in ("COMPLETED", "NOT_REQUIRED"))
    not_required_count = sum(1 for t in translations if t["translation_status"] == "NOT_REQUIRED")
    failed_count = sum(1 for t in translations if t["translation_status"] == "FAILED")

    # Check if English layout PDF has been generated & any EC validation report exists
    translated_pdf_path = LayoutReconstructionService.get_translated_pdf_path(selected_doc_id)
    has_translated_pdf = translated_pdf_path is not None and os.path.exists(translated_pdf_path)
    validation_report = LayoutReconstructionService.get_validation_report(selected_doc_id) if has_translated_pdf else None

    # -------------------------------------------------------------------------
    # 2. Document Summary & Translation Status Card
    # -------------------------------------------------------------------------
    with st.container():
        st.markdown("---")
        m_col1, m_col2, m_col3, m_col4 = st.columns(4)

        with m_col1:
            st.metric("Document Category", selected_doc.document_category)
            st.caption(f"Filename: `{selected_doc.original_filename}`")

        with m_col2:
            st.metric("Total Pages", f"{total_pages} Pages")
            st.caption(f"File Size: {format_file_size(selected_doc.file_size)}")

        with m_col3:
            st.metric("Translation Progress", f"{completed_trans} / {total_pages}")
            st.caption(f"{not_required_count} English-only (Not Required)")

        with m_col4:
            pdf_status = "✅ English PDF Ready" if has_translated_pdf else "⏳ PDF Not Generated"
            st.metric("Layout English PDF", pdf_status)
            if has_translated_pdf:
                st.caption(f"Path: `{Path(translated_pdf_path).name}`")
            else:
                st.caption("Click 'Generate English PDF' below")

    # -------------------------------------------------------------------------
    # 3. Action Controls: Batch Translation & English PDF Generation
    # -------------------------------------------------------------------------
    st.markdown("---")
    act_col1, act_col2, act_col3 = st.columns([1.5, 1.5, 1.0])

    with act_col1:
        gen_pdf_btn = st.button(
            "⚡ Generate English PDF (Original Layout)",
            type="primary",
            use_container_width=True,
            key="gen_pdf_btn",
            help="Generates a complete English PDF reproducing the original layout, structure, tables, and visual references.",
        )

    with act_col2:
        batch_trans_btn = st.button(
            "🚀 Re-translate Complete Document",
            use_container_width=True,
            key="batch_trans_btn",
            help="Re-runs translation on all pages.",
        )

    with act_col3:
        if failed_count > 0:
            retry_failed_btn = st.button(
                f"🔁 Retry Failed ({failed_count})",
                use_container_width=True,
                key="retry_failed_btn",
            )
            if retry_failed_btn:
                with st.spinner("Retrying failed translation pages..."):
                    retry_summary = TranslationService.retry_failed_pages(selected_doc_id)
                    st.success(f"Retried {retry_summary['failed_pages_found']} pages. {retry_summary['successfully_retried']} succeeded.")
                    st.rerun()

    # Handle Generate English PDF click
    if gen_pdf_btn:
        with st.spinner("Reconstructing original layout and generating English PDF..."):
            try:
                # First ensure all pages are translated
                if completed_trans < total_pages:
                    TranslationService.translate_document(selected_doc_id)
                # Generate layout PDF
                pdf_res = LayoutReconstructionService.generate_translated_pdf(
                    document_id=selected_doc_id,
                    force_regenerate=True,
                )
                st.success(f"✅ Generated English PDF: {Path(pdf_res).name}")
                st.rerun()
            except Exception as e:
                st.error(f"❌ Failed to generate English PDF: {e}")
                st.exception(e)

    # Handle Batch translation execution
    if batch_trans_btn:
        progress_bar = st.progress(0, text="Initializing translation engine...")
        status_box = st.empty()

        def update_progress(current: int, total: int, message: str):
            pct = int((current / max(1, total)) * 100)
            progress_bar.progress(pct, text=f"Translating page {current} of {total} ({pct}%)")
            status_box.info(f"⏳ {message}")

        try:
            with st.spinner("Translating document pages... Please wait."):
                res_summary = TranslationService.translate_document(
                    document_id=selected_doc_id,
                    force_retranslate=True,
                    progress_callback=update_progress,
                )
                # Automatically regenerate English PDF to keep in sync
                LayoutReconstructionService.generate_translated_pdf(selected_doc_id, force_regenerate=True)

            progress_bar.progress(100, text="Document translation finished!")
            status_box.success(
                f"✅ Completed! Translated: {res_summary['translated_pages']}, "
                f"English Passthrough: {res_summary['not_required_pages']}, "
                f"Failed: {res_summary['failed_pages']}"
            )
            st.rerun()

        except Exception as e:
            status_box.error(f"❌ Batch translation error: {str(e)}")
            st.exception(e)

    # -------------------------------------------------------------------------
    # 4. Downloads & Export Bar (Section 9)
    # -------------------------------------------------------------------------
    st.markdown("### 📥 Download Document & Translations")
    d_col_pdf, d_col_orig, d_col_val, d_col1, d_col2, d_col3, d_col4 = st.columns(
        [1.4, 1.3, 1.3, 0.9, 0.9, 0.9, 0.9]
    )

    with d_col_pdf:
        if has_translated_pdf and os.path.exists(translated_pdf_path):
            with open(translated_pdf_path, "rb") as f:
                pdf_bytes = f.read()
            st.download_button(
                label="📥 Download English PDF",
                data=pdf_bytes,
                file_name=f"{Path(selected_doc.original_filename).stem}_English_Translation.pdf",
                mime="application/pdf",
                type="primary",
                use_container_width=True,
                key="download_en_pdf_btn",
            )
        else:
            st.button(
                "📥 English PDF (Not Ready)",
                disabled=True,
                use_container_width=True,
                help="Click 'Generate English PDF' above to create the translated document.",
            )

    with d_col_orig:
        try:
            orig_pdf_bytes = doc_service.get_document_file_bytes(selected_doc_id)
            st.download_button(
                label="📄 Original File (Unchanged)",
                data=orig_pdf_bytes,
                file_name=selected_doc.original_filename,
                mime="application/pdf" if str(selected_doc.original_filename).lower().endswith(".pdf") else "application/octet-stream",
                use_container_width=True,
                key="download_orig_pdf_btn",
            )
        except Exception:
            st.button("📄 Original File", disabled=True, use_container_width=True)

    with d_col_val:
        if validation_report:
            val_json_str = json.dumps(validation_report, indent=2, ensure_ascii=False)
            st.download_button(
                label="📋 Validation Report (JSON)",
                data=val_json_str,
                file_name=f"{Path(selected_doc.original_filename).stem}_validation_report.json",
                mime="application/json",
                use_container_width=True,
                key="download_val_json_btn",
            )
        else:
            st.button("📋 Validation (N/A)", disabled=True, use_container_width=True)

    with d_col1:
        orig_txt = TranslationService.export_original_txt(selected_doc_id)
        st.download_button(
            label="📄 Orig TXT",
            data=orig_txt,
            file_name=f"{selected_doc.original_filename}_original.txt",
            mime="text/plain",
            use_container_width=True,
        )

    with d_col2:
        trans_txt = TranslationService.export_translated_txt(selected_doc_id)
        st.download_button(
            label="🌐 Eng TXT",
            data=trans_txt,
            file_name=f"{selected_doc.original_filename}_english_translation.txt",
            mime="text/plain",
            use_container_width=True,
        )

    with d_col3:
        bilingual_txt = TranslationService.export_bilingual_txt(selected_doc_id)
        st.download_button(
            label="📑 Bilingual",
            data=bilingual_txt,
            file_name=f"{selected_doc.original_filename}_bilingual_audit.txt",
            mime="text/plain",
            use_container_width=True,
        )

    with d_col4:
        struct_json = TranslationService.export_structured_json(selected_doc_id)
        st.download_button(
            label="📊 JSON",
            data=struct_json,
            file_name=f"{selected_doc.original_filename}_translation_data.json",
            mime="application/json",
            use_container_width=True,
        )

    # -------------------------------------------------------------------------
    # 4B. EC / Layout Quality Validation & Unreadable Blocks Report
    # -------------------------------------------------------------------------
    if validation_report:
        overall_vstatus = validation_report.get("overall_status", "UNKNOWN")
        src_pg_cnt = validation_report.get("source_page_count", 0)
        out_pg_cnt = validation_report.get("translated_page_count", 0)
        page_match = validation_report.get("page_count_match", False)
        unreadable_items = validation_report.get("unreadable_or_low_confidence_blocks", []) or []
        val_warnings = validation_report.get("warnings", []) or []
        page_reports = validation_report.get("per_page", []) or []

        src_rows_sum = sum(pr.get("source_table_rows", 0) for pr in page_reports)
        out_rows_sum = sum(pr.get("translated_table_rows", 0) for pr in page_reports)
        avg_ocr = (
            sum(float(pr.get("ocr_confidence", 100.0)) for pr in page_reports) / max(1, len(page_reports))
            if page_reports else 0.0
        )
        avg_trans = (
            sum(float(pr.get("translation_confidence", 95.0)) for pr in page_reports) / max(1, len(page_reports))
            if page_reports else 0.0
        )

        badge_icon = "✅" if overall_vstatus == "VALIDATED" else "⚠️"
        with st.expander(
            f"{badge_icon} Translation Quality & Layout Validation Report ({overall_vstatus})",
            expanded=(overall_vstatus != "VALIDATED" or bool(unreadable_items)),
        ):
            vc1, vc2, vc3, vc4, vc5 = st.columns(5)
            vc1.metric(
                "Page Count",
                f"{out_pg_cnt} / {src_pg_cnt}",
                delta="Exact Match" if page_match else "Mismatch",
            )
            vc2.metric(
                "Table Rows",
                f"{out_rows_sum} / {src_rows_sum}",
                delta="Preserved" if out_rows_sum == src_rows_sum else "Review",
            )
            vc3.metric("Avg OCR Conf.", f"{avg_ocr:.1f}%")
            vc4.metric("Translation Conf.", f"{avg_trans:.1f}%")
            vc5.metric("Unreadable / Low-Conf", len(unreadable_items))

            if page_reports:
                st.markdown("**Page-by-Page Validation Breakdown**")
                page_rows_display = [
                    {
                        "Page": pr.get("page_number"),
                        "Status": pr.get("page_status"),
                        "OCR Conf %": pr.get("ocr_confidence"),
                        "Trans Conf %": pr.get("translation_confidence"),
                        "Src Rows": pr.get("source_table_rows"),
                        "Out Rows": pr.get("translated_table_rows"),
                        "Overlaps": len(pr.get("overlapping_blocks", [])),
                        "Out of Bounds": len(pr.get("out_of_bounds_blocks", [])),
                        "Overflows": len(pr.get("overflow_blocks", [])),
                        "Missing IDs/Dates/Amts": (
                            len(pr.get("missing_doc_numbers", []))
                            + len(pr.get("missing_dates", []))
                            + len(pr.get("missing_amounts", []))
                            + len(pr.get("missing_survey_numbers", []))
                        ),
                        "Remaining Tamil": len(pr.get("remaining_tamil_blocks", [])),
                    }
                    for pr in page_reports
                ]
                st.dataframe(page_rows_display, use_container_width=True, hide_index=True)

            if val_warnings:
                st.warning("Validation Warnings:\n- " + "\n- ".join(val_warnings))

            if unreadable_items:
                st.warning(
                    f"⚠️ {len(unreadable_items)} unreadable or low-confidence source segment(s) flagged for human review."
                )
                st.json(unreadable_items)

    # -------------------------------------------------------------------------
    # 5. Page Navigation & Status Indicators
    # -------------------------------------------------------------------------
    st.markdown("---")
    st.markdown("### 📜 Side-by-Side Document Comparison")

    page_numbers = [p["page_number"] for p in extracted_pages]
    p_nav1, p_nav2, p_nav3 = st.columns([1, 2, 1])

    # Current page index state
    if "current_view_page" not in st.session_state:
        st.session_state["current_view_page"] = 1

    current_p_idx = page_numbers.index(st.session_state["current_view_page"]) if st.session_state["current_view_page"] in page_numbers else 0

    with p_nav1:
        if st.button("⬅️ Previous Page", disabled=(current_p_idx == 0), use_container_width=True):
            st.session_state["current_view_page"] = page_numbers[max(0, current_p_idx - 1)]
            st.rerun()

    with p_nav2:
        selected_p = st.selectbox(
            "Go to Page:",
            options=page_numbers,
            index=current_p_idx,
            format_func=lambda x: f"Page {x} of {total_pages}",
            key="page_nav_selector",
        )
        st.session_state["current_view_page"] = selected_p
        current_page_num = selected_p

    with p_nav3:
        if st.button("Next Page ➡️", disabled=(current_p_idx == len(page_numbers) - 1), use_container_width=True):
            st.session_state["current_view_page"] = page_numbers[min(len(page_numbers) - 1, current_p_idx + 1)]
            st.rerun()

    page_data = next((p for p in extracted_pages if p["page_number"] == current_page_num), None)
    current_trans = trans_by_page.get(current_page_num)

    # Status Indicators & Badges Bar
    b_col1, b_col2, b_col3, b_col4, b_col5 = st.columns([1.2, 1.2, 1.2, 1.2, 1.2])

    with b_col1:
        if current_trans:
            status = current_trans.get("translation_status")
            if status == "COMPLETED":
                st.markdown("**Status:** :green[🟢 Completed]")
            elif status == "NOT_REQUIRED":
                st.markdown("**Status:** :blue[🔵 Not Required (English)]")
            elif status == "WARNING_LOW_CONFIDENCE":
                st.markdown("**Status:** :orange[⚠️ Low Conf Warning]")
            else:
                st.markdown(f"**Status:** :red[🔴 {status}]")
        else:
            st.markdown("**Status:** :grey[⚪ Pending]")

    with b_col2:
        lang = page_data["detected_language"] if page_data else "Unknown"
        st.markdown(f"**Language:** `{lang}`")

    with b_col3:
        conf = page_data["confidence_score"] if page_data else 0.0
        conf_color = ":green" if conf >= 75 else (":orange" if conf >= 50 else ":red")
        st.markdown(f"**OCR Conf:** {conf_color}[**{conf:.1f}%**]")

    with b_col4:
        is_rev = page_data.get("is_reviewed") if page_data else False
        if is_rev:
            st.markdown("**Source:** :green[✔️ Verified Review]")
        else:
            st.markdown("**Source:** :orange[⚠️ Raw OCR]")

    with b_col5:
        needs_review = current_trans.get("requires_manual_review", False) if current_trans else (conf < 75.0)
        if needs_review:
            st.markdown("**Review:** :orange[⚠️ Required]")
        else:
            st.markdown("**Review:** :green[✅ Not Required]")

    # OCR Low-Confidence / Warning Alert
    if conf < 75.0 and not is_rev:
        st.warning(
            f"⚠️ **PROMINENT OCR UNCERTAINTY WARNING (Confidence: {conf:.1f}% vs Threshold: 75.0%):** "
            f"Page {current_page_num} contains raw OCR characters. Critical property identifiers "
            f"(Survey Numbers, Patta Numbers, Owner Names, Extents) may contain scan noise. "
            f"Verify against the original document scan on the left before relying on this translation."
        )

    # -------------------------------------------------------------------------
    # 6. Side-by-Side Visual Comparison (Original Scan vs Reconstructed PDF)
    # -------------------------------------------------------------------------
    left_panel, right_panel = st.columns([1, 1])

    # LEFT PANEL: Original Document
    with left_panel:
        st.markdown(f"#### 📄 Original Document (Page {current_page_num})")
        st.caption("Exact visual scan from source PDF (Original Tamil Record)")

        orig_img_bytes = DocumentIntelligenceService.get_page_preview_image(
            document_id=selected_doc_id,
            page_number=current_page_num,
            zoom=1.5,
        )
        if orig_img_bytes:
            st.image(
                orig_img_bytes,
                use_container_width=True,
                caption=f"Original Source Document (Page {current_page_num} of {total_pages})",
            )
        else:
            st.info("Original page scan unavailable.")

        with st.expander(f"🔍 View Extracted Text (Page {current_page_num})", expanded=False):
            source_display = (
                page_data["reviewed_text"]
                if (page_data.get("is_reviewed") and page_data.get("reviewed_text"))
                else (page_data.get("extracted_text") or "")
            )
            st.text_area(
                label="Extracted Text",
                value=source_display,
                height=250,
                key=f"left_raw_text_{current_page_num}",
                disabled=True,
            )

    # RIGHT PANEL: Reconstructed English Document
    with right_panel:
        st.markdown(f"#### 📘 Reconstructed English Document (Page {current_page_num})")
        st.caption("Exact coordinate-preserved English translation with original tables, borders & QR code")

        # Automatically ensure English PDF is generated so right panel always shows PDF preview
        if not has_translated_pdf:
            with st.spinner("⚡ Automatically generating coordinate-preserved English PDF..."):
                try:
                    translated_pdf_path = LayoutReconstructionService.generate_translated_pdf(
                        selected_doc_id, force_regenerate=True
                    )
                    has_translated_pdf = translated_pdf_path is not None and os.path.exists(translated_pdf_path)
                except Exception as e:
                    st.error(f"Failed to generate English PDF: {e}")

        if has_translated_pdf and translated_pdf_path and os.path.exists(translated_pdf_path):
            trans_img_bytes = LayoutReconstructionService.render_pdf_page_to_image(
                pdf_path=translated_pdf_path,
                page_number=current_page_num,
                dpi=150,
            )
            if trans_img_bytes:
                st.image(
                    trans_img_bytes,
                    use_container_width=True,
                    caption=f"Generated English PDF (Page {current_page_num} of {total_pages}) – Same Layout & Geometry",
                )
            else:
                st.warning("Could not render page from translated PDF.")

            # Quick PDF download & regenerate controls directly in right panel
            r_act1, r_act2 = st.columns([1, 1])
            with r_act1:
                with open(translated_pdf_path, "rb") as pf:
                    st.download_button(
                        label="📥 Download English PDF",
                        data=pf.read(),
                        file_name=f"{Path(selected_doc.original_filename).stem}_English_Translation.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                        key=f"panel_download_en_pdf_{current_page_num}",
                    )
            with r_act2:
                if st.button("🔄 Regenerate English PDF", key=f"panel_regen_btn_{current_page_num}", use_container_width=True):
                    with st.spinner("Regenerating coordinate-preserved English PDF..."):
                        LayoutReconstructionService.generate_translated_pdf(selected_doc_id, force_regenerate=True)
                        st.success("Regenerated English PDF!")
                        st.rerun()
        else:
            st.warning("⚠️ English PDF could not be generated. Check logs or click 'Generate English PDF' above.")

        with st.expander(f"🔍 Inspect Translation Text (Page {current_page_num})", expanded=False):
            if current_trans:
                st.caption(
                    f"**Provider:** `{current_trans.get('translation_provider')}` | "
                    f"**Model:** `{current_trans.get('translation_model')}`"
                )
                st.text_area(
                    label="English Legal Translation Text",
                    value=current_trans.get("translated_text", "") or "",
                    height=200,
                    key=f"right_trans_text_{current_page_num}",
                    disabled=True,
                )
            else:
                st.info("Translation pending for this page.")

    # -------------------------------------------------------------------------
    # 7. Quality Control & Manual Review Workflow (Requirement 9)
    # -------------------------------------------------------------------------
    st.markdown("---")
    with st.expander(f"✍️ Manual Review & Text Correction for Page {current_page_num}", expanded=False):
        st.markdown(
            "If OCR misread any character (e.g. Survey Number, Patta Number, or Owner Name), "
            "you can correct it below and regenerate the English PDF. "
            "**The original OCR output is permanently preserved without modification.**"
        )

        review_col1, review_col2 = st.columns([1, 1])

        with review_col1:
            raw_text_val = page_data.get("extracted_text") or ""
            st.text_area(
                "Original Raw OCR Output (Permanent & Immutable)",
                value=raw_text_val,
                height=200,
                disabled=True,
                key=f"qc_raw_val_{current_page_num}",
            )

        with review_col2:
            current_reviewed_val = page_data.get("reviewed_text") or raw_text_val
            user_edited_text = st.text_area(
                "Manually Corrected / Reviewed Text",
                value=current_reviewed_val,
                height=200,
                key=f"qc_edit_val_{current_page_num}",
            )

        review_notes_input = st.text_input(
            "Review Notes / Audit Remarks (Optional):",
            value=page_data.get("review_notes") or "",
            placeholder="e.g. Corrected Patta Number from 4$48 to 4548 after cross-referencing e-Services.",
            key=f"qc_notes_val_{current_page_num}",
        )

        save_rev_col1, save_rev_col2, _ = st.columns([1.5, 1.5, 2])

        with save_rev_col1:
            if st.button("💾 Save Review & Update English PDF", key=f"save_qc_{current_page_num}", type="primary"):
                with st.spinner("Saving manual review and regenerating English PDF..."):
                    DocumentIntelligenceService.save_page_review(
                        document_id=selected_doc_id,
                        page_number=current_page_num,
                        reviewed_text=user_edited_text,
                        review_notes=review_notes_input,
                    )
                    # Translate page with reviewed text
                    TranslationService.translate_page(
                        document_id=selected_doc_id,
                        page_number=current_page_num,
                        force_retranslate=True,
                    )
                    # Re-generate English PDF
                    LayoutReconstructionService.generate_translated_pdf(
                        document_id=selected_doc_id,
                        force_regenerate=True,
                    )
                    st.success("Review saved and English PDF updated successfully!")
                    st.rerun()

        with save_rev_col2:
            if page_data.get("is_reviewed"):
                if st.button("↺ Reset to Raw OCR", key=f"reset_qc_{current_page_num}"):
                    DocumentIntelligenceService.reset_page_review(selected_doc_id, current_page_num)
                    TranslationService.translate_page(selected_doc_id, current_page_num, force_retranslate=True)
                    LayoutReconstructionService.generate_translated_pdf(selected_doc_id, force_regenerate=True)
                    st.info("Reset to raw OCR and refreshed translation.")
                    st.rerun()
