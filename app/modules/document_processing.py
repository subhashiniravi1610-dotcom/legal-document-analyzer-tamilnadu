"""
Document Processing & Intelligence Module for Streamlit Frontend.

Provides:
- Property and Document selectors with comprehensive metadata display.
- Batch document intelligence processing with real-time progress tracking.
- Three specialized tabs:
  1. 📄 Page Extraction & Preview: Side-by-side original page image vs extracted text, search, and export.
  2. 🛡️ OCR Quality Control & Review: Configurable threshold, anomaly detection, legal entity inspection,
     and non-destructive manual review workspace.
  3. 🌐 Legal Translation: Tamil-to-English translation with strict provenance tracking (RAW_OCR_TEXT vs
     MANUALLY_REVIEWED_TEXT) and prominent OCR uncertainty warnings.
"""

import json
import streamlit as st
from typing import Optional, List, Dict, Any

from app.config import DEFAULT_OCR_CONFIDENCE_THRESHOLD
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.ocr_quality_control import OCRQualityControlService
from app.services.translation_service import TranslationService
from app.utils.helpers import format_file_size, format_timestamp


def render_document_processing():
    """Render the Document Processing & Intelligence interface."""
    st.title("⚡ Document Processing & Intelligence Engine")
    st.caption(
        "Multilingual Tamil & English OCR, OCR Quality Control, and Legal Due Diligence Translation for Tamil Nadu land records."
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
            key="proc_prop_select",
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
            key="proc_doc_select",
        )
        selected_doc_id = doc_options[selected_doc_label]

    # Selected document details
    selected_doc = doc_service.get_document_by_id(selected_doc_id)
    if not selected_doc:
        st.error("Selected document could not be retrieved.")
        return

    # -------------------------------------------------------------------------
    # 2. Document Information & Extraction Status Card
    # -------------------------------------------------------------------------
    proc_summary = DocumentIntelligenceService.get_processing_status(selected_doc_id)
    extracted_pages = DocumentIntelligenceService.get_extracted_pages(selected_doc_id)

    with st.container():
        st.markdown("---")
        card_col1, card_col2, card_col3, card_col4 = st.columns(4)

        with card_col1:
            st.metric("Document Category", selected_doc.document_category)
            st.caption(f"Filename: `{selected_doc.original_filename}`")

        with card_col2:
            st.metric("File Size", format_file_size(selected_doc.file_size))
            st.caption(f"Format: `{(selected_doc.file_type or 'PDF').upper()}`")

        with card_col3:
            total_pages_count = proc_summary["total_pages"] if proc_summary else len(extracted_pages)
            st.metric("Total Pages", total_pages_count if total_pages_count > 0 else "Not Scanned")
            status_text = proc_summary["processing_status"] if proc_summary else "UNPROCESSED"
            st.caption(f"Status: **{status_text}**")

        with card_col4:
            if extracted_pages:
                avg_conf = sum(p["confidence_score"] or 0 for p in extracted_pages) / len(extracted_pages)
                st.metric("Avg Quality / Confidence", f"{avg_conf:.1f}%")
                st.caption(f"{len(extracted_pages)} pages processed")
            else:
                st.metric("Extraction Status", "Pending")
                st.caption("Click Start Full Extraction below")

    # -------------------------------------------------------------------------
    # 3. Action Controls & Processing Execution
    # -------------------------------------------------------------------------
    st.markdown("---")
    ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([1.5, 1.2, 1.3])

    with ctrl_col1:
        start_btn = st.button("🚀 Start Full Extraction", use_container_width=True, type="primary")

    with ctrl_col2:
        force_ocr_checkbox = st.checkbox(
            "Force OCR on All Pages",
            value=False,
            help="Forces visual OCR rendering even on digital PDFs with embedded text layers.",
        )

    with ctrl_col3:
        ocr_engine_choice = st.selectbox(
            "Preferred OCR Engine",
            options=["Auto (EasyOCR Deep Learning)", "Tesseract OCR", "EasyOCR (Tamil + English)"],
            index=0,
        )

    # Map engine choice
    engine_param = None
    if "Tesseract" in ocr_engine_choice:
        engine_param = "tesseract"
    elif "EasyOCR" in ocr_engine_choice:
        engine_param = "easyocr"

    # Execution handling
    if start_btn:
        progress_bar = st.progress(0, text="Initializing Document Intelligence Engine...")
        status_box = st.empty()

        def update_progress(current: int, total: int, message: str):
            pct = int((current / max(1, total)) * 100)
            progress_bar.progress(pct, text=f"Processing page {current} of {total} ({pct}%)")
            status_box.info(f"⏳ {message}")

        try:
            with st.spinner("Processing document... Please wait."):
                res = DocumentIntelligenceService.process_document(
                    document_id=selected_doc_id,
                    force_ocr=force_ocr_checkbox,
                    ocr_engine_name=engine_param,
                    progress_callback=update_progress,
                )

            progress_bar.progress(100, text="Processing completed successfully!")
            status_box.success(
                f"✅ Completed! Processed {res['processed_pages']} / {res['total_pages']} pages. Status: {res['processing_status']}"
            )
            st.rerun()

        except Exception as e:
            status_box.error(f"❌ Processing failed: {str(e)}")
            st.exception(e)

    # -------------------------------------------------------------------------
    # 4. Multipage Navigation & Tabs
    # -------------------------------------------------------------------------
    if not extracted_pages:
        st.info("💡 No extracted pages available yet. Click **Start Full Extraction** above to begin.")
        return

    st.markdown("### 📄 Document Intelligence & Quality Control Workspace")

    # Common Page Selector for all tabs
    page_numbers = [p["page_number"] for p in extracted_pages]
    nav_col1, nav_col2 = st.columns([1.5, 2.5])
    with nav_col1:
        selected_page_num = st.selectbox(
            "Select Page to Inspect / Review / Translate:",
            options=page_numbers,
            format_func=lambda x: f"Page {x} of {len(extracted_pages)}",
            key="workspace_page_selector",
        )

    # Fetch fresh page data
    page_data = next((p for p in extracted_pages if p["page_number"] == selected_page_num), None)
    if not page_data:
        return

    # Render Tabs
    tab_extract, tab_qc, tab_translate = st.tabs([
        "📄 1. Page Extraction & Preview",
        "🛡️ 2. OCR Quality Control & Review",
        "🌐 3. Legal Translation (Tamil ➔ English)",
    ])

    # =========================================================================
    # TAB 1: Page Extraction & Preview
    # =========================================================================
    with tab_extract:
        # Search & Export Bar
        s_col1, s_col2, s_col3 = st.columns([2, 1, 1])

        with s_col1:
            search_query = st.text_input(
                "🔍 Search in Extracted Text",
                placeholder="Type Tamil or English keywords (e.g., 'சர்வே', 'Survey', 'Boundary')...",
                key="proc_search_query",
            )

        full_export_text = ""
        json_export_data = {
            "document_id": selected_doc.document_id,
            "original_filename": selected_doc.original_filename,
            "document_category": selected_doc.document_category,
            "sha256_hash": selected_doc.sha256_hash,
            "pages": [],
        }

        for p in extracted_pages:
            full_export_text += f"\n--- Page {p['page_number']} [{p['detected_language']}] [{p['extraction_method']}] ---\n"
            full_export_text += (p["extracted_text"] or "") + "\n"
            json_export_data["pages"].append(p)

        with s_col2:
            st.download_button(
                label="📥 Download TXT",
                data=full_export_text,
                file_name=f"{selected_doc.original_filename}_extracted.txt",
                mime="text/plain",
                use_container_width=True,
            )

        with s_col3:
            st.download_button(
                label="📥 Download JSON",
                data=json.dumps(json_export_data, ensure_ascii=False, indent=2, default=str),
                file_name=f"{selected_doc.original_filename}_extracted.json",
                mime="application/json",
                use_container_width=True,
            )

        # Badges
        badge_col1, badge_col2, badge_col3, badge_col4, badge_col5 = st.columns([1.2, 1.2, 1.2, 1, 1])

        with badge_col1:
            lang = page_data["detected_language"] or "Unknown"
            if "Tamil" in lang and "English" in lang:
                st.markdown(f"**Language:** :blue[🌐 {lang}]")
            elif "Tamil" in lang:
                st.markdown(f"**Language:** :green[🈳 {lang}]")
            elif "English" in lang:
                st.markdown(f"**Language:** :orange[🔤 {lang}]")
            else:
                st.markdown(f"**Language:** :grey[⚪ {lang}]")

        with badge_col2:
            method = page_data["extraction_method"] or "N/A"
            if method == "DIGITAL_PDF":
                st.markdown(f"**Method:** :green[⚡ Native Digital]")
            elif method == "OCR":
                st.markdown(f"**Method:** :blue[👁️ OCR Engine]")
            else:
                st.markdown(f"**Method:** :red[⚠️ {method}]")

        with badge_col3:
            engine_name = page_data["ocr_engine"] or ("PyMuPDF Text" if method == "DIGITAL_PDF" else "N/A")
            st.markdown(f"**Engine:** `{engine_name}`")

        with badge_col4:
            conf = page_data["confidence_score"] or 0.0
            if conf >= 80:
                st.markdown(f"**Quality:** :green[**{conf:.1f}%**]")
            elif conf >= 50:
                st.markdown(f"**Quality:** :orange[**{conf:.1f}%**]")
            else:
                st.markdown(f"**Quality:** :red[**{conf:.1f}%**]")

        with badge_col5:
            p_status = page_data["extraction_status"]
            if p_status == "SUCCESS":
                st.markdown(f"**Status:** :green[✔️ OK]")
            elif p_status == "BLANK":
                st.markdown(f"**Status:** :orange[📭 Blank]")
            elif p_status == "LOW_CONFIDENCE":
                st.markdown(f"**Status:** :orange[⚠️ Low Conf]")
            else:
                st.markdown(f"**Status:** :red[❌ Failed]")

        # Side-by-Side View
        view_col_left, view_col_right = st.columns([1, 1.2])

        with view_col_left:
            st.markdown(f"#### 🖼️ Original Page {selected_page_num}")
            img_bytes = DocumentIntelligenceService.get_page_preview_image(
                document_id=selected_doc_id,
                page_number=selected_page_num,
                zoom=1.5,
            )
            if img_bytes:
                st.image(img_bytes, use_container_width=True, caption=f"Page {selected_page_num} Original Document View")
            else:
                st.warning("Preview image could not be rendered for this page.")

        with view_col_right:
            st.markdown(f"#### 📝 Extracted Text (Page {selected_page_num})")
            raw_text = page_data["extracted_text"] or ""
            st.text_area(
                label="Extracted Text Content",
                value=raw_text,
                height=480,
                key=f"text_area_page_{selected_page_num}",
                help="Raw text extracted from this page.",
            )

            st.caption(f"Character count: {len(raw_text):,} | Word count: {len(raw_text.split()):,}")

            # Retry button
            act_col1, act_col2 = st.columns(2)
            with act_col1:
                retry_btn = st.button(
                    f"🔁 Retry Page {selected_page_num} (Force OCR)",
                    key=f"retry_btn_{selected_page_num}",
                    use_container_width=True,
                )
                if retry_btn:
                    with st.spinner(f"Re-running OCR on Page {selected_page_num}..."):
                        try:
                            DocumentIntelligenceService.retry_page(
                                document_id=selected_doc_id,
                                page_number=selected_page_num,
                                force_ocr=True,
                                ocr_engine_name=engine_param,
                            )
                            st.success(f"Page {selected_page_num} re-processed successfully!")
                            st.rerun()
                        except Exception as err:
                            st.error(f"Retry failed: {err}")

            with act_col2:
                st.download_button(
                    label=f"💾 Download Page {selected_page_num} (.txt)",
                    data=raw_text,
                    file_name=f"{selected_doc.original_filename}_page_{selected_page_num}.txt",
                    mime="text/plain",
                    use_container_width=True,
                )

    # =========================================================================
    # TAB 2: OCR Quality Control & Review
    # =========================================================================
    with tab_qc:
        st.markdown("#### 🛡️ OCR Quality Control & Verification Layer")
        st.caption(
            "Configurable quality assessment, legal entity validation, and non-destructive manual review."
        )

        # Configurable Confidence Threshold
        thresh_col1, thresh_col2 = st.columns([2, 1])
        with thresh_col1:
            conf_threshold = st.slider(
                "Configurable OCR Confidence Threshold (%)",
                min_value=50.0,
                max_value=95.0,
                value=DEFAULT_OCR_CONFIDENCE_THRESHOLD,
                step=1.0,
                help="Pages and entities with confidence scores below this threshold are flagged for mandatory human review.",
                key="qc_threshold_slider",
            )
        with thresh_col2:
            st.info(
                f"**Current Threshold:** `{conf_threshold:.1f}%`\n\n"
                f"*Notice:* OCR confidence is a statistical heuristic and is **never** treated as verified legal accuracy."
            )

        # Assess Quality
        qc_result = OCRQualityControlService.assess_page_quality(page_data, threshold=conf_threshold)

        # Prominent Warning Banner if Review is Required
        if qc_result["severity"] in ("HIGH", "WARNING"):
            st.error(qc_result["warning_message"])
        elif qc_result["severity"] == "ADVISORY":
            st.warning(qc_result["warning_message"])
        else:
            st.success(qc_result["warning_message"])

        # QC Metrics Cards
        qc_m1, qc_m2, qc_m3, qc_m4 = st.columns(4)
        with qc_m1:
            st.metric(
                "Page OCR Confidence",
                f"{qc_result['confidence_score']:.1f}%",
                delta=f"-{qc_result['confidence_gap']:.1f}% below threshold" if qc_result["is_below_threshold"] else "Meets threshold",
                delta_color="inverse" if qc_result["is_below_threshold"] else "normal",
            )
        with qc_m2:
            st.metric("QC Threshold", f"{conf_threshold:.1f}%")
        with qc_m3:
            review_status_label = "✅ Reviewed & Verified" if page_data.get("is_reviewed") else "⚠️ Unreviewed Raw OCR"
            st.metric("Review Status", review_status_label)
        with qc_m4:
            st.metric("Flagged Anomalies", f"{qc_result['anomalies_count']} Issues")

        # Property Entity & Anomaly Inspector
        with st.expander("🔍 Identified Property Entities & OCR Certainty Breakdown", expanded=True):
            entities = qc_result.get("entities", [])
            if entities:
                ent_cols = st.columns(len(entities) if len(entities) <= 4 else 4)
                for idx, ent in enumerate(entities):
                    col_target = ent_cols[idx % len(ent_cols)]
                    with col_target:
                        status_color = (
                            "red" if ent["status"] == "CORRUPTED_VALUE"
                            else ("orange" if ent["status"] == "UNCERTAIN" else "green")
                        )
                        st.markdown(
                            f"""
                            <div style="background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px; padding: 10px; margin-bottom: 8px;">
                                <div style="font-size: 11px; font-weight: 700; color: #475569; text-transform: uppercase;">
                                    {ent['label']}
                                </div>
                                <div style="font-size: 15px; font-weight: 800; color: #0F172A; margin: 4px 0;">
                                    <code>{ent['raw_value']}</code>
                                </div>
                                <div style="font-size: 11px; color: {status_color}; font-weight: 600;">
                                    ● [{ent['status']}]
                                </div>
                                <div style="font-size: 10.5px; color: #64748B; margin-top: 2px;">
                                    {ent['notes']}
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
            else:
                st.caption("No standard property entity patterns detected on this page.")

        # Side-by-Side Review Workspace
        st.markdown("---")
        st.markdown("#### ✍️ Side-by-Side Review Workspace")
        st.caption(
            "Original document displayed alongside permanent raw OCR output and editable reviewed-text field."
        )

        qc_col_left, qc_col_right = st.columns([1, 1.2])

        with qc_col_left:
            st.markdown(f"**Original Document (Page {selected_page_num})**")
            if img_bytes:
                st.image(img_bytes, use_container_width=True, caption="Zoomed Document Inspection")
            else:
                st.warning("Preview unavailable.")

        with qc_col_right:
            st.markdown(f"**Editable Reviewed-Text Field (Page {selected_page_num})**")

            # Determine initial text for reviewed field
            current_reviewed_text = page_data.get("reviewed_text")
            initial_field_value = current_reviewed_text if (page_data.get("is_reviewed") and current_reviewed_text) else (page_data.get("extracted_text") or "")

            reviewed_text_input = st.text_area(
                "Manual Correction Field (Original OCR is preserved permanently):",
                value=initial_field_value,
                height=380,
                key=f"reviewed_text_input_{selected_page_num}",
                help="Edit and correct inaccurate characters, survey numbers, or owner names. Original OCR output will not be modified.",
            )

            notes_input = st.text_input(
                "Reviewer Notes / Verification Remarks (Optional):",
                value=page_data.get("review_notes") or "",
                placeholder="e.g., Verified Patta Number as 4548 from e-Services reference; corrected village spelling.",
                key=f"notes_input_{selected_page_num}",
            )

            rev_btn_col1, rev_btn_col2 = st.columns(2)

            with rev_btn_col1:
                save_review_btn = st.button(
                    "💾 Save Reviewed Text & Mark Verified",
                    type="primary",
                    use_container_width=True,
                    key=f"save_rev_btn_{selected_page_num}",
                )
                if save_review_btn:
                    try:
                        DocumentIntelligenceService.save_page_review(
                            document_id=selected_doc_id,
                            page_number=selected_page_num,
                            reviewed_text=reviewed_text_input,
                            review_notes=notes_input,
                        )
                        st.success("✅ Page review saved successfully! Original OCR text preserved verbatim.")
                        st.rerun()
                    except Exception as err:
                        st.error(f"Failed to save review: {err}")

            with rev_btn_col2:
                reset_review_btn = st.button(
                    "↺ Reset to Raw OCR",
                    use_container_width=True,
                    key=f"reset_rev_btn_{selected_page_num}",
                )
                if reset_review_btn:
                    try:
                        DocumentIntelligenceService.reset_page_review(
                            document_id=selected_doc_id,
                            page_number=selected_page_num,
                        )
                        st.info("Review reset. Reverted to unreviewed raw OCR state.")
                        st.rerun()
                    except Exception as err:
                        st.error(f"Failed to reset review: {err}")

            # Permanent Raw OCR Text Display
            with st.expander("🔒 Permanent Raw OCR Output (Immutable Archive)", expanded=False):
                st.code(page_data.get("extracted_text") or "", language="text")
                st.caption("This raw OCR text is cryptographically bound and permanently preserved.")

    # =========================================================================
    # TAB 3: Legal Translation (Tamil ➔ English)
    # =========================================================================
    with tab_translate:
        st.markdown("#### 🌐 Tamil-to-English Legal Translation Engine")
        st.caption(
            "Translates Tamil Nadu revenue documents with strict source provenance tracking. "
            "Never silently corrects or invents missing characters."
        )

        is_page_reviewed = bool(page_data.get("is_reviewed"))
        has_reviewed_text = bool(page_data.get("reviewed_text"))

        # Translation Source Status Card
        trans_src_col1, trans_src_col2 = st.columns([2, 1])

        with trans_src_col1:
            if is_page_reviewed and has_reviewed_text:
                st.markdown(
                    """
                    <div style="background-color: #ECFDF5; border-left: 5px solid #10B981; padding: 12px; border-radius: 6px; margin-bottom: 12px;">
                        <strong style="color: #065F46;">🟢 Translation Source: MANUALLY_REVIEWED_TEXT</strong>
                        <div style="font-size: 12px; color: #047857; margin-top: 4px;">
                            This page has been manually reviewed and verified by a user. Translation will be generated from verified text.
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    """
                    <div style="background-color: #FFFBEB; border-left: 5px solid #F59E0B; padding: 12px; border-radius: 6px; margin-bottom: 12px;">
                        <strong style="color: #92400E;">⚠️ Translation Source: RAW_OCR_TEXT (Unverified)</strong>
                        <div style="font-size: 12px; color: #B45309; margin-top: 4px;">
                            No manual review found for this page. Translation will proceed directly from raw OCR output.
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        with trans_src_col2:
            force_raw_trans = st.checkbox(
                "Force Raw OCR Translation",
                value=False,
                help="Bypasses manual review to demonstrate unreviewed translation with prominent uncertainty warning.",
                key="force_raw_trans_check",
            )

        # Prominent Warning Banner if Translating Unreviewed Text with Low Confidence
        page_conf = float(page_data.get("confidence_score") or 0.0)
        is_low_conf = page_conf < conf_threshold

        if (not is_page_reviewed or force_raw_trans) and is_low_conf:
            st.warning(
                f"⚠️ **PROMINENT OCR UNCERTAINTY WARNING (Confidence: {page_conf:.1f}% vs Threshold: {conf_threshold:.1f}%):**\n\n"
                f"This page has **not** undergone manual human review. Critical property entities (such as Survey Numbers, "
                f"Patta Numbers, Owner Names, and Measurements) may contain OCR inaccuracies, symbol noise, or misread characters. "
                f"Manual review in the **'OCR Quality Control & Review'** tab is strongly recommended before legal reliance."
            )

        # Translation Trigger Controls
        trans_ctrl_col1, trans_ctrl_col2 = st.columns([1.5, 2.5])

        with trans_ctrl_col1:
            translate_btn = st.button(
                f"🚀 Translate Page {selected_page_num} to English",
                type="primary",
                use_container_width=True,
                key=f"translate_btn_{selected_page_num}",
            )

        if translate_btn:
            with st.spinner(f"Translating Page {selected_page_num} to English..."):
                try:
                    res_trans = TranslationService.translate_page(
                        document_id=selected_doc_id,
                        page_number=selected_page_num,
                        confidence_threshold=conf_threshold,
                        force_raw_ocr=force_raw_trans,
                    )
                    st.success(f"Translation completed successfully! Source: `{res_trans['translation_source']}`")
                    st.rerun()
                except Exception as t_err:
                    st.error(f"Translation error: {t_err}")

        # Display Translation Results if Available
        current_trans_text = page_data.get("translated_text")
        trans_source = page_data.get("translation_source")
        trans_status = page_data.get("translation_status")
        trans_warning = page_data.get("translation_warning")
        trans_engine = page_data.get("translation_engine") or getattr(TranslationService, "ENGINE_NAME", "Domain Legal Translation Engine")

        if current_trans_text:
            st.markdown("---")
            st.markdown("#### 📜 Bilingual Comparison: Tamil Source vs English Translation")

            # Metadata bar
            m_col1, m_col2, m_col3 = st.columns([1.2, 1.2, 1.6])
            with m_col1:
                st.caption(f"**Source Provenance:** `{trans_source or 'N/A'}`")
            with m_col2:
                st.caption(f"**Engine:** `{trans_engine}`")
            with m_col3:
                st.caption(f"**Translated At:** {format_timestamp(page_data.get('translated_at'))}")

            if trans_warning and "WARNING" in (trans_status or ""):
                st.info(f"**Active Warning Attached to Record:**\n\n{trans_warning}")

            # Side-by-side Bilingual Display
            bilingual_left, bilingual_right = st.columns([1, 1.2])

            with bilingual_left:
                src_label = "Tamil Source (Reviewed & Verified)" if trans_source == "MANUALLY_REVIEWED_TEXT" else "Tamil Source (Raw OCR)"
                st.markdown(f"**{src_label}**")
                display_source_text = page_data.get("reviewed_text") if trans_source == "MANUALLY_REVIEWED_TEXT" else page_data.get("extracted_text")
                st.text_area(
                    "Source Tamil Text",
                    value=display_source_text or "",
                    height=450,
                    key=f"trans_src_display_{selected_page_num}",
                    disabled=True,
                )

            with bilingual_right:
                st.markdown("**English Legal Translation**")
                st.text_area(
                    "English Translation",
                    value=current_trans_text,
                    height=450,
                    key=f"trans_output_display_{selected_page_num}",
                    disabled=True,
                )

            # Export Buttons
            dl_col1, dl_col2 = st.columns(2)
            with dl_col1:
                st.download_button(
                    label=f"💾 Download English Translation (Page {selected_page_num})",
                    data=current_trans_text,
                    file_name=f"{selected_doc.original_filename}_page_{selected_page_num}_translated.txt",
                    mime="text/plain",
                    use_container_width=True,
                    key=f"dl_trans_txt_{selected_page_num}",
                )

            with dl_col2:
                audit_export = {
                    "document_id": selected_doc.document_id,
                    "filename": selected_doc.original_filename,
                    "page_number": selected_page_num,
                    "confidence_score": page_data.get("confidence_score"),
                    "qc_threshold": conf_threshold,
                    "translation_source": trans_source,
                    "translation_status": trans_status,
                    "translation_warning": trans_warning,
                    "translation_engine": trans_engine,
                    "translated_at": str(page_data.get("translated_at")),
                    "raw_ocr_text": page_data.get("extracted_text"),
                    "reviewed_text": page_data.get("reviewed_text"),
                    "is_reviewed": page_data.get("is_reviewed"),
                    "english_translation": current_trans_text,
                }
                st.download_button(
                    label=f"📥 Download Bilingual Audit Record (.json)",
                    data=json.dumps(audit_export, ensure_ascii=False, indent=2, default=str),
                    file_name=f"{selected_doc.original_filename}_page_{selected_page_num}_audit.json",
                    mime="application/json",
                    use_container_width=True,
                    key=f"dl_trans_json_{selected_page_num}",
                )
        else:
            st.info("💡 No translation generated yet for this page. Click **Translate Page to English** above.")
