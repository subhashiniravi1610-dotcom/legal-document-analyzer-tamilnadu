"""
Phase 9 Streamlit Module: Property Legal Risk Assessment & Fraud Detection Agent.
Synthesizes Phases 4-8 into a transparent, evidence-backed Legal Risk & Fraud Indicator
Dashboard with configurable scoring weights, human review history, and PDF/JSON exports.
"""

import json
import pandas as pd
import streamlit as st

from app.services.property_service import PropertyService
from app.services.risk_assessment import (
    DEFAULT_RISK_WEIGHTS,
    PHASE9_LEGAL_SAFEGUARDS,
    RISK_CRITICAL,
    RISK_DOC_INCOMPLETE,
    RISK_HIGH,
    RISK_INSUFFICIENT_INFO,
    RISK_LOW,
    RISK_MEDIUM,
    RISK_NO_MATERIAL_DISCREPANCY,
    RISK_VERIFICATION_PENDING,
    PropertyRiskAssessmentService,
)
from app.utils.helpers import safe_json_dumps


_STYLE_MAP = {
    RISK_CRITICAL: ("🛑", "#FEF2F2", "#7F1D1D"),
    RISK_HIGH: ("🔴", "#FEF2F2", "#991B1B"),
    RISK_MEDIUM: ("🟠", "#FFF7ED", "#9A3412"),
    RISK_LOW: ("🟡", "#FEFCE8", "#854D0E"),
    RISK_DOC_INCOMPLETE: ("📋", "#FFFBEB", "#92400E"),
    RISK_VERIFICATION_PENDING: ("🏛️", "#EFF6FF", "#1E40AF"),
    RISK_NO_MATERIAL_DISCREPANCY: ("🟢", "#ECFDF5", "#065F46"),
    RISK_INSUFFICIENT_INFO: ("⚪", "#F8FAFC", "#334155"),
}


def render_legal_risk_assessment():
    """Render the Phase 9 Property Legal Risk & Fraud Detection Dashboard."""
    st.title("🛡️ Legal Risk & Fraud Detection Agent (Phase 9)")
    st.caption(
        "Synthesizes Phases 4–8 (Extractions, Consistency, Ownership Chain, Verified-Only Law RAG, "
        "and Government Verification) into an Evidence-Based Risk Assessment."
    )

    st.warning(
        "⚖️ **LEGAL SAFEGUARD:** This output is preliminary due-diligence assistance ONLY. "
        "It NEVER certifies clear or marketable title, guarantees safe purchase, declares a document forged, "
        "treats Patta/EC as conclusive proof of title, or claims government verification when none occurred. "
        "Unresolved risks require independent verification by a qualified Tamil Nadu property lawyer and official authorities."
    )

    # Clear 4-way distinction strip
    d1, d2, d3, d4 = st.columns(4)
    d1.info("🤖 **AI Analysis:** Preliminary extraction synthesis & scoring index (not fraud probability).")
    d2.info("📑 **Document Comparison:** Deterministic cross-checks of supplied files (not SRO proof).")
    d3.info("⚖️ **Human Review:** Non-destructive counsel confirmation/rejection & evidence log.")
    d4.info("🏛️ **Official Verification:** Tracked strictly from Phase 8 authorised portal/records.")

    properties = PropertyService.get_all_properties()
    if not properties:
        st.info("No properties registered yet. Create a property and upload documents first.")
        return

    prop_map = {
        f"#{p.property_id}: {p.property_name} (Survey: {p.survey_number or 'N/A'})": p.property_id
        for p in properties
    }

    c1, c2 = st.columns([3, 1])
    with c1:
        sel_prop_lbl = st.selectbox("Select Property Profile", options=list(prop_map.keys()), key="p9_prop_sel")
        prop_id = prop_map[sel_prop_lbl]
    with c2:
        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
        run_clicked = st.button("🛡️ Run Legal Risk Assessment", type="primary", key="btn_run_p9")

    custom_weights = {}
    with st.expander("⚙️ Configure Risk Scoring Weights (Transparent Methodology)", expanded=False):
        st.caption(
            "Adjust factor severity weights below. Note: The resulting 0–100 index prioritizes "
            "due-diligence checks only and is NOT a legal probability of fraud."
        )
        wcols = st.columns(3)
        for idx, (fkey, fmeta) in enumerate(DEFAULT_RISK_WEIGHTS.items()):
            with wcols[idx % 3]:
                custom_weights[fkey] = st.number_input(
                    f"{fmeta['label']}",
                    min_value=0.0,
                    max_value=50.0,
                    value=float(fmeta["weight"]),
                    step=1.0,
                    key=f"p9_w_{fkey}_{prop_id}",
                )

    if run_clicked:
        with st.spinner("Synthesizing Phases 4–8 findings, querying verified law, and generating Risk Report..."):
            res = PropertyRiskAssessmentService.run_risk_assessment(
                property_id=prop_id,
                custom_weights=custom_weights,
            )
            st.session_state[f"p9_latest_{prop_id}"] = res
            st.success(f"Risk Assessment #{res['risk_assessment_id']} completed ({res['overall_risk_category']}).")

    latest = st.session_state.get(f"p9_latest_{prop_id}") or PropertyRiskAssessmentService.get_latest_assessment(prop_id)
    if not latest:
        st.info("Click **Run Legal Risk Assessment** to generate an integrated Phase 4–8 risk report for this property.")
        return

    overall = latest["overall_risk_category"]
    icon, bg, fg = _STYLE_MAP.get(overall, ("🛡️", "#F8FAFC", "#0F172A"))
    st.markdown(
        f"""
        <div style="background-color:{bg}; border:1px solid {fg}33; border-left:6px solid {fg}; padding:16px; border-radius:8px; margin:12px 0;">
            <div style="font-size:12px; font-weight:700; color:{fg}; text-transform:uppercase; letter-spacing:0.6px;">
                Overall Risk Assessment Status (Human Review: {latest['human_review_status']})
            </div>
            <div style="font-size:22px; font-weight:800; color:{fg}; margin-top:4px;">{icon} {overall}</div>
            <div style="font-size:13px; color:#334155; margin-top:6px;">
                <strong>Deterministic Risk Index Score:</strong> {latest['risk_score']} / 100 |
                <strong>Evidence Coverage Confidence:</strong> {latest['confidence_level']} |
                <strong>Assessed At:</strong> {latest.get('assessment_date')}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    findings = latest.get("findings", [])
    crit_high = [f for f in findings if f["risk_category"] in {RISK_CRITICAL, RISK_HIGH}]
    med_low = [f for f in findings if f["risk_category"] in {RISK_MEDIUM, RISK_LOW}]
    auth_inds = [f for f in findings if f.get("is_fraud_authenticity_indicator")]
    missing_docs = latest.get("missing_documents", [])
    gov_sum = latest.get("gov_verification_summary") or {}

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Critical / High", len(crit_high))
    k2.metric("Medium / Low", len(med_low))
    k3.metric("Authenticity Cues", len(auth_inds))
    k4.metric("Missing Records", len(missing_docs))
    k5.metric("Official Verified", gov_sum.get("official_verified_matches", 0))
    k6.metric("Risk Index", f"{latest['risk_score']}/100")

    t_dash, t_find, t_seller_law, t_rev, t_rep = st.tabs([
        "📊 Risk Dashboard & Score",
        "🔍 Findings & Authenticity Cues",
        "👤 Seller, Ownership & Verified Law",
        "⚖️ Human Counsel Review",
        "📄 Export Report (PDF / JSON)",
    ])

    rep = latest.get("report_json") or {}

    with t_dash:
        dc1, dc2 = st.columns(2)
        with dc1:
            st.markdown("##### 🚨 Critical & High-Risk Findings")
            if crit_high:
                for f in crit_high:
                    st.error(f"**[{f['risk_category']}] {f['risk_description']}** (`{f['document_name']}`, Pg {f['page_number']}) — {f['reason_for_concern']}")
            else:
                st.success("No Critical or High-Risk findings identified.")

            st.markdown("##### 🟠 Medium & Low-Risk Findings")
            if med_low:
                for f in med_low:
                    st.warning(f"**[{f['risk_category']}] {f['risk_description']}** (`{f['document_name']}`, Pg {f['page_number']}) — {f['reason_for_concern']}")
            else:
                st.info("No Medium or Low-Risk findings identified.")

        with dc2:
            st.markdown("##### 📋 Missing Documents")
            if missing_docs:
                for m in missing_docs:
                    st.warning(f"• {m}")
            else:
                st.success("No missing records in baseline checklist.")

            st.markdown("##### 🏛️ Official Verification Status (Phase 8)")
            st.info(
                f"Status: `{gov_sum.get('overall_status', 'VERIFICATION PENDING')}` | "
                f"Official Matches: {gov_sum.get('official_verified_matches', 0)} | "
                f"Uploaded Matches: {gov_sum.get('uploaded_official_matches', 0)} | "
                f"Mismatches: {gov_sum.get('mismatches', 0)}"
            )

            st.markdown("##### 📐 Transparent Risk Score Breakdown")
            bd = (latest.get("scoring_methodology") or {}).get("factor_breakdown", [])
            if bd:
                st.dataframe(pd.DataFrame(bd), width="stretch", hide_index=True)

        st.markdown("##### ➡️ Recommended Next Steps")
        for ns in rep.get("11_recommended_next_steps", []):
            st.markdown(f"- {ns}")

    with t_find:
        st.markdown("#### 🔍 Evidence-Based Risk & Fraud Indicator Findings (11 Attributes)")
        if not findings:
            st.success("No risk findings recorded.")
        else:
            f_df = pd.DataFrame([
                {
                    "ID": f["finding_id"],
                    "Risk Category": f["risk_category"],
                    "Fraud/Auth Cue": "Yes" if f.get("is_fraud_authenticity_indicator") else "No",
                    "Weight": f.get("weight_applied", 0.0),
                    "Risk Description": f["risk_description"],
                    "Supporting Evidence": f.get("supporting_evidence"),
                    "Document": f.get("document_name"),
                    "Page": f.get("page_number"),
                    "Related Record": f.get("related_record"),
                    "Applicable Legal Provision": f.get("applicable_legal_provision"),
                    "Reason for Concern": f.get("reason_for_concern"),
                    "Potential Implications": f.get("potential_implications"),
                    "Recommended Action": f.get("recommended_action"),
                    "Human Review Status": f.get("human_review_status"),
                }
                for f in findings
            ])
            st.dataframe(f_df, width="stretch", hide_index=True)

    with t_seller_law:
        st.markdown("#### 👤 Seller & Ownership Support Evaluation")
        seller = latest.get("seller_ownership_assessment") or {}
        st.info(seller.get("summary", ""))
        sc1, sc2 = st.columns(2)
        with sc1:
            st.markdown(f"- **Seller(s) Claimed:** {seller.get('seller_claimed_names')}")
            st.markdown(f"- **Purchaser(s):** {seller.get('purchaser_names')}")
            st.markdown(f"- **Joint Ownership:** `{seller.get('joint_ownership_detected')}`")
            st.markdown(f"- **Survey Identity:** `{seller.get('property_identity_survey')}`")
        with sc2:
            st.markdown(f"- **Ownership Events (Phase 6):** `{seller.get('ownership_history_events')}`")
            st.markdown(f"- **Chronology Status:** `{seller.get('transfer_chronology_status')}`")
            st.markdown(f"- **Extent Transferred:** `{seller.get('extent_transferred')}`")
            st.markdown(f"- **Parent Reference:** {seller.get('parent_deed_reference') or 'None'}")

        if seller.get("unresolved_questions"):
            st.markdown("**Unresolved Ownership Questions:**")
            for uq in seller["unresolved_questions"]:
                st.warning(f"• {uq}")
        st.caption(seller.get("legal_boundary_notice", ""))

        st.markdown("---")
        st.markdown("#### 📚 Phase 7 Verified-Only Legal Research Findings")
        leg = latest.get("legal_research_findings") or {}
        for lf in leg.get("legal_findings", []):
            with st.expander(f"{lf['topic']} — `{lf['status']}`", expanded=True):
                st.markdown(f"**Citation / Abstention:** {lf['citation_summary']}")
                st.caption(f"**Statutory vs Due-Diligence Practice Distinction:** {lf['due_diligence_practice_distinction']}")

    with t_rev:
        st.markdown("#### ⚖️ Non-Destructive Human Counsel Review")
        st.caption("Confirm or reject AI observations, attach additional supporting evidence, correct values, or mark unresolved issues. Original documents and prior findings are never erased.")
        if findings:
            f_map = {f"#{f['finding_id']}: [{f['risk_category']}] {f['risk_description']} ({f['human_review_status']})": f for f in findings}
            sel_f_lbl = st.selectbox("Select Risk Finding to Review", options=list(f_map.keys()), key=f"p9_rev_sel_{prop_id}")
            sel_f = f_map[sel_f_lbl]
            fid = sel_f["finding_id"]

            r_dec = st.selectbox(
                "Counsel Decision",
                options=["CONFIRM_FINDING", "REJECT_FINDING", "MARK_UNRESOLVED", "ADD_EVIDENCE", "CORRECT_DATA"],
                key=f"p9_rdec_{fid}",
            )
            rc1, rc2 = st.columns(2)
            with rc1:
                r_name = st.text_input("Reviewer Name / Counsel ID *", placeholder="e.g., Adv. M. Sundaram", key=f"p9_rname_{fid}")
                r_ev_ref = st.text_input("Added Evidence Reference (optional)", placeholder="e.g., Certified EC Page 2", key=f"p9_revref_{fid}")
            with rc2:
                r_comm = st.text_area("Reviewer Comments", key=f"p9_rcomm_{fid}", height=68)
                r_ev_txt = st.text_area("Supporting Evidence Excerpt / Corrected Note (optional)", key=f"p9_revtxt_{fid}", height=68)

            if st.button("💾 Save Counsel Review Decision", key=f"btn_p9_rev_{fid}"):
                try:
                    updated = PropertyRiskAssessmentService.review_finding(
                        finding_id=fid,
                        reviewer_name=r_name,
                        decision=r_dec,
                        comments=r_comm,
                        added_evidence_text=r_ev_txt,
                        added_evidence_ref=r_ev_ref,
                        corrected_data={"corrected_note": r_ev_txt} if r_dec == "CORRECT_DATA" and r_ev_txt.strip() else None,
                    )
                    st.session_state[f"p9_latest_{prop_id}"] = updated
                    st.success("Human review recorded in RiskReviewHistory.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not save review: {exc}")

        st.markdown("##### 🕒 Preserved Review History")
        hist = latest.get("review_history", [])
        if hist:
            st.dataframe(pd.DataFrame(hist), width="stretch", hide_index=True)

    with t_rep:
        st.markdown("#### 📄 Final Legal Risk Assessment Report (PDF & JSON)")
        aid = latest["risk_assessment_id"]
        ec1, ec2, ec3 = st.columns(3)
        with ec1:
            st.download_button(
                "⬇️ Download Report (PDF)",
                data=PropertyRiskAssessmentService.export_report_pdf_bytes(aid),
                file_name=f"property_{prop_id}_legal_risk_report.pdf",
                mime="application/pdf",
                key=f"dl_p9_pdf_{aid}",
            )
        with ec2:
            st.download_button(
                "⬇️ Download Report (JSON)",
                data=safe_json_dumps(rep, indent=2, ensure_ascii=False),
                file_name=f"property_{prop_id}_legal_risk_report.json",
                mime="application/json",
                key=f"dl_p9_json_{aid}",
            )
        with ec3:
            st.download_button(
                "⬇️ Download Report (Markdown)",
                data=latest.get("report_markdown", ""),
                file_name=f"property_{prop_id}_legal_risk_report.md",
                mime="text/markdown",
                key=f"dl_p9_md_{aid}",
            )
        st.markdown(latest.get("report_markdown", ""))
