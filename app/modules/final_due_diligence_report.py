"""
Phase 10 Streamlit Module: Final Property Due-Diligence Report Generator.
Consolidates Phases 1-9 into a versioned, traceable 13-section Due-Diligence Report
with professional tables, readable dates, dual risk/gap scoring transparency,
3-way ownership-chain status classification, and PDF, DOCX & JSON downloads.
"""

import pandas as pd
import streamlit as st

from app.services.document_service import DocumentService
from app.services.property_service import PropertyService
from app.services.reporting import DueDiligenceReportService, MANDATORY_DISCLAIMER
from app.utils.helpers import format_readable_datetime, safe_json_dumps


def render_final_due_diligence_report():
    """Render the Phase 10 Final Property Due-Diligence Report Generator page."""
    st.title("📑 Final Property Due-Diligence Report Generator (Phase 10)")
    st.caption(
        "Consolidates Phases 1–9 (Documents, OCR, Extractions, Ownership Chain, Verified Law RAG, "
        "Government Verification, and Legal Risk Assessment) into Downloadable PDF, DOCX & JSON Reports."
    )

    st.warning("⚖️ **LEGAL DISCLAIMER:** " + " ".join(MANDATORY_DISCLAIMER[:3]))

    auth_user = st.session_state.get("auth_user") or {}
    uid = auth_user.get("user_id")
    role = auth_user.get("role")

    properties = PropertyService.get_all_properties(acting_user_id=uid, acting_role=role)
    if not properties:
        st.info("No properties registered yet. Create a property and upload documents first.")
        return

    prop_map = {
        f"#{p.property_id}: {p.property_name} ({p.property_reference})": p.property_id
        for p in properties
    }
    sel_prop_lbl = st.selectbox("Select Property Profile", options=list(prop_map.keys()), key="p10_prop_sel")
    prop_id = prop_map[sel_prop_lbl]

    docs = DocumentService().get_documents_by_property(prop_id, acting_user_id=uid, acting_role=role)
    doc_options = {f"#{d.document_id}: {d.original_filename} ({d.document_category})": d.document_id for d in docs}
    selected_doc_labels = st.multiselect(
        "Select Documents to Include in Report",
        options=list(doc_options.keys()),
        default=list(doc_options.keys()),
        key=f"p10_doc_sel_{prop_id}",
    )
    selected_doc_ids = [doc_options[lbl] for lbl in selected_doc_labels]

    # Analysis Completeness Indicator (never silently omits failed/unavailable modules)
    comp = DueDiligenceReportService.get_completeness(prop_id, selected_doc_ids or None)
    st.markdown("#### 📊 Analysis Completeness Indicator (Phases 1–9)")
    c1, c2 = st.columns([3, 1])
    with c1:
        st.progress(min(1.0, comp["completeness_percentage"] / 100.0))
        st.caption(f"Module Readiness: **{comp['completeness_percentage']}%**")
    with c2:
        gen_clicked = st.button("📄 Generate Final Report", type="primary", key=f"btn_gen_p10_{prop_id}")

    mod_df = pd.DataFrame([
        {
            "Phase / Analysis Module": m["module"],
            "Readiness Status": m["status"],
            "Details": m["detail"],
        }
        for m in comp["modules"]
    ])
    st.dataframe(mod_df, width="stretch", hide_index=True)

    if comp["warnings"]:
        st.warning(
            "**Incomplete / Unavailable Module Notice:** The generated report explicitly records these gaps rather than omitting them:\n- "
            + "\n- ".join(comp["warnings"])
        )

    if gen_clicked:
        with st.spinner("Assembling 13-section Due-Diligence Report and generating PDF, DOCX & JSON files..."):
            created = DueDiligenceReportService.generate_report(
                property_id=prop_id,
                selected_document_ids=selected_doc_ids or None,
            )
            st.session_state[f"p10_active_rid_{prop_id}"] = created["report_id"]
            st.success(f"Generated Report v{created['report_version']} ({created['report_reference']}).")

    # Report History (with readable dates)
    history = DueDiligenceReportService.get_property_reports(
        prop_id, acting_user_id=uid, acting_role=role
    )
    if not history:
        st.info("No Final Due-Diligence Reports generated yet for this property. Click **Generate Final Report** above.")
        return

    st.markdown("---")
    st.markdown("#### 🕒 Report History & Version Selector")
    hist_df = pd.DataFrame([
        {
            "Report ID": h["report_id"],
            "Version": f"v{h['report_version']}",
            "Reference": h["report_reference"],
            "Assessment Date": format_readable_datetime(h["assessment_date"]),
            "Assessment Status": h["assessment_status"],
            "Overall Risk Category": h["overall_risk_category"],
            "Completeness": f"{h['completeness_percentage']}%",
        }
        for h in history
    ])
    st.dataframe(hist_df, width="stretch", hide_index=True)

    rep_map = {
        f"v{h['report_version']} — {h['report_reference']} ({format_readable_datetime(h['assessment_date'])})": h
        for h in history
    }
    sel_rep_lbl = st.selectbox("Inspect / Download Report Version", options=list(rep_map.keys()), key=f"p10_rep_sel_{prop_id}")
    active_rec = rep_map[sel_rep_lbl]
    rid = active_rec["report_id"]
    rep = active_rec["report_json"]

    # Download Buttons (PDF, DOCX, JSON)
    st.markdown("#### ⬇️ Export Final Report")
    d1, d2, d3 = st.columns(3)
    with d1:
        st.download_button(
            "⬇️ Download PDF Report",
            data=DueDiligenceReportService.export_pdf_bytes(rid, acting_user_id=uid, acting_role=role),
            file_name=f"{active_rec['report_reference']}_v{active_rec['report_version']}.pdf",
            mime="application/pdf",
            key=f"p10_dl_pdf_{rid}",
        )
    with d2:
        st.download_button(
            "⬇️ Download DOCX Report (Editable)",
            data=DueDiligenceReportService.export_docx_bytes(rid, acting_user_id=uid, acting_role=role),
            file_name=f"{active_rec['report_reference']}_v{active_rec['report_version']}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            key=f"p10_dl_docx_{rid}",
        )
    with d3:
        st.download_button(
            "⬇️ Download JSON Report",
            data=safe_json_dumps(rep, indent=2, ensure_ascii=False),
            file_name=f"{active_rec['report_reference']}_v{active_rec['report_version']}.json",
            mime="application/json",
            key=f"p10_dl_json_{rid}",
        )

    # Full 13-Section Professional Interactive Report Preview (no raw st.json!)
    st.markdown("#### 📖 Consolidated 13-Section Report Preview")
    cov = rep.get("1_report_cover") or {}
    exe = rep.get("2_executive_summary") or {}
    pdet = rep.get("3_property_details") or {}
    inv = rep.get("4_document_inventory") or []
    own = rep.get("5_ownership_chain_analysis") or {}
    cons = rep.get("6_document_consistency_analysis") or {}
    gov = rep.get("7_government_record_verification") or {}
    leg = rep.get("8_legal_review_findings") or {}
    auth = rep.get("9_authenticity_and_fraud_indicators") or {}
    risk = rep.get("10_risk_assessment") or {}
    acts = rep.get("11_missing_documents_and_recommended_actions") or {}
    appx = rep.get("12_evidence_appendix") or []
    disc = rep.get("13_disclaimer") or []

    disp_gen_date = cov.get("report_generation_date_display") or format_readable_datetime(cov.get("report_generation_date"))

    t_cov, t_own, t_gov_leg, t_risk, t_appx = st.tabs([
        "1–4. Cover, Summary, Property & Docs",
        "5–6. Ownership & Consistency",
        "7–8. Gov Verification & Legal Review",
        "9–11. Fraud Cues, Risk & Actions",
        "12–13. Evidence Appendix & Disclaimer",
    ])

    with t_cov:
        st.markdown("##### 1. Report Cover")
        cov_df = pd.DataFrame([
            {"Attribute": "Property Name", "Value": cov.get("property_name") or "N/A"},
            {"Attribute": "Property Reference ID", "Value": cov.get("property_reference_id") or "N/A"},
            {"Attribute": "Report Reference & Version", "Value": f"{cov.get('report_reference')} (v{cov.get('report_version', 1)})"},
            {"Attribute": "Report Generation Date", "Value": disp_gen_date},
            {"Attribute": "Assessment Status", "Value": cov.get("assessment_status") or "N/A"},
        ])
        st.dataframe(cov_df, width="stretch", hide_index=True)

        st.markdown("##### 2. Executive Summary")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Overall Risk Category", exe.get("overall_risk_category") or "N/A")
        m2.metric("Discrepancy Risk Score", f"{exe.get('discrepancy_risk_score', exe.get('risk_score', 0))}/100")
        m3.metric("Documentation Gap Score", f"{exe.get('documentation_gap_score', 0.0)}/100")
        m4.metric("Evidence Confidence", exe.get("confidence_level") or "LOW")
        if exe.get("confidence_explanation"):
            st.caption(f"**Confidence Basis:** {exe['confidence_explanation']}")

        if exe.get("key_findings"):
            st.markdown("**Key Findings:**")
            for kf in exe["key_findings"]:
                st.markdown(f"- {kf}")

        st.markdown("##### 3. Property Details (Source Provenance & Verification)")
        ptbl = pdet.get("property_details_table") or []
        if ptbl:
            st.dataframe(pd.DataFrame(ptbl), width="stretch", hide_index=True)
        else:
            st.caption("No property details extracted.")

        st.markdown("##### 4. Document Inventory")
        if inv:
            inv_df = pd.DataFrame([
                {
                    "Document Name": d.get("document_name"),
                    "Type": d.get("document_category"),
                    "Document Date": d.get("document_date"),
                    "Document No": (d.get("registration_details") or {}).get("document_number"),
                    "SRO": (d.get("registration_details") or {}).get("registration_office"),
                    "Pages": d.get("pages_count"),
                    "OCR Status": d.get("ocr_status"),
                    "OCR Confidence": f"{d['ocr_confidence']}%" if d.get("ocr_confidence") is not None else "N/A",
                    "Extraction": d.get("extraction_completeness"),
                    "Human Review": d.get("human_review_status"),
                }
                for d in inv
            ])
            st.dataframe(inv_df, width="stretch", hide_index=True)
        else:
            st.caption("No documents uploaded.")

    with t_own:
        st.markdown(f"##### 5. Ownership Chain Analysis (`{own.get('status')}`)")
        st.info(own.get("seller_support_summary", ""))
        if own.get("ownership_classification_notice"):
            st.caption(own["ownership_classification_notice"])

        oc1, oc2, oc3 = st.columns(3)
        p_not_up = own.get("parent_deed_not_uploaded") or []
        p_unver = own.get("parent_deed_referenced_unverified") or []
        c_gaps = own.get("confirmed_chain_gaps_in_available_records") or []
        oc1.metric("Parent Deed Not Uploaded", len(p_not_up))
        oc2.metric("Parent Deed Uploaded (Unverified)", len(p_unver))
        oc3.metric("Confirmed Chain Gaps in Supplied Docs", len(c_gaps))

        if p_not_up:
            st.warning("**Parent Deed Not Uploaded (Documentation Gap, NOT automatic ownership defect):**")
            for item in p_not_up:
                st.markdown(f"- {item.get('description') if isinstance(item, dict) else item}")
        if p_unver:
            st.info("**Parent Deed Uploaded (Official SRO Verification Pending):**")
            st.dataframe(pd.DataFrame(p_unver), width="stretch", hide_index=True)
        if c_gaps:
            st.error("**Confirmed Ownership-Chain Gap in Available Records:**")
            for g in c_gaps:
                st.markdown(f"- {g.get('description') if isinstance(g, dict) else g}")

        if own.get("chronological_timeline"):
            st.markdown("**Chronological Ownership / Record Timeline:**")
            st.dataframe(pd.DataFrame(own["chronological_timeline"]), width="stretch", hide_index=True)

        st.markdown("##### 6. Document Consistency Analysis")
        if cons.get("consistency_checks"):
            st.dataframe(pd.DataFrame(cons["consistency_checks"]), width="stretch", hide_index=True)
        if cons.get("discrepancy_findings"):
            cons_df = pd.DataFrame([
                {
                    "Risk Category": df.get("risk_category"),
                    "Discrepancy": df.get("risk_description"),
                    "Source Document": df.get("document_name"),
                    "Page": df.get("page_number"),
                    "Extracted Details": df.get("supporting_evidence"),
                    "Conflicting Record": df.get("related_record"),
                }
                for df in cons["discrepancy_findings"]
            ])
            st.dataframe(cons_df, width="stretch", hide_index=True)
        else:
            st.success("No cross-document consistency discrepancies detected.")

    with t_gov_leg:
        st.markdown(f"##### 7. Government Record Verification (`{gov.get('overall_status')}`)")
        st.caption(gov.get("verification_distinction_notice", ""))
        gov_rows_tbl = []
        for lbl, key in (
            ("Sale Deed Registration", "registration_verification"),
            ("Patta / Revenue Records", "patta_revenue_verification"),
            ("Encumbrance Certificate (EC)", "ec_verification"),
            ("Survey / FMB Records", "survey_record_verification"),
        ):
            b = gov.get(key) or {}
            gov_rows_tbl.append({
                "Record Type": lbl,
                "Verification Status": b.get("status") or "VERIFICATION_PENDING",
                "Method": b.get("method") or "Not Executed",
                "Official Source": b.get("source") or "None",
                "Verification Date": format_readable_datetime(b.get("verification_date")),
                "Notes / Limitations": b.get("details") or b.get("limitations") or "—",
            })
        st.dataframe(pd.DataFrame(gov_rows_tbl), width="stretch", hide_index=True)

        st.markdown("##### 8. Legal Review Findings (Phase 7 Verified Sources Only)")
        st.caption(leg.get("notice", ""))
        leg_provs = leg.get("provisions") or []
        if leg_provs:
            leg_df = pd.DataFrame([
                {
                    "Legal Topic": lp.get("topic"),
                    "Source Status": lp.get("status"),
                    "Act / Provision": f"{lp.get('act_name') or 'Abstained'} — {lp.get('section_or_rule') or 'N/A'}",
                    "Applicability": lp.get("historical_applicability"),
                    "Citation / Abstention Reason": lp.get("citation_summary"),
                }
                for lp in leg_provs
            ])
            st.dataframe(leg_df, width="stretch", hide_index=True)

    with t_risk:
        st.markdown(f"##### 9. Authenticity and Fraud Indicators ({auth.get('indicators_count', 0)})")
        st.caption(auth.get("safeguard_notice", ""))
        if auth.get("indicators"):
            for ai in auth["indicators"]:
                st.warning(f"[{ai.get('risk_category')}] **{ai.get('risk_description')}** ({ai.get('document_name')}, Pg {ai.get('page_number')}): {ai.get('reason_for_concern')}")
        else:
            st.info("No authenticity/alteration indicators flagged in available files.")

        st.markdown(f"##### 10. Risk Assessment (`{risk.get('overall_risk_category')}`)")
        st.markdown(
            f"- **Discrepancy Risk Score:** `{risk.get('discrepancy_risk_score', risk.get('risk_score'))} / 100` *(Confirmed cross-document conflicts, official mismatches, and authenticity cues ONLY)*\n"
            f"- **Documentation & Verification Gap Score:** `{risk.get('documentation_gap_score', 0.0)} / 100` *(Missing documents and pending official/legal verification tracked separately)*\n"
            f"- **Confidence Level:** `{risk.get('confidence_level')}` — {risk.get('confidence_explanation', '')}\n"
            f"- **Methodology:** {(risk.get('scoring_methodology') or {}).get('formula', '')}"
        )
        fbd = risk.get("factor_breakdown") or (risk.get("scoring_methodology") or {}).get("factor_breakdown") or []
        if fbd:
            st.markdown("**Reproducible Score Factor Breakdown:**")
            st.dataframe(pd.DataFrame(fbd), width="stretch", hide_index=True)

        st.markdown("##### 11. Missing Documents and Recommended Actions")
        ac1, ac2 = st.columns(2)
        with ac1:
            st.markdown("**Documents Required for Further Review:**")
            for m in acts.get("documents_required") or ["None identified"]:
                st.markdown(f"- {m}")
            st.markdown("**Official Verifications Pending:**")
            for ov in acts.get("official_verifications_pending") or ["None"]:
                st.markdown(f"- {ov}")
        with ac2:
            st.markdown("**Questions for a Property Lawyer:**")
            for q in acts.get("questions_for_property_lawyer") or []:
                st.markdown(f"- {q}")
            st.markdown("**Recommended SRO / Revenue Actions:**")
            for sro_act in acts.get("sro_and_revenue_actions") or []:
                st.markdown(f"- {sro_act}")

    with t_appx:
        st.markdown("##### 12. Evidence Appendix")
        if appx:
            appx_df = pd.DataFrame([
                {
                    "Source Document": ea.get("source_document_name"),
                    "Page": ea.get("page_number"),
                    "Field / Statement": ea.get("extracted_field_or_statement"),
                    "OCR Confidence": f"{round(ea['ocr_confidence'], 1)}%" if ea.get("ocr_confidence") is not None else "N/A",
                    "Original Extracted Value": ea.get("original_extracted_value"),
                    "Comparison Result": ea.get("comparison_result"),
                    "Source Citation": ea.get("source_citation"),
                }
                for ea in appx
            ])
            st.dataframe(appx_df, width="stretch", hide_index=True)
        else:
            st.caption("No evidence items recorded.")

        st.markdown("##### 13. Mandatory Legal Disclaimer")
        for dline in disc:
            st.markdown(f"- {dline}")
