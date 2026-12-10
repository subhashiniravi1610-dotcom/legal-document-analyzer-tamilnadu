"""
Property Data Extraction Module for Streamlit Frontend (Phase 4).
Provides:
- Property and Document selectors.
- 1-Click Automated Property Data Extraction with document-specific schemas.
- Side-by-Side Dual-Panel Inspector:
    * Left Panel: Source Document PDF/Image Page Preview & Verbatim Evidence Snippet.
    * Right Panel: Category-grouped structured fields with inline editing, verification, and discrepancy flags.
- Real-time status indicators (AI_EXTRACTED, MANUALLY_CORRECTED, MANUALLY_VERIFIED, UNCERTAIN, NOT_AVAILABLE).
- One-click Batch Verification for clean fields.
- Direct Export to structured JSON and formatted multi-tab Excel workbooks.
- Comprehensive field table with search and category filtering.
"""

import os
import json
from pathlib import Path
from typing import Optional, List, Dict, Any
import streamlit as st
import pandas as pd

from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.extraction import PropertyExtractionService, DocumentCategory, FieldCategory
from app.services.extraction.schemas import ReviewStatus
from app.utils.helpers import format_file_size, format_timestamp


# Category display metadata
CATEGORY_META = {
    FieldCategory.ADMINISTRATIVE.value: {"label": "🏛️ Administrative Jurisdiction", "order": 1},
    FieldCategory.REGISTRATION.value: {"label": "📜 Registration Details", "order": 2},
    FieldCategory.PARTIES.value: {"label": "👥 Parties & Ownership", "order": 3},
    FieldCategory.PROPERTY_SCHEDULE.value: {"label": "📍 Property Schedule & Description", "order": 4},
    FieldCategory.BOUNDARIES.value: {"label": "🧭 Boundaries (North, South, East, West)", "order": 5},
    FieldCategory.MEASUREMENTS.value: {"label": "📐 Measurements & Extent", "order": 6},
    FieldCategory.FINANCIAL.value: {"label": "💰 Financial & Consideration", "order": 7},
    FieldCategory.REFERENCE.value: {"label": "🔗 References & Prior Deeds", "order": 8},
}

STATUS_BADGES = {
    ReviewStatus.AI_EXTRACTED.value: {"label": "🤖 AI Extracted", "color": "#2563EB", "bg": "#EFF6FF", "border": "#BFDBFE"},
    ReviewStatus.MANUALLY_CORRECTED.value: {"label": "✏️ Manually Corrected", "color": "#7C3AED", "bg": "#F5F3FF", "border": "#DDD6FE"},
    ReviewStatus.MANUALLY_VERIFIED.value: {"label": "✅ Verified", "color": "#059669", "bg": "#ECFDF5", "border": "#A7F3D0"},
    ReviewStatus.UNCERTAIN.value: {"label": "⚠️ Uncertain / Flagged", "color": "#D97706", "bg": "#FFFBEB", "border": "#FDE68A"},
    ReviewStatus.NOT_AVAILABLE.value: {"label": "⚪ Not Available", "color": "#64748B", "bg": "#F8FAFC", "border": "#E2E8F0"},
}


def render_status_pill(status: str) -> str:
    """Render an HTML pill badge for review status."""
    meta = STATUS_BADGES.get(status, STATUS_BADGES[ReviewStatus.AI_EXTRACTED.value])
    return (
        f'<span style="background-color: {meta["bg"]}; color: {meta["color"]}; '
        f'border: 1px solid {meta["border"]}; border-radius: 9999px; padding: 2px 10px; '
        f'font-size: 11px; font-weight: 600; display: inline-block;">'
        f'{meta["label"]}</span>'
    )


def render_property_data_extraction():
    """Render the Automated Property Data Extraction interface."""
    st.title("🏛️ Property Data Extraction & Provenance (Phase 4)")
    st.caption(
        "Automated document-specific extraction, deterministic validation, cross-language discrepancy detection, "
        "and field-level provenance tracing for Tamil Nadu property records."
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
            key="extract_prop_select",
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
            "2. Select Property Document",
            options=list(doc_options.keys()),
            key="extract_doc_select",
        )
        selected_doc_id = doc_options[selected_doc_label]

    selected_doc = doc_service.get_document_by_id(selected_doc_id)
    if not selected_doc:
        st.error("Selected document could not be retrieved.")
        return

    # Check text extraction status
    extracted_pages = DocumentIntelligenceService.get_extracted_pages(selected_doc_id)
    if not extracted_pages:
        st.warning(
            "⚠️ This document has not been processed for OCR / text extraction yet. "
            "Please run text extraction first in 'Document Processing' or 'Document Translation'."
        )
        if st.button("⚡ Process Text Extraction Now", type="primary"):
            with st.spinner("Extracting text and running OCR intelligence..."):
                DocumentIntelligenceService.process_document(selected_doc_id)
            st.success("OCR Text Extraction completed! You can now run structured data extraction.")
            st.rerun()
        return

    # Fetch existing property extractions
    extractions = PropertyExtractionService.get_document_extractions(selected_doc_id)
    total_pages = len(extracted_pages)

    # -------------------------------------------------------------------------
    # 2. Document Summary & Extraction Metric Cards
    # -------------------------------------------------------------------------
    st.markdown("---")
    m_col1, m_col2, m_col3, m_col4, m_col5 = st.columns(5)

    total_fields = len(extractions)
    ai_count = sum(1 for e in extractions if e["review_status"] == ReviewStatus.AI_EXTRACTED.value)
    verified_count = sum(1 for e in extractions if e["review_status"] == ReviewStatus.MANUALLY_VERIFIED.value)
    corrected_count = sum(1 for e in extractions if e["review_status"] == ReviewStatus.MANUALLY_CORRECTED.value)
    uncertain_count = sum(1 for e in extractions if e["review_status"] == ReviewStatus.UNCERTAIN.value or e["discrepancy_flag"])
    na_count = sum(1 for e in extractions if e["review_status"] == ReviewStatus.NOT_AVAILABLE.value)

    with m_col1:
        st.metric("Total Extracted Fields", total_fields)
        st.caption(f"Category: `{selected_doc.document_category}`")

    with m_col2:
        st.metric("Manually Verified", f"{verified_count} / {total_fields}")
        st.caption(f"Corrected: {corrected_count}")

    with m_col3:
        st.metric("AI Extracted", ai_count)
        st.caption("Awaiting user review")

    with m_col4:
        st.metric("Discrepancies / Uncertain", uncertain_count)
        st.caption("Needs attention")

    with m_col5:
        st.metric("Not Available", na_count)
        st.caption(f"{total_pages} Document Pages")

    # -------------------------------------------------------------------------
    # 3. Action Controls: Run Extraction, Batch Verify, JSON & Excel Export
    # -------------------------------------------------------------------------
    st.markdown("---")
    act_col1, act_col2, act_col3, act_col4 = st.columns([1.5, 1.5, 1.1, 1.1])

    with act_col1:
        extract_btn = st.button(
            "⚡ Run Property Data Extraction",
            type="primary",
            use_container_width=True,
            key="btn_run_extraction",
            help="Extracts all structured property fields using document-specific legal schemas, OCR text, and deterministic rules.",
        )

    with act_col2:
        batch_verify_btn = st.button(
            "✅ Batch Verify All Valid Fields",
            use_container_width=True,
            key="btn_batch_verify",
            disabled=(total_fields == 0),
            help="Marks all AI-extracted and corrected fields without discrepancies as MANUALLY_VERIFIED.",
        )

    with act_col3:
        if total_fields > 0:
            json_str = PropertyExtractionService.export_to_json(selected_doc_id)
            st.download_button(
                label="📥 Export JSON",
                data=json_str,
                file_name=f"property_extractions_doc_{selected_doc_id}.json",
                mime="application/json",
                use_container_width=True,
            )
        else:
            st.button("📥 Export JSON", disabled=True, use_container_width=True)

    with act_col4:
        if total_fields > 0:
            excel_bytes = PropertyExtractionService.export_to_excel(selected_doc_id)
            st.download_button(
                label="📊 Export Excel",
                data=excel_bytes,
                file_name=f"property_extractions_doc_{selected_doc_id}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        else:
            st.button("📊 Export Excel", disabled=True, use_container_width=True)

    # Handle Run Extraction Action
    if extract_btn:
        progress_bar = st.progress(0, text="Starting document property data extraction...")
        try:
            def update_progress(current: int, total: int, msg: str):
                pct = int((current / max(1, total)) * 100)
                progress_bar.progress(min(100, pct), text=msg)

            with st.spinner("Extracting structured fields and verifying provenance..."):
                PropertyExtractionService.extract_document(
                    document_id=selected_doc_id,
                    progress_callback=update_progress,
                )
            st.success(f"Successfully extracted property data for '{selected_doc.original_filename}'!")
            st.rerun()
        except Exception as e:
            st.error(f"Error during property extraction: {e}")

    # Handle Batch Verify Action
    if batch_verify_btn:
        verified_num = PropertyExtractionService.batch_verify_document(selected_doc_id)
        st.success(f"Successfully verified {verified_num} fields!")
        st.rerun()

    # If no extractions exist yet, display prompt and return
    if not extractions:
        st.info(
            "💡 No structured property fields have been extracted yet for this document. "
            "Click **'⚡ Run Property Data Extraction'** above to extract property schedules, boundaries, "
            "parties, registration details, and prior title references."
        )
        return

    # -------------------------------------------------------------------------
    # 4. View Tabs: Dual-Panel Inspector vs Comprehensive Table
    # -------------------------------------------------------------------------
    st.markdown("---")
    tab_inspector, tab_table = st.tabs([
        "🔍 Side-by-Side Dual-Panel Inspector",
        "📋 Comprehensive Field Table & Audit Log",
    ])

    # -------------------------------------------------------------------------
    # TAB 1: SIDE-BY-SIDE DUAL-PANEL INSPECTOR
    # -------------------------------------------------------------------------
    with tab_inspector:
        left_panel, right_panel = st.columns([1, 1.25])

        # Page navigation state for left preview
        page_numbers = [p["page_number"] for p in extracted_pages]
        if "inspect_page_num" not in st.session_state:
            st.session_state["inspect_page_num"] = 1

        curr_page = st.session_state["inspect_page_num"]
        if curr_page not in page_numbers:
            curr_page = page_numbers[0]
            st.session_state["inspect_page_num"] = curr_page

        curr_idx = page_numbers.index(curr_page)

        # LEFT PANEL: Source Document & Verbatim Evidence Viewer
        with left_panel:
            st.markdown(f"#### 📄 Source Document Scan (Page {curr_page})")
            st.caption(f"Original file: `{selected_doc.original_filename}` | Total Pages: {total_pages}")

            # Page navigation controls
            pn1, pn2, pn3 = st.columns([1, 2, 1])
            with pn1:
                if st.button("⬅️ Prev", disabled=(curr_idx == 0), key="btn_prev_page", use_container_width=True):
                    st.session_state["inspect_page_num"] = page_numbers[max(0, curr_idx - 1)]
                    st.rerun()
            with pn2:
                sel_p = st.selectbox(
                    "Page Selector",
                    options=page_numbers,
                    index=curr_idx,
                    format_func=lambda x: f"Page {x} of {total_pages}",
                    key="sb_inspect_page",
                    label_visibility="collapsed",
                )
                if sel_p != curr_page:
                    st.session_state["inspect_page_num"] = sel_p
                    st.rerun()
            with pn3:
                if st.button("Next ➡️", disabled=(curr_idx == len(page_numbers) - 1), key="btn_next_page", use_container_width=True):
                    st.session_state["inspect_page_num"] = page_numbers[min(len(page_numbers) - 1, curr_idx + 1)]
                    st.rerun()

            # Render Page Preview Image
            img_bytes = DocumentIntelligenceService.get_page_preview_image(
                document_id=selected_doc_id,
                page_number=curr_page,
                zoom=1.5,
            )
            if img_bytes:
                st.image(
                    img_bytes,
                    use_container_width=True,
                    caption=f"Source Page {curr_page} Preview",
                )
            else:
                st.info("Preview image unavailable for this page.")

            # Current page OCR text viewer
            page_obj = next((p for p in extracted_pages if p["page_number"] == curr_page), None)
            if page_obj:
                with st.expander(f"📜 View Raw Page {curr_page} Text / OCR", expanded=False):
                    st.text_area(
                        "Raw Extracted Text",
                        value=page_obj.get("extracted_text", "") or "No text extracted",
                        height=180,
                        disabled=True,
                        key=f"raw_text_p_{curr_page}",
                    )

            # Selected Evidence Context Card
            active_field_id = st.session_state.get("active_field_id")
            active_field = next((e for e in extractions if e["extraction_id"] == active_field_id), None) if active_field_id else None

            if active_field:
                st.markdown("---")
                st.markdown("##### 📌 Selected Field Evidence Snippet")
                st.info(
                    f"**Field:** {active_field['field_label']}\n\n"
                    f"**Source Page:** Page {active_field['source_page']}\n\n"
                    f"**Extraction Method:** `{active_field['extraction_method']}`\n\n"
                    f"**Verbatim Evidence Snippet:**\n> {active_field.get('source_text') or '(No snippet text recorded)'}"
                )

        # RIGHT PANEL: Structured Fields & Verification Controls
        with right_panel:
            st.markdown("#### 📑 Extracted Property Fields & Evidence")
            st.caption("Verify, edit, or flag extracted values with direct provenance links.")

            # Filters: Search & Status
            f_col1, f_col2 = st.columns([1.5, 1])
            with f_col1:
                search_query = st.text_input(
                    "🔍 Search Fields",
                    placeholder="Search by field name, value, survey no...",
                    key="search_fields_input",
                )
            with f_col2:
                status_filter = st.selectbox(
                    "Filter by Status",
                    options=["All Statuses", "AI Extracted", "Manually Verified", "Manually Corrected", "Discrepancies / Uncertain", "Not Available"],
                    key="status_filter_select",
                )

            # Filter extractions
            filtered_extractions = extractions
            if search_query:
                q = search_query.lower()
                filtered_extractions = [
                    e for e in filtered_extractions
                    if q in e["field_label"].lower()
                    or q in e["field_name"].lower()
                    or q in str(e["extracted_value"]).lower()
                    or q in str(e.get("original_value", "")).lower()
                ]

            if status_filter == "AI Extracted":
                filtered_extractions = [e for e in filtered_extractions if e["review_status"] == ReviewStatus.AI_EXTRACTED.value]
            elif status_filter == "Manually Verified":
                filtered_extractions = [e for e in filtered_extractions if e["review_status"] == ReviewStatus.MANUALLY_VERIFIED.value]
            elif status_filter == "Manually Corrected":
                filtered_extractions = [e for e in filtered_extractions if e["review_status"] == ReviewStatus.MANUALLY_CORRECTED.value]
            elif status_filter == "Discrepancies / Uncertain":
                filtered_extractions = [e for e in filtered_extractions if e["review_status"] == ReviewStatus.UNCERTAIN.value or e["discrepancy_flag"]]
            elif status_filter == "Not Available":
                filtered_extractions = [e for e in filtered_extractions if e["review_status"] == ReviewStatus.NOT_AVAILABLE.value]

            # Group fields by category
            categories_present = sorted(
                list(set(e["field_category"] for e in filtered_extractions)),
                key=lambda c: CATEGORY_META.get(c, {}).get("order", 99),
            )

            if not filtered_extractions:
                st.info("No fields match the current search / filter criteria.")

            for cat in categories_present:
                cat_fields = [e for e in filtered_extractions if e["field_category"] == cat]
                cat_info = CATEGORY_META.get(cat, {"label": f"📁 {cat.title()}", "order": 99})

                with st.expander(f"{cat_info['label']} ({len(cat_fields)} fields)", expanded=True):
                    for field in cat_fields:
                        fid = field["extraction_id"]
                        field_val = field["extracted_value"] or ""
                        is_flagged = field["discrepancy_flag"]
                        disc_details = field.get("discrepancy_details") or ""
                        status = field["review_status"]
                        src_page = field.get("source_page") or 1

                        # Card container for field
                        card_border = "#F59E0B" if is_flagged else ("#10B981" if status == ReviewStatus.MANUALLY_VERIFIED.value else "#E2E8F0")
                        st.markdown(
                            f"""
                            <div style="border: 1px solid {card_border}; border-radius: 8px; padding: 12px; margin-bottom: 12px; background-color: #FFFFFF;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                    <span style="font-weight: 700; font-size: 14px; color: #0F172A;">{field['field_label']}</span>
                                    <div>
                                        <span style="background-color: #F1F5F9; color: #475569; border-radius: 4px; padding: 2px 6px; font-size: 11px; margin-right: 6px;">📄 Page {src_page}</span>
                                        {render_status_pill(status)}
                                    </div>
                                </div>
                                <div style="font-size: 11px; color: #64748B; margin-bottom: 6px;">
                                    Key: <code>{field['field_name']}</code> | Method: <code>{field['extraction_method']}</code> | Confidence: <code>{field.get('confidence_score', 0):.1f}%</code>
                                </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        # Show discrepancy alert if flagged
                        if is_flagged:
                            st.warning(f"⚠️ **Discrepancy / Uncertainty:** {disc_details}")

                        # Show dual-language provenance if Tamil OCR is present
                        if field.get("original_value") and field["original_value"] != field_val:
                            st.markdown(
                                f"<div style='font-size: 12px; color: #334155; background: #F8FAFC; padding: 6px 10px; border-radius: 4px; margin-bottom: 6px;'>"
                                f"<strong>தமிழ் Original:</strong> {field['original_value']} &nbsp;|&nbsp; "
                                f"<strong>English Translation:</strong> {field.get('english_value') or 'N/A'}"
                                f"</div>",
                                unsafe_allow_html=True,
                            )

                        # Inline editing input
                        col_val, col_btn_view = st.columns([3.5, 1])
                        with col_val:
                            edited_val = st.text_input(
                                f"Value for {field['field_label']}",
                                value=field_val,
                                key=f"inp_{fid}",
                                label_visibility="collapsed",
                            )
                        with col_btn_view:
                            if st.button(f"🔍 P.{src_page}", key=f"btn_src_{fid}", help=f"Jump to source Page {src_page} in left preview"):
                                st.session_state["inspect_page_num"] = src_page
                                st.session_state["active_field_id"] = fid
                                st.rerun()

                        # Action buttons row: Save, Verify, Flag
                        act_b1, act_b2, act_b3 = st.columns([1, 1, 1])
                        with act_b1:
                            if st.button("💾 Save Edit", key=f"save_{fid}", use_container_width=True):
                                PropertyExtractionService.update_field_value(
                                    extraction_id=fid,
                                    new_value=edited_val,
                                    notes="Manually updated via Streamlit Field Inspector",
                                )
                                st.toast(f"Updated '{field['field_label']}'")
                                st.rerun()

                        with act_b2:
                            is_ver = (status == ReviewStatus.MANUALLY_VERIFIED.value)
                            if st.button("✅ Verify", key=f"ver_{fid}", disabled=is_ver, use_container_width=True):
                                PropertyExtractionService.verify_field(fid)
                                st.toast(f"Verified '{field['field_label']}'")
                                st.rerun()

                        with act_b3:
                            if st.button("⚠️ Flag", key=f"flag_{fid}", use_container_width=True):
                                PropertyExtractionService.flag_field_uncertain(
                                    extraction_id=fid,
                                    reason="Manually flagged by user during document review",
                                )
                                st.toast(f"Flagged '{field['field_label']}'")
                                st.rerun()

                        st.markdown("</div>", unsafe_allow_html=True)

    # -------------------------------------------------------------------------
    # TAB 2: COMPREHENSIVE FIELD TABLE & AUDIT LOG
    # -------------------------------------------------------------------------
    with tab_table:
        st.markdown("#### 📋 Complete Field Extraction Table")
        st.caption(f"Full inventory of all {total_fields} structured fields extracted for Document #{selected_doc_id}.")

        # Convert to DataFrame
        table_rows = []
        for e in extractions:
            table_rows.append({
                "ID": e["extraction_id"],
                "Category": e["field_category"].title(),
                "Field Label": e["field_label"],
                "Extracted Value": e["extracted_value"] or "(Empty)",
                "Original Value (Tamil)": e.get("original_value") or "",
                "English Value": e.get("english_value") or "",
                "Page": e.get("source_page") or 1,
                "Status": e["review_status"],
                "Discrepancy": "⚠️ Yes" if e["discrepancy_flag"] else "No",
                "Method": e["extraction_method"],
                "Confidence": f"{e.get('confidence_score', 0):.1f}%",
                "Updated At": str(e.get("updated_at", ""))[:19],
            })

        df = pd.DataFrame(table_rows)

        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "ID": st.column_config.NumberColumn(width="small"),
                "Page": st.column_config.NumberColumn(width="small"),
                "Extracted Value": st.column_config.TextColumn(width="large"),
                "Status": st.column_config.TextColumn(width="medium"),
            },
        )

        st.markdown("---")
        st.markdown("#### 🔍 Discrepancy & Provenance Details")
        discrepant_fields = [e for e in extractions if e["discrepancy_flag"] or e["review_status"] == ReviewStatus.UNCERTAIN.value]
        if discrepant_fields:
            for df_item in discrepant_fields:
                st.warning(
                    f"**Field:** {df_item['field_label']} (Page {df_item['source_page']})\n\n"
                    f"**Extracted Value:** `{df_item['extracted_value']}`\n\n"
                    f"**Discrepancy Details:** {df_item.get('discrepancy_details')}\n\n"
                    f"**Verbatim Source Snippet:** > {df_item.get('source_text') or 'N/A'}"
                )
        else:
            st.success("✅ No discrepancies or conflicting data detected across extracted fields.")
