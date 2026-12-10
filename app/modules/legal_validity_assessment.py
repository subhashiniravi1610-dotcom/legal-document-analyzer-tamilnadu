"""
Property Legal Validity & Document Authenticity Assessment UI Module.
Helps property buyers understand whether supplied land documents are consistent,
complete, supported by ownership chain records, or raise potential legal risks /
authenticity concerns — while strictly distinguishing AI analysis, human counsel
review, and independent official SRO/revenue verification.
"""

import json
import pandas as pd
import streamlit as st

from app.services.assessment import (
    ASSESSMENT_SAFEGUARDS,
    CATEGORY_DOCUMENTS_CONSISTENT,
    CATEGORY_DOCUMENTATION_INCOMPLETE,
    CATEGORY_OFFICIAL_VERIFICATION_PENDING,
    CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN,
    CATEGORY_POTENTIAL_LEGAL_RISK,
    CATEGORY_UNABLE_TO_ASSESS,
    PropertyAssessmentService,
)
from app.services.property_service import PropertyService
from app.utils.helpers import safe_json_dumps


_CATEGORY_BADGE_MAP = {
    CATEGORY_DOCUMENTS_CONSISTENT: ("🟢", "#ECFDF5", "#065F46"),
    CATEGORY_DOCUMENTATION_INCOMPLETE: ("🟡", "#FFFBEB", "#92400E"),
    CATEGORY_POTENTIAL_LEGAL_RISK: ("🔴", "#FEF2F2", "#991B1B"),
    CATEGORY_POTENTIAL_AUTHENTICITY_CONCERN: ("🚨", "#FFF1F2", "#9F1239"),
    CATEGORY_OFFICIAL_VERIFICATION_PENDING: ("🏛️", "#EFF6FF", "#1E40AF"),
    CATEGORY_UNABLE_TO_ASSESS: ("⚪", "#F8FAFC", "#334155"),
}


def render_legal_validity_assessment():
    """Render the Property Legal Validity & Document Authenticity Assessment Agent page."""
    st.title("⚖️ Property Legal Validity & Document Authenticity Assessment")
    st.caption(
        "LangGraph Due Diligence & Document Authenticity Agent — Integrates Phases 1–7 "
        "(OCR, Extractions, Ownership Chain, and Verified-Only Law Citations)."
    )

    st.warning(
        "🛡️ **NON-NEGOTIABLE LEGAL SAFEGUARDS:** This AI assessment is a preliminary due diligence aid ONLY. "
        "It NEVER certifies clear or marketable title, NEVER guarantees a property is safe to purchase, "
        "NEVER declares a document forged conclusively, NEVER treats Patta or EC as conclusive proof of title, "
        "and NEVER claims registration was officially verified unless an authorised official verification record exists."
    )

    properties = PropertyService.get_all_properties()
    if not properties:
        st.info("No properties registered yet. Create a property and upload documents first in Property Management / Upload Documents.")
        return

    prop_map = {
        f"#{p.property_id}: {p.property_name} (Survey: {p.survey_number or 'N/A'})": p.property_id
        for p in properties
    }
    c1, c2 = st.columns([3, 1])
    with c1:
        sel_prop_lbl = st.selectbox("Select Property for Assessment", options=list(prop_map.keys()), key="lva_prop_sel")
        prop_id = prop_map[sel_prop_lbl]
    with c2:
        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
        run_btn = st.button("⚖️ Run Validity & Authenticity Assessment", type="primary", key="btn_run_lva")

    if run_btn:
        with st.spinner("Inspecting uploaded documents, cross-checking ownership chain, and generating assessment report..."):
            res = PropertyAssessmentService.run_assessment(prop_id)
            st.session_state[f"lva_latest_{prop_id}"] = res
            st.success(f"Assessment #{res['assessment_id']} completed ({res['primary_category']}).")

    latest = st.session_state.get(f"lva_latest_{prop_id}") or PropertyAssessmentService.get_latest_assessment(prop_id)
    if not latest:
        st.info("Click **Run Validity & Authenticity Assessment** to evaluate uploaded documents for this property.")
        return

    # Header Metrics & Assessment Category Badges
    primary = latest["primary_category"]
    icon, bg, fg = _CATEGORY_BADGE_MAP.get(primary, ("⚖️", "#F8FAFC", "#0F172A"))
    st.markdown(
        f"""
        <div style="background-color:{bg}; border:1px solid {fg}33; border-left:6px solid {fg}; padding:16px; border-radius:8px; margin:12px 0;">
            <div style="font-size:12px; font-weight:700; color:{fg}; text-transform:uppercase; letter-spacing:0.6px;">Primary Assessment Category (AI Preliminary — Pending Counsel Review)</div>
            <div style="font-size:22px; font-weight:800; color:{fg}; margin-top:4px;">{icon} {primary}</div>
            <div style="font-size:13px; color:#334155; margin-top:6px;">
                <strong>All Applicable Categories:</strong> {" | ".join(latest.get("assessment_categories", []))}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Supplied Documents", len(latest.get("inventory", [])))
    m2.metric("Evidence Findings", len(latest.get("findings", [])))
    m3.metric("Missing Records", len(latest.get("missing_documents", [])))
    m4.metric("Official Verification", "Verified" if latest.get("registration_verification_status", "").startswith("OFFICIALLY VERIFIED") else "Pending")
    m5.metric("Human Counsel Review", "Reviewed" if latest.get("human_review_status") == "REVIEWED_BY_COUNSEL" else "Pending")

    t_sum, t_find, t_auth, t_rep, t_rev = st.tabs([
        "📋 Summary & Next Steps",
        "🔍 Evidence-Based Findings",
        "🛡️ Authenticity & Official Verification",
        "📄 Final Assessment Report",
        "⚖️ Human Counsel Review",
    ])

    rep = latest.get("report_json") or {}

    with t_sum:
        st.markdown("#### Buyer-Friendly Risk Summary")
        st.info(rep.get("9_risk_summary", ""))

        sc1, sc2 = st.columns(2)
        with sc1:
            st.markdown("##### Cross-Document Consistency Checks")
            cons = latest.get("consistency_results", [])
            if cons:
                st.dataframe(pd.DataFrame(cons), width="stretch", hide_index=True)
            else:
                st.caption("No consistency checks recorded.")
        with sc2:
            st.markdown("##### Missing Legal Documents")
            mdocs = latest.get("missing_documents", [])
            if mdocs:
                for m in mdocs:
                    st.warning(f"• {m}")
            else:
                st.success("No missing documents detected in the baseline checklist.")

        st.markdown("##### Recommended Next Steps for Property Lawyer / Registration Authority")
        for step in rep.get("10_recommended_next_steps", []):
            st.markdown(f"- {step}")

        with st.expander("🛡️ View Full Legal Safeguards", expanded=False):
            for sg in latest.get("legal_safeguards") or ASSESSMENT_SAFEGUARDS:
                st.markdown(f"- {sg}")

    with t_find:
        st.markdown("#### 🔍 Evidence-Based Findings (9 Required Attributes)")
        findings = latest.get("findings", [])
        if not findings:
            st.success("No discrepancies, missing records, or authenticity concerns flagged.")
        else:
            f_df = pd.DataFrame([
                {
                    "Finding": f.get("finding"),
                    "Risk Category": f.get("risk_category"),
                    "Document Name": f.get("document_name"),
                    "Page": str(f.get("page_number")),
                    "Extracted Details": f.get("extracted_details"),
                    "Conflicting Document / Record": f.get("conflicting_record"),
                    "Applicable Verified Legal Provision": f.get("verified_legal_provision"),
                    "Reason for Concern": f.get("reason_for_concern"),
                    "Verification Required": f.get("verification_required"),
                    "Human Review Status": f.get("human_review_status"),
                }
                for f in findings
            ])
            st.dataframe(f_df, width="stretch", hide_index=True)

    with t_auth:
        st.markdown("#### 🛡️ Document Inventory & Registration Snapshot")
        inv = latest.get("inventory", [])
        if inv:
            inv_df = pd.DataFrame([
                {
                    "Document": i["document_name"],
                    "Category": i["document_category"],
                    "Pages": i["page_count"],
                    "Doc No": i.get("document_number") or "—",
                    "Year": i.get("registration_year") or "—",
                    "SRO": i.get("registration_office") or "—",
                    "Exec Date": i.get("execution_date") or "—",
                    "Reg Date": i.get("registration_date") or "—",
                    "Survey No": i.get("survey_number") or "—",
                    "Extent": i.get("extent") or "—",
                    "File Integrity": i.get("file_integrity"),
                    "Official Verification": i.get("registration_verification_status"),
                }
                for i in inv
            ])
            st.dataframe(inv_df, width="stretch", hide_index=True)

            st.markdown("---")
            st.markdown("##### 🏛️ Record Independent Official Verification (TNREGINET / Tamil Nilam)")
            st.caption(
                "AI never marks a registration as officially verified automatically. "
                "Record a verification ONLY after checking an authorised official Government source."
            )
            doc_opts = {f"#{i['document_id']}: {i['document_name']} ({i['document_category']})": i["document_id"] for i in inv}
            ov1, ov2 = st.columns(2)
            with ov1:
                ov_doc_lbl = st.selectbox("Select Document", options=list(doc_opts.keys()), key=f"ov_doc_{prop_id}")
                ov_src = st.text_input("Authorised Official Source", placeholder="e.g., TNREGINET Certified Copy / Tamil Nilam", key=f"ov_src_{prop_id}")
                ov_ref = st.text_input("Official Reference / Challan / EC No.", placeholder="e.g., EC/Selaiyur/2026/1234", key=f"ov_ref_{prop_id}")
            with ov2:
                ov_stat = st.selectbox(
                    "Official Verification Result",
                    options=["OFFICIAL VERIFICATION PENDING", "OFFICIAL_VERIFIED", "OFFICIAL_MISMATCH"],
                    key=f"ov_stat_{prop_id}",
                )
                ov_by = st.text_input("Verified By (Counsel / Officer)", placeholder="e.g., Adv. R. Karthik", key=f"ov_by_{prop_id}")
                ov_notes = st.text_input("Verification Notes", placeholder="Details observed on official portal...", key=f"ov_notes_{prop_id}")

            if st.button("💾 Save Official Verification Record", key=f"btn_ov_{prop_id}"):
                try:
                    PropertyAssessmentService.record_official_verification(
                        property_id=prop_id,
                        document_id=doc_opts[ov_doc_lbl],
                        official_source_name=ov_src,
                        official_reference_number=ov_ref,
                        verification_status=ov_stat,
                        verified_by=ov_by,
                        notes=ov_notes,
                    )
                    st.success("Official verification record saved. Re-run assessment to refresh the report.")
                except Exception as exc:
                    st.error(f"Could not save verification: {exc}")

    with t_rep:
        st.markdown("#### 📄 Final Property Assessment Report (10 Sections)")
        dc1, dc2 = st.columns(2)
        with dc1:
            st.download_button(
                "⬇️ Download Report (Markdown)",
                data=latest.get("report_markdown", ""),
                file_name=f"property_{prop_id}_assessment_report.md",
                mime="text/markdown",
                key=f"dl_md_{prop_id}",
            )
        with dc2:
            st.download_button(
                "⬇️ Download Report (JSON)",
                data=safe_json_dumps(rep, indent=2, ensure_ascii=False),
                file_name=f"property_{prop_id}_assessment_report.json",
                mime="application/json",
                key=f"dl_json_{prop_id}",
            )
        st.markdown(latest.get("report_markdown", ""))

    with t_rev:
        st.markdown("#### ⚖️ Human Legal Counsel Review")
        st.caption(
            f"Current Status: `{latest.get('human_review_status')}` | "
            f"Reviewer: `{latest.get('reviewer_name') or 'None'}` | "
            f"Reviewed At: `{latest.get('reviewed_at') or 'Not Yet Reviewed'}`"
        )
        aid = latest["assessment_id"]
        hr_stat = st.selectbox(
            "Counsel Review Decision",
            options=[
                "AI_ASSESSMENT_PENDING_COUNSEL_REVIEW",
                "REVIEWED_BY_COUNSEL",
                "ESCALATED_FOR_OFFICIAL_VERIFICATION",
                "ADDITIONAL_DOCUMENTS_REQUESTED",
            ],
            key=f"hr_stat_{aid}",
        )
        hr_name = st.text_input("Counsel / Reviewer Name *", value=latest.get("reviewer_name") or "", placeholder="e.g., Adv. S. Natarajan", key=f"hr_name_{aid}")
        hr_notes = st.text_area("Counsel Review Comments", value=latest.get("review_comments") or "", key=f"hr_notes_{aid}")
        if st.button("💾 Save Counsel Review", key=f"btn_hr_{aid}"):
            try:
                updated = PropertyAssessmentService.update_human_review(
                    assessment_id=aid,
                    review_status=hr_stat,
                    reviewer_name=hr_name,
                    comments=hr_notes,
                )
                st.session_state[f"lva_latest_{prop_id}"] = updated
                st.success("Counsel review decision saved.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not save review: {exc}")
