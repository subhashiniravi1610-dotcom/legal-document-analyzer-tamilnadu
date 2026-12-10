"""Document Upload Module.
Supports batch uploads of PDFs and images, manual document categorization across 16 Tamil Nadu
legal deed types, SHA-256 calculation, and strict file validation.
"""

import streamlit as st
import pandas as pd
from app.config import MAX_UPLOAD_SIZE_MB, ALLOWED_EXTENSIONS
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.utils.constants import DOCUMENT_CATEGORIES, DOCUMENT_CATEGORY_DETAILS
from app.utils.helpers import format_file_size


def render_document_upload():
    """Render Document Upload user interface."""
    st.title("📤 Document Upload & Categorisation")
    st.caption("Upload property deeds, encumbrance certificates, and revenue sketches for legal due diligence.")

    auth_user = st.session_state.get("auth_user") or {}
    uid = auth_user.get("user_id")
    role = auth_user.get("role")

    # Check for available properties
    properties = PropertyService.get_all_properties(acting_user_id=uid, acting_role=role)
    if not properties:
        st.warning("⚠️ No property profiles registered yet. Please create a property profile before uploading documents.")
        if st.button("➕ Create Property Profile Now", type="primary"):
            st.session_state["nav_page"] = "Property Management"
            st.rerun()
        return

    # Property Selector
    prop_options = {
        f"{p.property_reference} – {p.property_name} ({p.district})": p.property_id
        for p in properties
    }

    # Preselection handling
    preselected_id = st.session_state.get("preselected_prop_id")
    default_index = 0
    if preselected_id:
        for idx, p in enumerate(properties):
            if p.property_id == preselected_id:
                default_index = idx
                break

    col_prop, col_info = st.columns([2, 1])
    with col_prop:
        selected_prop_label = st.selectbox(
            "Select Associated Property Profile *",
            options=list(prop_options.keys()),
            index=default_index,
            help="Every uploaded document must be bound to a registered property profile.",
        )
        selected_prop_id = prop_options[selected_prop_label]
        target_property = PropertyService.get_property_by_id(selected_prop_id)

    with col_info:
        if target_property:
            st.markdown(
                f"""
                <div style="background-color: #F1F5F9; padding: 12px; border-radius: 6px; font-size: 13px; border-left: 4px solid #1E3A8A;">
                    <strong>Target Property:</strong> {target_property.property_name}<br/>
                    <strong>Ref ID:</strong> <code>{target_property.property_reference}</code><br/>
                    <strong>District / Taluk:</strong> {target_property.district} / {target_property.taluk or 'N/A'}<br/>
                    <strong>Existing Documents:</strong> {len(target_property.documents)}
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("---")

    # Upload Section
    st.subheader("📁 Select Document Files")
    st.info(
        f"**Supported formats:** {', '.join(ALLOWED_EXTENSIONS).upper()} | **Max size per file:** {MAX_UPLOAD_SIZE_MB} MB. "
        "Batch uploads are supported."
    )

    uploaded_files = st.file_uploader(
        "Choose legal documents to upload",
        type=ALLOWED_EXTENSIONS,
        accept_multiple_files=True,
        key="property_document_uploader",
    )

    if not uploaded_files:
        st.markdown(
            """
            ##### 💡 Document Categorisation Guide for Tamil Nadu:
            Common documents required for complete property due diligence:
            - **Sale Deed / Parent Deed:** Chain of title showing 30-year continuous ownership.
            - **Encumbrance Certificate (EC):** Certified copy from TNREGINET showing nil encumbrance or registered transactions.
            - **Patta / Chitta:** Revenue holding document in the current vendor's name from Tamil Nadu e-Services.
            - **FMB Sketch:** Survey map with sub-division boundaries and field measurements.
            """
        )
        return

    st.markdown(f"#### 🏷️ Categorise Uploaded Files ({len(uploaded_files)} file(s) selected)")

    # Provide Batch default category with option to assign per-file
    use_batch_category = st.checkbox(
        "Apply same category to all uploaded files",
        value=len(uploaded_files) == 1,
    )

    file_categories = {}

    if use_batch_category:
        batch_cat = st.selectbox(
            "Select Category for All Files *",
            options=DOCUMENT_CATEGORIES,
            index=0,
            key="batch_cat_select",
        )
        meta = DOCUMENT_CATEGORY_DETAILS.get(batch_cat, {})
        st.caption(f"**Tamil:** {meta.get('tamil')} — *{meta.get('desc')}*")
        for f in uploaded_files:
            file_categories[f.name] = batch_cat
    else:
        st.write("Assign category for each individual file:")
        for idx, f in enumerate(uploaded_files):
            col_fname, col_fcat = st.columns([1.5, 2])
            with col_fname:
                st.write(f"📄 **{f.name}** ({format_file_size(f.size)})")
            with col_fcat:
                file_cat = st.selectbox(
                    f"Category for {f.name}",
                    options=DOCUMENT_CATEGORIES,
                    index=0,
                    key=f"file_cat_select_{idx}",
                    label_visibility="collapsed",
                )
                file_categories[f.name] = file_cat

    st.markdown("---")

    # Upload Action Button
    if st.button("🚀 Process & Store Documents", type="primary", use_container_width=True):
        doc_service = DocumentService()
        results = []
        progress_bar = st.progress(0)

        for i, file in enumerate(uploaded_files):
            category = file_categories.get(file.name, "Other Documents")
            file_bytes = file.getvalue()

            try:
                uploaded_doc = doc_service.upload_document(
                    property_id=selected_prop_id,
                    original_filename=file.name,
                    file_bytes=file_bytes,
                    document_category=category,
                    user_id=uid,
                    acting_role=role,
                )
                results.append(
                    {
                        "File": file.name,
                        "Category": category,
                        "Size": format_file_size(len(file_bytes)),
                        "Status": "✅ Success",
                        "SHA-256 Hash": f"`{uploaded_doc.sha256_hash[:16]}...`",
                        "Error": None,
                    }
                )
            except Exception as e:
                results.append(
                    {
                        "File": file.name,
                        "Category": category,
                        "Size": format_file_size(len(file_bytes)),
                        "Status": "❌ Failed",
                        "SHA-256 Hash": "N/A",
                        "Error": str(e),
                    }
                )

            progress_bar.progress((i + 1) / len(uploaded_files))

        st.success(f"Processed {len(uploaded_files)} file(s).")

        # Results Summary Table
        st.markdown("##### Upload Results Summary")
        df_results = pd.DataFrame(results)
        st.dataframe(df_results, use_container_width=True, hide_index=True)

        # Clear uploader hint
        st.info("You can view, preview, verify, and download these documents in the **Document Repository**.")
