"""Document Repository Module.
Enables document browsing, filtering, PDF/Image preview, original file download,
SHA-256 cryptographic integrity verification, and safe deletion.
"""

import io
import streamlit as st
import pandas as pd
from PIL import Image
import pymupdf

from app.services.document_service import DocumentService
from app.services.property_service import PropertyService
from app.services.file_storage import FileStorageService
from app.utils.constants import DOCUMENT_CATEGORIES
from app.utils.helpers import format_file_size, format_timestamp


def render_document_repository():
    """Render the Document Repository interface."""
    st.title("📁 Document Repository")
    st.caption("Secure archive of uploaded Tamil Nadu property deeds, encumbrance certificates, and revenue sketches.")

    auth_user = st.session_state.get("auth_user") or {}
    uid = auth_user.get("user_id")
    role = auth_user.get("role")

    doc_service = DocumentService()
    storage_service = FileStorageService()

    # Filters Bar
    col_search, col_prop, col_cat = st.columns([1.5, 1.5, 1.2])

    with col_search:
        search_kw = st.text_input("🔍 Search Filename", placeholder="Search document name...", key="repo_search")

    with col_prop:
        properties = PropertyService.get_all_properties(acting_user_id=uid, acting_role=role)
        prop_choices = {"All Properties": None}
        for p in properties:
            prop_choices[f"{p.property_reference} – {p.property_name}"] = p.property_id
        selected_prop_label = st.selectbox("Filter by Property", options=list(prop_choices.keys()), key="repo_prop")
        filter_prop_id = prop_choices[selected_prop_label]

    with col_cat:
        cat_choices = ["All Categories"] + DOCUMENT_CATEGORIES
        selected_cat = st.selectbox("Filter by Category", options=cat_choices, key="repo_cat")
        filter_cat = selected_cat if selected_cat != "All Categories" else None

    # Fetch filtered documents
    documents = doc_service.get_all_documents(
        category=filter_cat,
        property_id=filter_prop_id,
        search=search_kw,
        acting_user_id=uid,
        acting_role=role,
    )

    if not documents:
        st.info("No documents found in the repository matching the current filter criteria.")
        return

    st.write(f"Displaying **{len(documents)}** document(s):")

    # Document Overview Table
    doc_table_rows = []
    for d in documents:
        doc_table_rows.append(
            {
                "ID": d.document_id,
                "Filename": d.original_filename,
                "Category": d.document_category,
                "File Type": d.file_type.upper(),
                "File Size": format_file_size(d.file_size),
                "Property Ref": d.property.property_reference if d.property else "N/A",
                "Uploaded Date": format_timestamp(d.uploaded_at),
                "SHA-256 (Partial)": d.sha256_hash[:16] + "...",
            }
        )

    df_docs = pd.DataFrame(doc_table_rows)
    st.dataframe(
        df_docs,
        column_config={
            "ID": st.column_config.NumberColumn("ID", width="small"),
            "Filename": st.column_config.TextColumn("Original File", width="large"),
            "Category": st.column_config.TextColumn("Legal Category", width="medium"),
            "File Type": st.column_config.TextColumn("Format", width="small"),
            "File Size": st.column_config.TextColumn("Size", width="small"),
            "Property Ref": st.column_config.TextColumn("Property ID", width="medium"),
            "Uploaded Date": st.column_config.TextColumn("Uploaded", width="medium"),
            "SHA-256 (Partial)": st.column_config.TextColumn("Hash Checksum", width="medium"),
        },
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("---")
    st.subheader("🛠️ Document Actions & Cryptographic Integrity")

    # Document Selection for Actions
    doc_options = {
        f"ID {d.document_id}: {d.original_filename} [{d.document_category}] – {d.property.property_reference if d.property else ''}": d.document_id
        for d in documents
    }
    selected_doc_label = st.selectbox(
        "Select Document to Preview, Verify, Download, or Delete:",
        options=list(doc_options.keys()),
        key="repo_doc_select",
    )
    selected_doc_id = doc_options[selected_doc_label]
    target_doc = doc_service.get_document_by_id(selected_doc_id)

    if not target_doc:
        st.error("Selected document could not be loaded.")
        return

    # Tabs for Document Operations
    tab_inspect, tab_verify, tab_delete = st.tabs(
        ["👁️ Document Preview & Download", "🔒 Cryptographic SHA-256 Integrity", "🗑️ Delete Document"]
    )

    # -------------------------------------------------------------------------
    # TAB 1: PREVIEW & DOWNLOAD
    # -------------------------------------------------------------------------
    with tab_inspect:
        col_meta, col_download = st.columns([2, 1])
        with col_meta:
            st.markdown(f"**Filename:** `{target_doc.original_filename}`")
            st.markdown(f"**Document Category:** `{target_doc.document_category}`")
            st.markdown(f"**Attached Property:** `{target_doc.property.property_reference if target_doc.property else 'N/A'}`")
            st.markdown(f"**Storage Path:** `{target_doc.storage_path}`")
            st.markdown(f"**Full SHA-256 Hash:**")
            st.code(target_doc.sha256_hash, language="text")

        # Load file bytes via authorized RBAC download helper
        try:
            file_bytes = doc_service.get_document_file_bytes(
                target_doc.document_id, acting_user_id=uid, acting_role=role
            )
            file_available = True
        except Exception as e:
            st.error(f"Error accessing file on disk: {e}")
            file_bytes = b""
            file_available = False

        with col_download:
            if file_available:
                st.download_button(
                    label="⬇️ Download Original Document",
                    data=file_bytes,
                    file_name=target_doc.original_filename,
                    mime="application/pdf" if target_doc.file_type == "pdf" else f"image/{target_doc.file_type}",
                    type="primary",
                    use_container_width=True,
                )
                st.caption("Guaranteed exact, unaltered original document bytes.")

        st.markdown("#### Document Preview")
        if file_available:
            if target_doc.file_type == "pdf":
                try:
                    pdf_doc = pymupdf.open(stream=file_bytes, filetype="pdf")
                    total_pages = len(pdf_doc)
                    st.write(f"PDF Document containing **{total_pages}** page(s):")

                    page_num = 0
                    if total_pages > 1:
                        page_num = st.number_input(
                            "Page Navigator",
                            min_value=1,
                            max_value=total_pages,
                            value=1,
                            step=1,
                        ) - 1

                    page = pdf_doc.load_page(page_num)
                    pix = page.get_pixmap(dpi=150)
                    img_bytes = pix.tobytes("png")
                    st.image(
                        img_bytes,
                        caption=f"Page {page_num + 1} of {total_pages} — {target_doc.original_filename}",
                        use_container_width=True,
                    )
                    pdf_doc.close()
                except Exception as e:
                    st.error(f"Error rendering PDF preview with PyMuPDF: {e}")

            elif target_doc.file_type in ("jpg", "jpeg", "png"):
                try:
                    image = Image.open(io.BytesIO(file_bytes))
                    st.image(
                        image,
                        caption=f"{target_doc.original_filename} ({image.width}x{image.height} px)",
                        use_container_width=True,
                    )
                except Exception as e:
                    st.error(f"Error rendering image preview: {e}")
            else:
                st.info("Preview not supported for this file type.")

    # -------------------------------------------------------------------------
    # TAB 2: CRYPTOGRAPHIC SHA-256 INTEGRITY VERIFICATION
    # -------------------------------------------------------------------------
    with tab_verify:
        st.markdown("#### SHA-256 Tamper & Integrity Verification")
        st.write(
            """
            This operation recalculates the cryptographic SHA-256 checksum directly from the physical storage disk
            and matches it byte-for-byte against the immutable hash recorded in the database at the instant of upload.
            """
        )

        st.markdown(f"**Database Registered Hash:** `{target_doc.sha256_hash}`")

        if st.button("🔐 Verify File Integrity Now", type="primary", key="btn_run_integrity"):
            with st.spinner("Calculating cryptographic SHA-256 checksum from disk..."):
                res = doc_service.verify_document_integrity(target_doc.document_id)

                if res.get("is_valid"):
                    st.success(
                        f"✅ **INTEGRITY VERIFIED (VALID):**\n\n"
                        f"- Computed Hash: `{res.get('computed_hash')}`\n"
                        f"- Expected Hash: `{res.get('expected_hash')}`\n\n"
                        f"The file on disk has NOT been altered, corrupted, or tampered with since upload."
                    )
                else:
                    st.error(
                        f"❌ **INTEGRITY CHECK FAILED ({res.get('status')}):**\n\n"
                        f"{res.get('message')}\n\n"
                        f"- Stored Hash: `{res.get('expected_hash')}`\n"
                        f"- Computed Hash: `{res.get('computed_hash')}`"
                    )

    # -------------------------------------------------------------------------
    # TAB 3: DELETE DOCUMENT
    # -------------------------------------------------------------------------
    with tab_delete:
        st.error("⚠️ Danger Zone: Permanent Document Deletion")
        st.write(
            f"You are about to delete document **'{target_doc.original_filename}'** "
            f"from property **'{target_doc.property.property_reference if target_doc.property else ''}'**."
        )

        confirm_del = st.checkbox(
            f"I confirm that I want to permanently delete '{target_doc.original_filename}' from physical storage and database.",
            key=f"del_confirm_doc_{target_doc.document_id}",
        )

        if st.button("🗑️ Permanently Delete Document", type="primary", disabled=not confirm_del):
            try:
                success = doc_service.delete_document(
                    target_doc.document_id, user_id=uid, acting_role=role
                )
                if success:
                    st.success(f"Document '{target_doc.original_filename}' has been permanently deleted.")
                    st.rerun()
                else:
                    st.error("Failed to delete document.")
            except Exception as e:
                st.error(f"Error during deletion: {e}")
