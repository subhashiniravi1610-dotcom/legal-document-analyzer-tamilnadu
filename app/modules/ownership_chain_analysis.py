"""
Ownership Chain Analysis Module for Streamlit Frontend (Phase 6).
Provides:
- Property selector & uploaded ownership document inventory.
- LangGraph Ownership Chain Analysis Agent execution trigger.
- Prominent Legal Safeguards banner (document-derived observations only; no title certification).
- Chronological Ownership Timeline with inline source document page preview.
- Interactive NetworkX + Plotly Ownership Relationship Graph.
- Missing Parent Documents, Conflicts & Name Variation Alerts.
- Human Review & Verification Interface (confirm/correct parties, verify against documents, flag unresolved).
- Exportable Ownership Chain Reports (JSON, Markdown, Excel).
"""

import json
from typing import Any, Dict, List
import pandas as pd
import streamlit as st

from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.ownership import (
    OwnershipChainService,
    OwnershipEventExtractor,
    OwnershipGraphBuilder,
    LEGAL_SAFEGUARDS,
)


def render_ownership_chain_analysis():
    """Render the Phase 6 Ownership Chain Analysis interface."""
    st.title("🔗 Ownership Chain Analysis Engine (Phase 6)")
    st.caption(
        "LangGraph-orchestrated chronological ownership history, parent-deed linking, "
        "graph-based relationship analysis, and deterministic validation."
    )

    # Legal Safeguard Banner (Mandatory Section 11)
    st.warning(
        "⚖️ **LEGAL SAFEGUARD & DISCLAIMER:** All timeline entries, graph connections, and observations below "
        "are strictly **document-derived** from uploaded records. This system **does NOT certify clear title**, "
        "declare ownership legally valid, treat Patta as conclusive proof of title, or treat an EC as proof "
        "that no other claims exist. Independent legal counsel review is required."
    )

    properties = PropertyService.get_all_properties()
    if not properties:
        st.warning("⚠️ No property profiles found. Please create a property profile first in 'Property Management'.")
        return

    # 1. Property Selection
    prop_options = {
        f"{p.property_reference} – {p.property_name} ({p.district}, S.No {p.survey_number})": p.property_id
        for p in properties
    }
    selected_prop_label = st.selectbox(
        "1. Select Property Profile",
        options=list(prop_options.keys()),
        key="own_prop_select",
    )
    selected_prop_id = prop_options[selected_prop_label]

    doc_service = DocumentService()
    documents = doc_service.get_documents_by_property(selected_prop_id)

    # 2. Available Ownership Documents Inventory
    with st.expander(f"📂 Available Documents for Analysis ({len(documents)} Uploaded)", expanded=True):
        if not documents:
            st.info("ℹ️ No documents uploaded for this property yet. Upload documents in 'Upload Documents'.")
            return
        doc_rows = []
        for d in documents:
            tx_type, is_transfer = OwnershipEventExtractor.classify_transaction_type(d.document_category)
            doc_rows.append({
                "Doc ID": d.document_id,
                "Filename": d.original_filename,
                "Category": d.document_category,
                "Classification": "🟢 Ownership Transfer Instrument" if is_transfer else "🔵 Supporting / Revenue / Non-Transfer",
                "Event Type": tx_type,
            })
        st.dataframe(pd.DataFrame(doc_rows), use_container_width=True, hide_index=True)

    # 3. Start Analysis & Export Controls
    analysis = OwnershipChainService.get_latest_analysis(selected_prop_id)

    c_run, c_json, c_md, c_xlsx = st.columns([1.8, 1, 1, 1])
    with c_run:
        run_btn = st.button(
            "🚀 Start Ownership Chain Analysis",
            type="primary",
            use_container_width=True,
            key="btn_start_ownership_analysis",
            help="Executes the LangGraph Ownership Chain Analysis Agent across all property documents.",
        )

    with c_json:
        if analysis:
            st.download_button(
                "📥 Export JSON",
                data=OwnershipChainService.export_to_json(selected_prop_id),
                file_name=f"ownership_chain_prop_{selected_prop_id}.json",
                mime="application/json",
                use_container_width=True,
            )
        else:
            st.button("📥 Export JSON", disabled=True, use_container_width=True)

    with c_md:
        if analysis:
            st.download_button(
                "📄 Export Markdown",
                data=OwnershipChainService.export_to_markdown(selected_prop_id),
                file_name=f"ownership_chain_prop_{selected_prop_id}.md",
                mime="text/markdown",
                use_container_width=True,
            )
        else:
            st.button("📄 Export Markdown", disabled=True, use_container_width=True)

    with c_xlsx:
        if analysis:
            st.download_button(
                "📊 Export Excel",
                data=OwnershipChainService.export_to_excel(selected_prop_id),
                file_name=f"ownership_chain_prop_{selected_prop_id}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        else:
            st.button("📊 Export Excel", disabled=True, use_container_width=True)

    if run_btn:
        with st.spinner("Running LangGraph Ownership Chain Analysis Agent..."):
            try:
                OwnershipChainService.run_analysis(selected_prop_id)
                st.success("✅ Ownership Chain Analysis completed successfully!")
                st.rerun()
            except Exception as e:
                st.error(f"Error running Ownership Chain Analysis: {e}")
                return

    if not analysis:
        st.info("💡 Click **'🚀 Start Ownership Chain Analysis'** above to construct the ownership timeline and relationship graph.")
        return

    events = analysis.get("events", [])
    missing_links = analysis.get("missing_links", [])
    conflicts = analysis.get("conflicts", [])
    parent_links = analysis.get("parent_links", [])
    graph_data = analysis.get("graph_data", {})
    cls_info = analysis.get("record_classification", {})

    # Summary KPIs
    st.markdown("---")
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        st.metric("Total Events", len(events))
        st.caption(f"Transfers: {cls_info.get('transfer_events', 0)} | Supporting: {cls_info.get('supporting_records', 0)}")
    with k2:
        st.metric("Connected Parents", len(parent_links))
        st.caption("Linked within repository")
    with k3:
        st.metric("Missing Links", len(missing_links))
        st.caption("Unuploaded parent deeds / gaps")
    with k4:
        st.metric("Conflicts / Alerts", len(conflicts))
        st.caption("Dates, names & survey checks")
    with k5:
        st.metric("Review Status", analysis.get("human_review_status", "PENDING_REVIEW"))
        st.caption(f"Agent: {analysis.get('analysis_status')}")

    # Recorded Previous & Current Owner Summary (from transfer deeds only)
    transfer_events = [e for e in events if e.get("is_ownership_transfer")]
    if transfer_events:
        st.markdown("---")
        oc1, oc2 = st.columns(2)
        with oc1:
            earliest = transfer_events[0]
            st.info(
                f"**Earliest Recorded Transferor / Prior Owner:**\n\n"
                f"{earliest.get('transferor_details') or 'Not Specified'}\n\n"
                f"*Source: {earliest.get('document_name')} (P.{earliest.get('source_page') or 1})*"
            )
        with oc2:
            latest = transfer_events[-1]
            st.success(
                f"**Latest Recorded Transferee (Document-Derived):**\n\n"
                f"{latest.get('transferee_details') or 'Not Specified'}\n\n"
                f"*Source: {latest.get('document_name')} (P.{latest.get('source_page') or 1})*"
            )

    # -------------------------------------------------------------------------
    # Main Analysis Tabs
    # -------------------------------------------------------------------------
    st.markdown("---")
    tab_timeline, tab_graph, tab_gaps, tab_review, tab_agent = st.tabs([
        "📅 Chronological Ownership Timeline",
        "🕸️ Ownership Relationship Graph",
        "⚠️ Missing Links & Conflicts",
        "📝 Human Review & Verification",
        "🤖 Agent Trace & Legal Safeguards",
    ])

    # TAB 1: CHRONOLOGICAL TIMELINE + INLINE SOURCE INSPECTOR
    with tab_timeline:
        col_tl, col_preview = st.columns([1.3, 1])
        with col_tl:
            st.markdown("#### 📅 Chronological Ownership & Document History")
            for idx, ev in enumerate(events, start=1):
                badge = "🟢 OWNERSHIP TRANSFER" if ev.get("is_ownership_transfer") else "🔵 SUPPORTING / NON-TRANSFER RECORD"
                dt_disp = ev.get("transaction_date") or "Undated"
                reg_disp = ev.get("registration_number") or "Unnumbered"
                st.markdown(
                    f"""
                    <div style="border:1px solid #E2E8F0; border-radius:8px; padding:12px; margin-bottom:10px; background:#FFFFFF;">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <strong>#{idx} | {dt_disp} — {ev.get('transaction_type', '').replace('_', ' ').title()} ({reg_disp})</strong>
                            <span style="font-size:11px; font-weight:600; color:#334155;">{badge}</span>
                        </div>
                        <div style="font-size:13px; margin-top:6px;">
                            <strong>Transferor / Prior Party:</strong> {ev.get('transferor_details') or 'N/A'}<br/>
                            <strong>Transferee / Recorded Holder:</strong> {ev.get('transferee_details') or 'N/A'}<br/>
                            <strong>Survey / Extent:</strong> S.No {ev.get('survey_number') or 'N/A'} (Subdiv: {ev.get('subdivision_number') or 'N/A'}) | {ev.get('extent') or 'N/A'} {ev.get('extent_unit') or ''}<br/>
                            <strong>Parent Doc Ref:</strong> {ev.get('parent_document_reference') or 'None referenced'}<br/>
                            <strong>Source:</strong> <code>{ev.get('document_name')}</code> (Page {ev.get('source_page') or 1}) | <strong>Review:</strong> <code>{ev.get('verification_status')}</code>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button(
                    f"🔍 Inspect Source ({ev.get('document_name')} P.{ev.get('source_page') or 1})",
                    key=f"inspect_ev_{ev['event_id']}",
                ):
                    st.session_state["own_preview_doc_id"] = ev["document_id"]
                    st.session_state["own_preview_page"] = ev.get("source_page") or 1
                    st.session_state["own_preview_snippet"] = ev.get("supporting_text") or ""
                    st.rerun()

        with col_preview:
            st.markdown("#### 📄 Source Document Inspector")
            p_doc_id = st.session_state.get("own_preview_doc_id") or (events[0]["document_id"] if events else None)
            p_page = st.session_state.get("own_preview_page") or (events[0].get("source_page") or 1 if events else 1)
            p_snippet = st.session_state.get("own_preview_snippet") or (events[0].get("supporting_text") or "" if events else "")

            if p_doc_id:
                img_bytes = DocumentIntelligenceService.get_page_preview_image(p_doc_id, p_page, zoom=1.4)
                if img_bytes:
                    st.image(img_bytes, use_container_width=True, caption=f"Doc #{p_doc_id} — Page {p_page}")
                else:
                    st.info("Page preview unavailable.")
                if p_snippet:
                    st.info(f"**Supporting Evidence Snippet:**\n\n> {p_snippet}")

    # TAB 2: OWNERSHIP GRAPH
    with tab_graph:
        st.markdown("#### 🕸️ Ownership Relationship Graph (NetworkX + Plotly)")
        st.caption("⚠️ Graph connections reflect document-extracted relationships only and do NOT constitute proof of legally valid title.")
        if graph_data and graph_data.get("nodes"):
            fig = OwnershipGraphBuilder.build_plotly_figure(graph_data)
            st.plotly_chart(fig, use_container_width=True)
            stats = graph_data.get("stats", {})
            st.caption(
                f"Graph Metrics — Nodes: {stats.get('total_nodes', 0)} "
                f"(Parties: {stats.get('person_nodes', 0)}, Parcels: {stats.get('parcel_nodes', 0)}, "
                f"Events: {stats.get('event_nodes', 0)}, Missing Parents: {stats.get('missing_parent_nodes', 0)}) | "
                f"Edges: {stats.get('total_edges', 0)}"
            )
        else:
            st.info("No graph data available.")

    # TAB 3: MISSING LINKS & CONFLICTS
    with tab_gaps:
        st.markdown("#### 🚨 Missing Parent Documents & Ownership Gaps")
        if missing_links:
            for ml in missing_links:
                st.error(
                    f"**[{ml.get('severity', 'HIGH')}] {ml.get('issue_type')}**\n\n"
                    f"{ml.get('description')}\n\n"
                    f"*Source:* `{ml.get('source_document')}` (Page {ml.get('source_page') or 1})"
                )
        else:
            st.success("✅ No missing parent document links detected among uploaded records.")

        st.markdown("#### ⚠️ Conflicts, Identifier Checks & Name Variations")
        if conflicts:
            for cf in conflicts:
                st.warning(
                    f"**[{cf.get('severity', 'MEDIUM')}] {cf.get('issue_type')}**\n\n"
                    f"{cf.get('description')}\n\n"
                    f"*Source:* `{cf.get('source_document') or 'Cross-Document'}` (Page {cf.get('source_page') or 1})"
                )
        else:
            st.success("✅ No conflicting dates, overlapping transactions, or survey mismatches detected.")

    # TAB 4: HUMAN REVIEW & VERIFICATION
    with tab_review:
        st.markdown("#### 📝 Human Review & Party Verification")
        st.caption("Reviewers can confirm parties, correct transliteration spellings, verify against supplied documents, or flag unresolved transitions without modifying original property records.")

        for ev in events:
            eid = ev["event_id"]
            with st.expander(
                f"Event #{eid}: {ev.get('transaction_type')} ({ev.get('registration_number') or 'Unnumbered'}) — Status: {ev.get('verification_status')}",
                expanded=False,
            ):
                new_transferor = st.text_input(
                    "Transferor / Prior Party Details",
                    value=ev.get("transferor_details") or "",
                    key=f"rev_from_{eid}",
                )
                new_transferee = st.text_input(
                    "Transferee / Holder Details",
                    value=ev.get("transferee_details") or "",
                    key=f"rev_to_{eid}",
                )
                new_status = st.selectbox(
                    "Verification Status",
                    options=["AI_EXTRACTED", "VERIFIED_AGAINST_DOCUMENT", "MANUALLY_CORRECTED", "FLAGGED_UNRESOLVED"],
                    index=["AI_EXTRACTED", "VERIFIED_AGAINST_DOCUMENT", "MANUALLY_CORRECTED", "FLAGGED_UNRESOLVED"].index(
                        ev.get("verification_status") if ev.get("verification_status") in ["AI_EXTRACTED", "VERIFIED_AGAINST_DOCUMENT", "MANUALLY_CORRECTED", "FLAGGED_UNRESOLVED"] else "AI_EXTRACTED"
                    ),
                    key=f"rev_status_{eid}",
                )
                new_notes = st.text_area(
                    "Reviewer Comments",
                    value=ev.get("human_notes") or "",
                    key=f"rev_notes_{eid}",
                )
                if st.button("💾 Save Event Review", key=f"btn_save_ev_{eid}"):
                    OwnershipChainService.update_event_review(
                        event_id=eid,
                        transferor_details=new_transferor,
                        transferee_details=new_transferee,
                        verification_status=new_status,
                        human_notes=new_notes,
                    )
                    st.success(f"Saved review for Event #{eid}.")
                    st.rerun()

        st.markdown("---")
        st.markdown("##### Overall Analysis Review Sign-Off")
        overall_status = st.selectbox(
            "Overall Human Review Status",
            options=["PENDING_REVIEW", "REVIEWED_AGAINST_DOCUMENTS", "FLAGGED_FOR_COUNSEL"],
            index=["PENDING_REVIEW", "REVIEWED_AGAINST_DOCUMENTS", "FLAGGED_FOR_COUNSEL"].index(
                analysis.get("human_review_status") if analysis.get("human_review_status") in ["PENDING_REVIEW", "REVIEWED_AGAINST_DOCUMENTS", "FLAGGED_FOR_COUNSEL"] else "PENDING_REVIEW"
            ),
            key="overall_own_review_status",
        )
        overall_notes = st.text_area(
            "Overall Legal / Reviewer Notes",
            value=analysis.get("human_review_notes") or "",
            key="overall_own_review_notes",
        )
        if st.button("✅ Save Overall Review", key="btn_save_overall_own_review"):
            OwnershipChainService.update_analysis_review(
                analysis_id=analysis["analysis_id"],
                human_review_status=overall_status,
                human_review_notes=overall_notes,
            )
            st.success("Overall ownership analysis review updated.")
            st.rerun()

    # TAB 5: AGENT TRACE & LEGAL SAFEGUARDS
    with tab_agent:
        st.markdown("#### 🤖 LangGraph Ownership Chain Analysis Agent — Execution Trace")
        for step in analysis.get("tool_execution_log", []):
            st.markdown(f"- **`{step.get('step')}`** (`{step.get('tool')}`) — **{step.get('status')}**: {step.get('summary')}")

        st.markdown("#### 📋 Document-Derived Observations")
        for obs in analysis.get("observations", []):
            st.markdown(f"- {obs}")

        st.markdown("#### ⚖️ Mandatory Legal Safeguards")
        for sg in analysis.get("legal_safeguards", LEGAL_SAFEGUARDS):
            st.info(sg)
