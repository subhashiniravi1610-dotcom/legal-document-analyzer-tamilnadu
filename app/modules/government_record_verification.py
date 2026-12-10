"""
Phase 8 Streamlit Module: Government Record Verification.
Provides guided Tamil Nadu government portal verification, official PDF/extract upload,
deterministic comparison against Phases 4-6 data, evidence-backed findings, human review
& correction, and downloadable verification reports.
"""

import datetime
import json
import pandas as pd
import streamlit as st

from app.services.document_service import DocumentService
from app.services.government_verification import (
    ALL_VERIFICATION_STATUSES,
    AUTHENTICATION_NOT_CONFIRMED,
    DOCUMENT_COMPARISON_ONLY,
    OFFICIAL_SOURCE_UNAVAILABLE,
    OFFICIAL_VERIFIED_MATCH,
    OFFICIAL_VERIFIED_MISMATCH,
    PHASE8_LEGAL_SAFEGUARDS,
    UPLOADED_OFFICIAL_RECORD_MATCH,
    UPLOADED_OFFICIAL_RECORD_MISMATCH,
    VERIFICATION_PENDING,
    GovernmentVerificationService,
)
from app.services.ownership import OwnershipChainService
from app.services.property_service import PropertyService
from app.utils.helpers import safe_json_dumps


def render_government_record_verification():
    """Render the Phase 8 Government Record Verification module."""
    st.title("🏛️ Government Record Verification (Phase 8)")
    st.caption(
        "Cross-check Property Documents against Authorised Tamil Nadu Official Records "
        "(TNREGINET, TN e-Services / Tamil Nilam, Survey & Land Records, TNRERA, CMDA/DTCP)."
    )

    st.warning(
        "⚖️ **LEGAL & AUTHENTICATION SAFEGUARDS:** This module distinguishes official portal verification from "
        "uploaded-document comparison and AI inference. It NEVER certifies clear title, guarantees purchase safety, "
        "declares a document forged, treats Patta/EC as conclusive ownership proof, or claims official verification "
        "without an authorised government record."
    )

    properties = PropertyService.get_all_properties()
    if not properties:
        st.info("No properties registered yet. Create a property and upload documents first.")
        return

    # -------------------------------------------------------------------------
    # A. Property Selection
    # -------------------------------------------------------------------------
    st.markdown("### A. Property Selection & Extracted Profile (Phases 4–6)")
    prop_map = {
        f"#{p.property_id}: {p.property_name} (Survey: {p.survey_number or 'N/A'}, Dist: {p.district or 'N/A'})": p
        for p in properties
    }
    pc1, pc2 = st.columns([3, 1])
    with pc1:
        sel_prop_lbl = st.selectbox("Select Property Profile", options=list(prop_map.keys()), key="gov_prop_sel")
        sel_prop = prop_map[sel_prop_lbl]
        prop_id = sel_prop.property_id
    with pc2:
        verif_date = st.date_input("Verification Date", value=datetime.date.today(), key="gov_verif_date")

    docs = DocumentService().get_documents_by_property(prop_id)
    if not docs:
        st.info("No property documents uploaded for this property yet. Upload Sale Deed / Patta / EC in Upload Documents.")
        return

    doc_options = {f"#{d.document_id}: {d.original_filename} ({d.document_category})": d.document_id for d in docs}
    selected_doc_labels = st.multiselect(
        "Select Uploaded Documents for Verification",
        options=list(doc_options.keys()),
        default=list(doc_options.keys()),
        key=f"gov_doc_sel_{prop_id}",
    )
    selected_doc_ids = [doc_options[lbl] for lbl in selected_doc_labels]

    # Show extracted Phase 4-6 snapshot
    oa = OwnershipChainService.get_latest_analysis(prop_id)
    with st.expander("📋 Extracted Property Info & Phase 6 Ownership Chain Summary", expanded=False):
        st.markdown(
            f"**Owner Listed:** {sel_prop.owner_name} | **Survey / Subdiv:** `{sel_prop.survey_number or 'N/A'}` / "
            f"`{sel_prop.subdivision_number or 'N/A'}` | **District / Taluk / Village:** {sel_prop.district}, "
            f"{sel_prop.taluk or 'N/A'}, {sel_prop.village or 'N/A'}"
        )
        if oa:
            st.markdown(f"**Phase 6 Ownership Status:** `{oa.get('analysis_status')}` | Missing Links: {len(oa.get('missing_links', []))} | Conflicts: {len(oa.get('conflicts', []))}")
        else:
            st.caption("Phase 6 Ownership Chain Analysis not yet executed for this property.")

    # -------------------------------------------------------------------------
    # B. Verification Checklist
    # -------------------------------------------------------------------------
    st.markdown("### B. Verification Checklist")
    cats_low = {d.document_category.lower() for d in docs}
    chk_items = [
        ("Sale Deed Registration", any("sale deed" in c for c in cats_low), "TNREGINET"),
        ("Patta / Chitta / A-Register", any(k in c for c in cats_low for k in ("patta", "chitta", "a-register", "adangal")), "TN e-Services / Tamil Nilam"),
        ("Encumbrance Certificate (EC)", any("encumbrance" in c or c == "ec" for c in cats_low), "TNREGINET"),
        ("Parent Deeds", any("parent deed" in c for c in cats_low), "TNREGINET"),
        ("Survey / FMB Records", any("fmb" in c or "sketch" in c for c in cats_low), "TN Survey & Land Records"),
        ("Ownership Chain Analysis", bool(oa), "Phase 6 Ownership Agent"),
        ("Planning / Layout / TNRERA", any(k in c for c in cats_low for k in ("layout", "building", "rera")), "CMDA / DTCP / TNRERA"),
    ]
    chk_df = pd.DataFrame([
        {
            "Checklist Item": name,
            "Supplied / Available": "✅ Available" if present else "⚠️ Missing",
            "Authoritative Source": src,
        }
        for name, present, src in chk_items
    ])
    st.dataframe(chk_df, width="stretch", hide_index=True)

    # -------------------------------------------------------------------------
    # C. Verification Methods
    # -------------------------------------------------------------------------
    st.markdown("### C. Verification Methods")
    m_tab_auto, m_tab_manual, m_tab_upload, m_tab_d2d = st.tabs([
        "🔌 Direct Authorised Verification",
        "🧭 Manual Official Portal Guide",
        "📤 Upload Official Record",
        "📑 Document-to-Document Comparison",
    ])

    with m_tab_auto:
        st.info(
            "**Portal Access Investigation:** Official Tamil Nadu portals (`tnreginet.gov.in`, `eservices.tn.gov.in`) "
            "require login, mobile/email OTP, and/or CAPTCHA and do **not** offer public unauthenticated open APIs. "
            "This application strictly refuses to bypass CAPTCHA, scrape portals, or simulate official verification."
        )
        if st.button("🔎 Check Official Portal Availability & Run Baseline Check", key=f"btn_gov_auto_{prop_id}"):
            with st.spinner("Running Government Record Verification Agent..."):
                res = GovernmentVerificationService.run_verification(
                    property_id=prop_id,
                    document_ids=selected_doc_ids or None,
                )
                st.session_state[f"gov_latest_{prop_id}"] = res
                st.success(f"Completed check. Overall Status: `{res['overall_status']}`.")

    with m_tab_manual:
        st.markdown("Follow these official steps to obtain certified extracts, then upload them in **Upload Official Record**:")
        catalog = GovernmentVerificationService.get_portal_catalog()
        for key, pinfo in catalog.items():
            with st.expander(f"{pinfo['source_name']} ({pinfo['source_url']})", expanded=(key in {"TNREGINET", "TN_ESERVICES"})):
                st.markdown(f"**Official URL:** [{pinfo['source_url']}]({pinfo['source_url']})")
                st.markdown(f"**Records Covered:** {', '.join(pinfo['records_covered'])}")
                st.markdown(f"**Authentication / Access Rules:** {pinfo['auth_requirements']}")
                st.markdown(f"**Permitted Use:** {pinfo['permitted_use']}")
                st.markdown("**Guided Steps:**")
                for idx, step in enumerate(pinfo["manual_steps"], start=1):
                    st.markdown(f"{idx}. {step}")

    with m_tab_upload:
        st.markdown("Upload a downloaded official PDF or TXT extract (e.g., TNREGINET EC, e-Services Patta/Chitta/FMB, Certified Sale Deed):")
        uc1, uc2 = st.columns(2)
        with uc1:
            up_rtype = st.selectbox(
                "Official Record Type",
                options=[
                    "Encumbrance Certificate (EC)",
                    "Patta / Chitta Extract",
                    "Sale Deed (Certified Copy)",
                    "Parent Deed (Certified Copy)",
                    "FMB Sketch / A-Register",
                    "Layout / TNRERA Record",
                ],
                key=f"gov_up_type_{prop_id}",
            )
            up_url = st.text_input(
                "Official Portal Source URL (e.g., https://tnreginet.gov.in/... or https://eservices.tn.gov.in/...)",
                value="https://tnreginet.gov.in",
                key=f"gov_up_url_{prop_id}",
            )
        with uc2:
            up_sp_start = st.text_input("EC / Search Period Start (YYYY-MM-DD, if applicable)", placeholder="e.g., 2010-01-01", key=f"gov_sp_start_{prop_id}")
            up_sp_end = st.text_input("EC / Search Period End (YYYY-MM-DD, if applicable)", placeholder=str(verif_date), key=f"gov_sp_end_{prop_id}")

        up_off_file = st.file_uploader("Upload Official PDF or TXT", type=["pdf", "txt"], key=f"gov_up_file_{prop_id}")
        if up_off_file is not None and st.button("⚖️ Compare Uploaded Official Record", type="primary", key=f"btn_gov_up_{prop_id}"):
            try:
                with st.spinner("Extracting uploaded official extract and running deterministic field comparison..."):
                    res = GovernmentVerificationService.upload_and_verify_official_record(
                        property_id=prop_id,
                        record_type=up_rtype,
                        filename=up_off_file.name,
                        file_bytes=up_off_file.getvalue(),
                        source_url=up_url.strip() or None,
                        search_period_start=up_sp_start.strip() or None,
                        search_period_end=up_sp_end.strip() or None,
                    )
                    st.session_state[f"gov_latest_{prop_id}"] = res
                    st.success(f"Uploaded official record compared. Status: `{res['overall_status']}`.")
            except Exception as exc:
                st.error(f"Verification failed: {exc}")

    with m_tab_d2d:
        st.caption("Compare uploaded property documents (Sale Deed vs Patta vs EC) without claiming official portal verification.")
        if st.button("🔄 Run Document-to-Document Comparison", key=f"btn_gov_d2d_{prop_id}"):
            with st.spinner("Comparing extracted fields across uploaded documents..."):
                res = GovernmentVerificationService.run_verification(
                    property_id=prop_id,
                    document_ids=selected_doc_ids or None,
                )
                st.session_state[f"gov_latest_{prop_id}"] = res
                st.success(f"Document comparison completed (`{res['overall_status']}`).")

    # -------------------------------------------------------------------------
    # D. Results Dashboard
    # -------------------------------------------------------------------------
    persisted = GovernmentVerificationService.get_property_verifications(prop_id)
    if not persisted:
        st.info("No Phase 8 verification records persisted yet for this property. Run one of the verification methods above.")
        return

    st.markdown("---")
    st.markdown("### D. Verification Results Dashboard")

    cnt_official_verified = sum(1 for v in persisted if v["verification_status"] in {OFFICIAL_VERIFIED_MATCH, OFFICIAL_VERIFIED_MISMATCH})
    cnt_matching = sum(1 for v in persisted if v["verification_status"] in {OFFICIAL_VERIFIED_MATCH, UPLOADED_OFFICIAL_RECORD_MATCH})
    cnt_mismatch = sum(1 for v in persisted if v["verification_status"] in {OFFICIAL_VERIFIED_MISMATCH, UPLOADED_OFFICIAL_RECORD_MISMATCH})
    cnt_pending = sum(1 for v in persisted if v["verification_status"] == VERIFICATION_PENDING)
    cnt_unavail = sum(1 for v in persisted if v["verification_status"] == OFFICIAL_SOURCE_UNAVAILABLE)
    cnt_unauth = sum(1 for v in persisted if v["verification_status"] == AUTHENTICATION_NOT_CONFIRMED)

    latest_run = st.session_state.get(f"gov_latest_{prop_id}") or {}
    missing_cnt = len(latest_run.get("missing_records", []))

    d1, d2, d3, d4, d5, d6, d7 = st.columns(7)
    d1.metric("Official Verified", cnt_official_verified)
    d2.metric("Matching", cnt_matching)
    d3.metric("Discrepancies", cnt_mismatch)
    d4.metric("Pending", cnt_pending)
    d5.metric("Unavailable", cnt_unavail)
    d6.metric("Unauthenticated", cnt_unauth)
    d7.metric("Missing Records", missing_cnt)

    summary_df = pd.DataFrame([
        {
            "ID": v["verification_id"],
            "Record Type": v["record_type"],
            "Official Source": v["source_name"],
            "Official URL": v.get("source_url") or "",
            "Method": v["verification_method"],
            "Status": v["verification_status"],
            "Verification Date": v.get("verification_date") or "",
            "Search Period": f"{v.get('search_period_start') or '—'} to {v.get('search_period_end') or '—'}",
            "Ref No": v.get("official_record_reference") or "—",
            "Human Review": v["human_review_status"],
        }
        for v in persisted
    ])
    st.dataframe(
        summary_df,
        width="stretch",
        hide_index=True,
        column_config={"Official URL": st.column_config.LinkColumn("Official URL")},
    )

    # -------------------------------------------------------------------------
    # E. Findings, Evidence & Human Review
    # -------------------------------------------------------------------------
    st.markdown("### E. Evidence Details, Findings & Human Review")
    v_map = {f"#{v['verification_id']}: {v['record_type']} ({v['verification_status']})": v for v in persisted}
    sel_v_lbl = st.selectbox("Inspect Verification Record", options=list(v_map.keys()), key=f"gov_v_sel_{prop_id}")
    sel_v = v_map[sel_v_lbl]
    vid = sel_v["verification_id"]

    st.caption(
        f"**Limitations:** {sel_v.get('limitations') or 'Standard due diligence limitations apply.'}"
    )

    ev_items = sel_v.get("evidence_items", [])
    if ev_items:
        ev_df = pd.DataFrame([
            {
                "Field": e.get("field_name"),
                "Document ID": e.get("source_document_id"),
                "Page": e.get("page_number"),
                "Original Document Value": e.get("document_value"),
                "Official / Comparison Value": e.get("government_record_value"),
                "Comparison Result": e.get("comparison_result"),
                "Source Evidence": e.get("evidence_text"),
            }
            for e in ev_items
        ])
        st.dataframe(ev_df, width="stretch", hide_index=True)
    else:
        st.caption("No field-level comparison rows attached to this verification item.")

    if sel_v.get("findings"):
        st.markdown("**Identified Findings / Discrepancies / Portal Guidance:**")
        for f in sel_v["findings"]:
            st.info(f"**[{f.get('type', f.get('comparison_result', 'FINDING'))}]** {f.get('description') or f.get('details')}")

    with st.expander("⚖️ Human Review & Correction", expanded=False):
        r_stat = st.selectbox(
            "Human Reviewer Status",
            options=["HUMAN_REVIEW_REQUIRED", "REVIEWED_BY_COUNSEL", "CORRECTED_BY_COUNSEL", "DISPUTED_FLAGGED"],
            key=f"gov_hr_stat_{vid}",
        )
        r_corr_stat = st.selectbox(
            "Override Verification Status (Optional)",
            options=[""] + list(ALL_VERIFICATION_STATUSES),
            key=f"gov_hr_corr_{vid}",
        )
        r_name = st.text_input("Reviewer Name *", value=sel_v.get("reviewer_name") or "", key=f"gov_hr_name_{vid}")
        r_comm = st.text_area("Reviewer Comments", value=sel_v.get("reviewer_comments") or "", key=f"gov_hr_comm_{vid}")
        if st.button("💾 Save Verification Review", key=f"btn_gov_hr_{vid}"):
            try:
                GovernmentVerificationService.update_human_review(
                    verification_id=vid,
                    review_status=r_stat,
                    reviewer_name=r_name,
                    comments=r_comm,
                    corrected_verification_status=r_corr_stat or None,
                )
                st.success("Verification review saved.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not save review: {exc}")

    # -------------------------------------------------------------------------
    # F. Final Report
    # -------------------------------------------------------------------------
    st.markdown("### F. Final Verification Report")
    export_payload = GovernmentVerificationService.build_export_payload(prop_id)
    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            "⬇️ Download Verification Report (Markdown)",
            data=export_payload["report_markdown"],
            file_name=f"property_{prop_id}_gov_verification_report.md",
            mime="text/markdown",
            key=f"dl_gov_md_{prop_id}",
        )
    with dl2:
        st.download_button(
            "⬇️ Download Verification Report (JSON)",
            data=safe_json_dumps(export_payload, indent=2, ensure_ascii=False),
            file_name=f"property_{prop_id}_gov_verification_report.json",
            mime="application/json",
            key=f"dl_gov_json_{prop_id}",
        )
    with st.expander("📄 Preview Full Verification Report", expanded=False):
        st.markdown(export_payload["report_markdown"])
