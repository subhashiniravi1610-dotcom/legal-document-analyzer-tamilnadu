"""Property Profile Management Module.
Captures and manages detailed property records for Tamil Nadu revenue and registration jurisdictions.
"""

import streamlit as st
import pandas as pd
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.utils.constants import TAMIL_NADU_DISTRICTS, EXTENT_UNITS, PROPERTY_TYPES
from app.utils.helpers import generate_property_reference, format_timestamp


def render_property_management():
    """Render the Property Management module UI."""
    st.title("🏛️ Property Profile Management")
    st.caption("Register and manage Tamil Nadu property profiles with revenue jurisdiction details.")

    # Determine default tab or state
    current_action = st.session_state.get("prop_action", "Browse")

    tab1, tab2 = st.tabs(["📋 Registered Properties", "➕ Register New Property"])

    # -------------------------------------------------------------------------
    # TAB 1: BROWSE, VIEW, EDIT & DELETE PROPERTIES
    # -------------------------------------------------------------------------
    with tab1:
        render_property_browser()

    # -------------------------------------------------------------------------
    # TAB 2: REGISTER NEW PROPERTY
    # -------------------------------------------------------------------------
    with tab2:
        render_create_property_form()


def render_property_browser():
    """Render searchable property table with detail inspection, edit and deletion."""
    col_search, col_dist = st.columns([2, 1])
    with col_search:
        search_query = st.text_input(
            "🔍 Search Properties",
            placeholder="Search by name, reference ID, survey number, owner...",
            key="prop_search_input",
        )
    with col_dist:
        selected_dist = st.selectbox(
            "Filter by District",
            options=["All"] + TAMIL_NADU_DISTRICTS,
            key="prop_dist_filter",
        )

    auth_user = st.session_state.get("auth_user") or {}
    uid = auth_user.get("user_id")
    role = auth_user.get("role")

    properties = PropertyService.get_all_properties(
        search=search_query,
        district=selected_dist if selected_dist != "All" else None,
        acting_user_id=uid,
        acting_role=role,
    )

    if not properties:
        st.info("No property profiles found matching the current criteria.")
        return

    st.write(f"Showing **{len(properties)}** property profiles:")

    # Summary table
    table_data = []
    for p in properties:
        table_data.append(
            {
                "ID": p.property_id,
                "Reference ID": p.property_reference,
                "Property Name": p.property_name,
                "District": p.district,
                "Taluk / Village": f"{p.taluk or '-'} / {p.village or '-'}",
                "Survey / Sub-div": f"{p.survey_number} / {p.subdivision_number or '-'}",
                "Extent": f"{p.extent or '-'} {p.extent_unit or ''}".strip(),
                "Owner": p.owner_name,
                "Documents": len(p.documents),
                "Created At": format_timestamp(p.created_at),
            }
        )

    df_props = pd.DataFrame(table_data)
    st.dataframe(
        df_props,
        column_config={
            "ID": st.column_config.NumberColumn("ID", width="small"),
            "Reference ID": st.column_config.TextColumn("Reference ID", width="medium"),
            "Property Name": st.column_config.TextColumn("Property Title", width="medium"),
            "District": st.column_config.TextColumn("District", width="small"),
            "Taluk / Village": st.column_config.TextColumn("Taluk / Village", width="medium"),
            "Survey / Sub-div": st.column_config.TextColumn("Survey No", width="small"),
            "Extent": st.column_config.TextColumn("Extent", width="small"),
            "Owner": st.column_config.TextColumn("Owner Name", width="medium"),
            "Documents": st.column_config.NumberColumn("Docs", format="%d"),
            "Created At": st.column_config.TextColumn("Date Added", width="small"),
        },
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("---")
    st.subheader("🔎 Property Profile Operations")

    # Property Selector for detail / edit / delete
    prop_options = {f"{p.property_reference} – {p.property_name} ({p.district})": p.property_id for p in properties}
    selected_label = st.selectbox(
        "Select Property to View / Edit / Delete:",
        options=list(prop_options.keys()),
        key="selected_property_dropdown",
    )

    selected_prop_id = prop_options[selected_label]
    prop = PropertyService.get_property_by_id(selected_prop_id, acting_user_id=uid, acting_role=role)

    if not prop:
        st.warning("Selected property not found.")
        return

    # Action tabs for selected property
    sub_view, sub_edit, sub_delete = st.tabs(["👁️ View Profile Details", "✏️ Edit Profile", "🗑️ Delete Property"])

    # 1. VIEW PROFILE DETAILS
    with sub_view:
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown(f"**Reference ID:** `{prop.property_reference}`")
            st.markdown(f"**Property Name:** {prop.property_name}")
            st.markdown(f"**Property Type:** {prop.property_type or 'Not specified'}")
            st.markdown(f"**Owner Name:** {prop.owner_name}")
        with c2:
            st.markdown(f"**District:** {prop.district}")
            st.markdown(f"**Taluk:** {prop.taluk or 'N/A'}")
            st.markdown(f"**Village:** {prop.village or 'N/A'}")
            st.markdown(f"**Address:** {prop.address or 'N/A'}")
        with c3:
            st.markdown(f"**Survey Number:** `{prop.survey_number}`")
            st.markdown(f"**Subdivision Number:** `{prop.subdivision_number or 'N/A'}`")
            st.markdown(f"**Patta Number:** `{prop.patta_number or 'N/A'}`")
            st.markdown(f"**Extent:** {prop.extent or 'N/A'} {prop.extent_unit or ''}")

        if prop.remarks:
            st.info(f"**Additional Remarks:** {prop.remarks}")

        # Associated documents summary
        st.markdown(f"#### 📄 Associated Documents ({len(prop.documents)})")
        if prop.documents:
            doc_rows = []
            for d in prop.documents:
                doc_rows.append(
                    {
                        "Category": d.document_category,
                        "Filename": d.original_filename,
                        "Uploaded At": format_timestamp(d.uploaded_at),
                        "Status": d.upload_status,
                        "SHA-256": d.sha256_hash[:16] + "...",
                    }
                )
            st.dataframe(pd.DataFrame(doc_rows), use_container_width=True, hide_index=True)
        else:
            st.warning("No documents linked to this property yet.")
            if st.button("📤 Upload Documents for This Property", key="btn_upload_for_prop"):
                st.session_state["nav_page"] = "Upload Documents"
                st.session_state["preselected_prop_id"] = prop.property_id
                st.rerun()

    # 2. EDIT PROFILE
    with sub_edit:
        st.markdown("#### Modify Property Details")
        with st.form(key=f"edit_property_form_{prop.property_id}"):
            e_name = st.text_input("Property Name / Title *", value=prop.property_name)
            e_addr = st.text_area("Address", value=prop.address or "", height=80)

            ec1, ec2, ec3 = st.columns(3)
            with ec1:
                e_dist = st.selectbox(
                    "District *",
                    options=TAMIL_NADU_DISTRICTS,
                    index=TAMIL_NADU_DISTRICTS.index(prop.district) if prop.district in TAMIL_NADU_DISTRICTS else 0,
                )
                e_type = st.selectbox(
                    "Property Type",
                    options=PROPERTY_TYPES,
                    index=PROPERTY_TYPES.index(prop.property_type) if prop.property_type in PROPERTY_TYPES else 0,
                )
            with ec2:
                e_taluk = st.text_input("Taluk", value=prop.taluk or "")
                e_surv = st.text_input("Survey Number *", value=prop.survey_number)
                e_extent = st.text_input(
                    "Extent (Number)",
                    value=str(prop.extent) if prop.extent is not None else "",
                )
            with ec3:
                e_vill = st.text_input("Village", value=prop.village or "")
                e_subdiv = st.text_input("Subdivision Number", value=prop.subdivision_number or "")
                e_unit = st.selectbox(
                    "Extent Unit",
                    options=EXTENT_UNITS,
                    index=EXTENT_UNITS.index(prop.extent_unit) if prop.extent_unit in EXTENT_UNITS else 0,
                )

            e_owner = st.text_input("Owner Name (as per title deeds) *", value=prop.owner_name)
            e_patta = st.text_input("Patta Number (if issued)", value=prop.patta_number or "")
            e_remarks = st.text_area("Additional Legal Remarks", value=prop.remarks or "", height=70)

            submit_edit = st.form_submit_button("💾 Save Property Updates", type="primary")

            if submit_edit:
                update_payload = {
                    "property_name": e_name,
                    "address": e_addr,
                    "district": e_dist,
                    "taluk": e_taluk,
                    "village": e_vill,
                    "survey_number": e_surv,
                    "subdivision_number": e_subdiv,
                    "patta_number": e_patta,
                    "extent": e_extent,
                    "extent_unit": e_unit,
                    "property_type": e_type,
                    "owner_name": e_owner,
                    "remarks": e_remarks,
                }
                try:
                    updated = PropertyService.update_property(
                        prop.property_id, update_payload, user_id=uid, acting_role=role
                    )
                    st.success(f"Property '{updated.property_name}' updated successfully!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error updating property: {e}")

    # 3. DELETE PROPERTY
    with sub_delete:
        st.error("⚠️ Caution: Deleting a property profile is permanent!")
        st.write(
            f"Deleting **'{prop.property_name}'** (`{prop.property_reference}`) will also permanently delete **{len(prop.documents)} associated document(s)** from disk and database."
        )

        confirm_checkbox = st.checkbox(
            f"I confirm that I want to permanently delete property '{prop.property_name}' and all its uploaded files.",
            key=f"delete_confirm_{prop.property_id}",
        )

        if st.button("🗑️ Permanently Delete Property Profile", type="primary", disabled=not confirm_checkbox):
            try:
                success = PropertyService.delete_property(
                    prop.property_id, user_id=uid, acting_role=role
                )
                if success:
                    st.success(f"Property '{prop.property_name}' deleted successfully.")
                    st.rerun()
                else:
                    st.error("Failed to delete property. Property might not exist.")
            except Exception as e:
                st.error(f"Error during property deletion: {e}")


def render_create_property_form():
    """Render creation form to register a new property profile."""
    st.subheader("➕ Register New Tamil Nadu Property Profile")
    st.markdown("Enter the registration and revenue jurisdiction identifiers for the property profile.")

    # Generate preview reference
    preview_ref = generate_property_reference("TN")

    with st.form(key="create_property_form"):
        col_ref, col_name = st.columns([1, 2])
        with col_ref:
            st.text_input(
                "Property Reference ID (Auto-Generated)",
                value=preview_ref,
                disabled=True,
                help="Unique system tracking code for this property profile.",
            )
        with col_name:
            property_name = st.text_input(
                "Property Name / Description *",
                placeholder="e.g. Adyar Residuary Land Parcel - Survey 102/2",
                help="A meaningful title to easily identify this property in the dashboard.",
            )

        address = st.text_area(
            "Full Property Address",
            placeholder="Door No, Street name, Locality, Postal Pincode...",
            height=70,
        )

        st.markdown("##### 📍 Tamil Nadu Revenue & Survey Jurisdiction")
        c1, c2, c3 = st.columns(3)
        with c1:
            district = st.selectbox(
                "District *",
                options=TAMIL_NADU_DISTRICTS,
                index=TAMIL_NADU_DISTRICTS.index("Chennai"),
            )
            property_type = st.selectbox(
                "Property Type",
                options=PROPERTY_TYPES,
                index=0,
            )

        with c2:
            taluk = st.text_input("Taluk (வட்டம்)", placeholder="e.g. Velachery / Mylapore")
            survey_number = st.text_input(
                "Survey Number (புல எண்) *",
                placeholder="e.g. 142 or 89",
                help="Revenue survey number from Patta or Village Map",
            )
            extent = st.text_input(
                "Property Extent (Numeric)",
                placeholder="e.g. 2400 or 1.5",
            )

        with c3:
            village = st.text_input("Village (கிராமம்)", placeholder="e.g. Thiruvanmiyur")
            subdivision_number = st.text_input(
                "Subdivision Number (உட்பிரிவு எண்)",
                placeholder="e.g. 1A or 2B/1",
            )
            extent_unit = st.selectbox(
                "Extent Unit",
                options=EXTENT_UNITS,
                index=0,
            )

        st.markdown("##### 👤 Ownership & Additional Particulars")
        col_owner, col_patta = st.columns(2)
        with col_owner:
            owner_name = st.text_input(
                "Owner Name (as per registered title deed) *",
                placeholder="e.g. K. Sundararaman",
            )
        with col_patta:
            patta_number = st.text_input(
                "Patta Number (if already issued)",
                placeholder="e.g. Patta No. 4518",
            )

        remarks = st.text_area(
            "Additional Legal / Due Diligence Remarks",
            placeholder="Notes regarding guideline value, title history, parent document availability, or special covenants...",
            height=70,
        )

        submit_btn = st.form_submit_button("🏛️ Create Property Profile", type="primary")

        if submit_btn:
            payload = {
                "property_reference": preview_ref,
                "property_name": property_name,
                "address": address,
                "district": district,
                "taluk": taluk,
                "village": village,
                "survey_number": survey_number,
                "subdivision_number": subdivision_number,
                "patta_number": patta_number,
                "extent": extent,
                "extent_unit": extent_unit,
                "property_type": property_type,
                "owner_name": owner_name,
                "remarks": remarks,
            }

            try:
                auth_user = st.session_state.get("auth_user") or {}
                created = PropertyService.create_property(
                    payload, user_id=auth_user.get("user_id")
                )
                st.success(
                    f"✅ Property Profile successfully registered! Reference ID: **{created.property_reference}**"
                )
                st.info("You can now proceed to the **Upload Documents** section to attach deeds and certificates.")
            except Exception as e:
                st.error(f"❌ Error registering property: {str(e)}")
