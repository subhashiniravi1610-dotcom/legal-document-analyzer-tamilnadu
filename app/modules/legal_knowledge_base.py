"""
Legal Knowledge Base & Research Module for Streamlit Frontend (Phase 7).
Provides:
- Ask Legal Research Agent (connected to Phase 4-6 property findings, date-filtered)
- Hybrid Legal Search (ChromaDB Vector + BM25 + RRF)
- Authoritative Legal Source Registry & Amendment History
- Upload & Ingest Legal Documents (PDF/TXT, Tamil/English/Bilingual)
- Flag Inaccurate/Outdated Sources & Human Review Workflow
"""

import json
from pathlib import Path
import pandas as pd
import streamlit as st

from app.config import BASE_DIR, LEGAL_KB_DIR
from app.services.property_service import PropertyService
from app.services.legal_rag import LegalRAGService, PHASE7_LEGAL_SAFEGUARDS
from app.utils.validators import is_safe_path


def render_legal_knowledge_base():
    """Render the Phase 7 Legal Knowledge Base & Research module."""
    st.title("📚 Legal Knowledge Base & Research (Phase 7)")
    st.caption(
        "Authoritative Central & Tamil Nadu Property Law Registry, Hybrid RAG Retrieval (ChromaDB + BM25), "
        "Date-Based Applicability Filtering, and LangGraph Legal Research Agent."
    )

    st.warning(
        "⚖️ **LEGAL SAFEGUARD:** This module is a preliminary legal research assistant and NOT a substitute for a qualified "
        "Tamil Nadu property lawyer. It never certifies clear or marketable title, declares documents forged, or treats "
        "Patta or an Encumbrance Certificate as conclusive proof of ownership."
    )

    # Ensure registry is initialized
    LegalRAGService.initialize_knowledge_base()
    sources = LegalRAGService.get_all_sources()
    readiness = LegalRAGService.get_readiness_dashboard_metrics()

    # Top KPIs (Legal Research Readiness)
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Registered Sources", readiness["total_sources"])
    k2.metric("Verified Official (RAG-Eligible)", readiness["verified_count"])
    k3.metric("Awaiting Review", readiness["awaiting_review_count"])
    k4.metric("Outdated / Unavailable", readiness["outdated_count"])
    k5.metric("Rejected", readiness["rejected_count"])

    with st.expander("📊 Legal Research Readiness Dashboard & Coverage Gaps", expanded=(readiness["verified_count"] == 0)):
        if readiness["verified_count"] == 0:
            st.info(
                "🔒 **Strict Verification Gate Active:** Currently **0 sources** are marked `VERIFIED_OFFICIAL`. "
                "The Legal Research Agent will only retrieve from manually approved `VERIFIED_OFFICIAL` sources and "
                "will refuse with source-level reasons until authoritative sources are reviewed and approved in the "
                "**Legal Source Registry & Verification** tab."
            )
        gap_df = pd.DataFrame([
            {
                "Legal Topic": g["topic"],
                "Registered Sources": g["total_sources"],
                "Verified (RAG-Eligible)": g["verified_sources"],
                "Coverage Status": "✅ Covered" if g["status"] == "COVERED" else "⚠️ Insufficient Verified Coverage",
            }
            for g in readiness["coverage_gaps"]
        ])
        st.dataframe(gap_df, use_container_width=True, hide_index=True)

    tab_ask, tab_search, tab_registry, tab_ingest = st.tabs([
        "🤖 Ask Legal Research Agent",
        "🔍 Search Legal Provisions",
        "📜 Legal Source Registry & Amendments",
        "📤 Add / Ingest Legal Document",
    ])

    # -------------------------------------------------------------------------
    # TAB 1: ASK LEGAL RESEARCH AGENT
    # -------------------------------------------------------------------------
    with tab_ask:
        st.markdown("#### 🤖 Ask Legal Research Agent (Grounded in Verified Sources)")
        properties = PropertyService.get_all_properties()
        prop_map = {"None (General Legal Question)": None}
        for p in properties:
            prop_map[f"{p.property_reference} – {p.property_name} (S.No {p.survey_number})"] = p.property_id

        c_p, c_j, c_d = st.columns([1.6, 1, 1])
        with c_p:
            sel_prop_lbl = st.selectbox("Connect Property Context (Phases 4–6)", options=list(prop_map.keys()), key="rag_prop_sel")
            sel_prop_id = prop_map[sel_prop_lbl]
        with c_j:
            sel_jur = st.selectbox("Jurisdiction Filter", options=["All", "Central", "Tamil Nadu"], key="rag_jur_sel")
        with c_d:
            tx_date = st.text_input("Transaction Date (YYYY-MM-DD, optional)", placeholder="e.g., 2015-05-01", key="rag_date_inp")

        question = st.text_area(
            "Enter Legal Research Question",
            placeholder="e.g., Why is a missing parent deed important under Transfer of Property Act and TN Registration Rule 55A? Or: Does Patta prove ownership?",
            height=90,
            key="rag_question_inp",
        )

        if st.button("🔍 Ask Legal Research Agent", type="primary", key="btn_ask_rag"):
            if not question.strip():
                st.warning("Please enter a legal question.")
            else:
                with st.spinner("Running LangGraph Legal Research Agent & Hybrid Retrieval..."):
                    res = LegalRAGService.ask_legal_question(
                        question=question.strip(),
                        property_id=sel_prop_id,
                        jurisdiction=None if sel_jur == "All" else sel_jur,
                        transaction_date=tx_date.strip() or None,
                    )
                    st.session_state["last_rag_result"] = res

        last_res = st.session_state.get("last_rag_result")
        if last_res:
            st.markdown("---")
            st.markdown(last_res.get("response", ""))

            citations = last_res.get("citations", [])
            source_reasons = last_res.get("source_reasons", [])
            if source_reasons and not citations:
                st.markdown("#### ⚠️ Unverified / Excluded Matching Sources (Why Agent Refused)")
                sr_df = pd.DataFrame([
                    {
                        "Legal Source": r.get("title"),
                        "Section / Rule": r.get("section_number") or r.get("rule_number") or "General",
                        "Current Status": r.get("verification_status"),
                        "Refusal Code": r.get("reason_code"),
                        "Source-Level Reason": r.get("reason_detail"),
                        "Official URL": r.get("source_url") or "",
                    }
                    for r in source_reasons
                ])
                st.dataframe(
                    sr_df,
                    use_container_width=True,
                    hide_index=True,
                    column_config={"Official URL": st.column_config.LinkColumn("Official URL")},
                )
            if citations:
                st.markdown("#### 📑 Citations & Evidence Table")
                cit_df = pd.DataFrame([
                    {
                        "Legal Source Title": c.get("legal_source_title") or c.get("act_name"),
                        "Exact Section / Rule": c.get("section_or_rule"),
                        "Original Source Text": c.get("original_source_text") or c.get("provision_summary"),
                        "AI Interpretation": c.get("ai_interpretation") or "Preliminary research reference",
                        "Official Source URL": c.get("source_url"),
                        "Page Number": str(c.get("page_number") or "N/A (Summary)"),
                        "Effective Date": c.get("effective_date"),
                        "Historical Applicability": c.get("historical_applicability") or "OPERATIVE_CURRENT",
                        "Verification Status": c.get("verification_status"),
                        "Last Verified Date": c.get("last_verified_date") or "Not Yet Verified",
                    }
                    for c in citations
                ])
                st.dataframe(
                    cit_df,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Official Source URL": st.column_config.LinkColumn("Official Source URL"),
                    },
                )

            with st.expander("🛠️ Agent Execution Trace & Human Review", expanded=False):
                for step in last_res.get("tool_execution_log", []):
                    st.markdown(f"- **`{step.get('step')}`** (`{step.get('tool')}`): {step.get('summary')}")
                if last_res.get("research_id"):
                    r_id = last_res["research_id"]
                    r_stat = st.selectbox(
                        "Human Review Status",
                        options=["AI_GENERATED_PENDING_REVIEW", "REVIEWED_BY_COUNSEL", "INSUFFICIENT_EVIDENCE", "FLAGGED_INACCURATE"],
                        key=f"rev_stat_{r_id}",
                    )
                    r_note = st.text_input("Reviewer Notes", key=f"rev_note_{r_id}")
                    if st.button("💾 Save Research Review", key=f"btn_rev_{r_id}"):
                        LegalRAGService.update_research_review(r_id, r_stat, r_note)
                        st.success("Research review status saved.")

    # -------------------------------------------------------------------------
    # TAB 2: SEARCH LEGAL PROVISIONS
    # -------------------------------------------------------------------------
    with tab_search:
        st.markdown("#### 🔍 Hybrid Search (ChromaDB Vector + BM25 + Date Applicability)")
        sc1, sc2, sc3 = st.columns([2, 1, 1])
        with sc1:
            s_query = st.text_input("Search keywords, Act, Section, or Tamil term", placeholder="e.g., Section 54 Sale, பட்டா, Rule 55A", key="kb_search_q")
        with sc2:
            s_jur = st.selectbox("Jurisdiction", ["All", "Central", "Tamil Nadu"], key="kb_search_jur")
        with sc3:
            s_date = st.text_input("As of Date (YYYY-MM-DD)", placeholder="e.g., 2015-01-01", key="kb_search_date")

        s_verified_only = st.checkbox(
            "Verified Official Sources Only (RAG-Eligible)",
            value=True,
            key="kb_search_verified_only",
            help="Uncheck only to inspect unverified/awaiting-review registry entries during legal review.",
        )

        if st.button("Search Provisions", key="btn_kb_search") and s_query.strip():
            hits = LegalRAGService.search_provisions(
                query=s_query.strip(),
                top_k=8,
                jurisdiction=None if s_jur == "All" else s_jur,
                transaction_date=s_date.strip() or None,
                include_unverified=not s_verified_only,
            )
            if not hits:
                st.info("No matching operative provisions found for the given query, verification status, and date filter.")
            else:
                for h in hits:
                    with st.expander(
                        f"{h['act_name']} — {h.get('section_number') or h.get('rule_number') or 'Provision'} "
                        f"| Hybrid Score: {h['hybrid_score']} | {h['verification_status']}",
                        expanded=True,
                    ):
                        st.markdown(f"**Hierarchy:** `{h.get('hierarchy_path')}` | **Page:** {h.get('page_number')} | **Effective From:** {h.get('effective_from') or 'N/A'}")
                        st.write(h.get("extracted_text"))
                        st.caption(f"Official URL: {h.get('source_url') or 'N/A'} | Vector={h['vector_score']} | BM25={h['bm25_score']}")

    # -------------------------------------------------------------------------
    # TAB 3: LEGAL SOURCE REGISTRY & AMENDMENTS
    # -------------------------------------------------------------------------
    with tab_registry:
        st.markdown("#### 📜 Central & Tamil Nadu Legal Source Registry")
        queue_filter = st.radio(
            "Filter Review Queue",
            options=[
                "All Sources",
                "Awaiting Review (NEEDS_REVIEW / UNVERIFIED)",
                "Verified Official",
                "Outdated / Rejected",
            ],
            horizontal=True,
            key="reg_queue_filter",
        )
        if queue_filter == "Awaiting Review (NEEDS_REVIEW / UNVERIFIED)":
            filtered_sources = [s for s in sources if s["verification_status"] in {"NEEDS_REVIEW", "UNVERIFIED", "AWAITING_VERIFICATION"}]
        elif queue_filter == "Verified Official":
            filtered_sources = [s for s in sources if s["verification_status"] == "VERIFIED_OFFICIAL"]
        elif queue_filter == "Outdated / Rejected":
            filtered_sources = [s for s in sources if s["verification_status"] in {"OUTDATED", "FLAGGED_OUTDATED", "SOURCE_UNAVAILABLE", "UNOFFICIAL_REJECTED"}]
        else:
            filtered_sources = sources

        reg_df = pd.DataFrame([
            {
                "ID": s["source_id"],
                "Act / Rule": s["act_name"],
                "Jurisdiction": s["jurisdiction"],
                "Category": s["category"],
                "Effective From": s.get("effective_from") or "N/A",
                "Legal Status": s["legal_status"],
                "Verification": s["verification_status"],
                "Last Reviewer": s.get("reviewer_name") or "—",
                "Ingestion": s["ingestion_status"],
                "Official URL": s.get("source_url") or "N/A",
            }
            for s in filtered_sources
        ])
        st.dataframe(
            reg_df,
            width="stretch",
            hide_index=True,
            column_config={"Official URL": st.column_config.LinkColumn("Official URL")},
        )

        st.markdown("---")
        st.markdown("##### 🛡️ Manual Legal Source Review & Approval Workflow")
        st.caption(
            "Only sources manually approved as `VERIFIED_OFFICIAL` after confirming source authenticity, exact legal text, "
            "section metadata, jurisdiction, and effective dates can enter the Legal Research Agent RAG pipeline."
        )
        pool = filtered_sources if filtered_sources else sources
        src_map = {f"#{s['source_id']}: {s['act_name']} ({s['verification_status']})": s for s in pool}
        if src_map:
            sel_src_lbl = st.selectbox("Select Legal Source to Review", options=list(src_map.keys()), key="reg_src_sel")
            sel_src = src_map[sel_src_lbl]
            sel_src_id = sel_src["source_id"]

            # Source Metadata & Dates Summary
            mc1, mc2, mc3, mc4 = st.columns(4)
            mc1.markdown(f"**Title:** {sel_src.get('title')}")
            mc2.markdown(f"**Jurisdiction:** `{sel_src.get('jurisdiction')}`")
            mc3.markdown(f"**Commencement:** `{sel_src.get('commencement_date') or 'N/A'}`")
            mc4.markdown(f"**Effective Window:** `{sel_src.get('effective_from') or 'N/A'}` → `{sel_src.get('effective_to') or 'Present'}`")

            mc5, mc6, mc7, mc8 = st.columns(4)
            mc5.markdown(f"**Legal Status:** `{sel_src.get('legal_status')}`")
            mc6.markdown(f"**Review Status:** `{sel_src.get('verification_status')}`")
            mc7.markdown(f"**Last Reviewer:** {sel_src.get('reviewer_name') or 'None'}")
            mc8.markdown(f"**Last Verified:** {sel_src.get('last_verified_at') or 'Never'}")
            if sel_src.get("review_comments"):
                st.caption(f"**Latest Reviewer Comments:** {sel_src.get('review_comments')}")

            # Side-by-Side Comparison: Original Source Document / URL vs Extracted Text & Section Metadata
            col_doc, col_ext = st.columns(2)
            cur_url = sel_src.get("source_url") or ""

            with col_doc:
                st.markdown("###### 📄 Original Source Document & Official URL")
                if cur_url:
                    st.markdown(f"**Official URL:** [{cur_url}]({cur_url})")
                else:
                    st.caption("No official URL recorded.")

                fpath = sel_src.get("file_path")
                if fpath:
                    fp = Path(fpath)
                    _kb_storage_root = (BASE_DIR / "storage").resolve()
                    if not (is_safe_path(fp, LEGAL_KB_DIR) or is_safe_path(fp, _kb_storage_root)):
                        st.error("Security block: Legal source file path is outside the authorized Knowledge Base directory.")
                    elif fp.exists():
                        st.caption(f"Attached File: `{fp.name}` | SHA-256: `{sel_src.get('sha256_hash') or 'N/A'}`")
                        with open(fp, "rb") as f_bin:
                            st.download_button(
                                "⬇️ Download Original Source Document",
                                data=f_bin.read(),
                                file_name=fp.name,
                                key=f"dl_src_{sel_src_id}",
                            )
                        if fp.suffix.lower() == ".txt":
                            with st.expander("👁️ Preview Original TXT Content", expanded=True):
                                st.text_area(
                                    "Original TXT",
                                    value=fp.read_text(encoding="utf-8", errors="replace")[:12000],
                                    height=260,
                                    disabled=True,
                                    label_visibility="collapsed",
                                    key=f"orig_txt_{sel_src_id}",
                                )
                        elif fp.suffix.lower() == ".pdf":
                            with st.expander("👁️ Preview Original PDF Pages", expanded=True):
                                try:
                                    import pymupdf
                                    doc_pdf = pymupdf.open(str(fp))
                                    page_previews = []
                                    for pidx in range(min(len(doc_pdf), 10)):
                                        page_previews.append(f"--- Page {pidx + 1} of {len(doc_pdf)} ---\n{doc_pdf.load_page(pidx).get_text('text')}")
                                    doc_pdf.close()
                                    st.text_area(
                                        "Original PDF Text",
                                        value="\n\n".join(page_previews)[:12000],
                                        height=260,
                                        disabled=True,
                                        label_visibility="collapsed",
                                        key=f"orig_pdf_{sel_src_id}",
                                    )
                                except Exception as pdf_err:
                                    st.warning(f"Could not render inline PDF text preview: {pdf_err}")
                    else:
                        st.info(
                            "No original PDF/TXT file attached yet (curated statutory summary). "
                            "Compare against the Official URL above or attach the official PDF/TXT below."
                        )
                else:
                    st.info(
                        "No original PDF/TXT file attached yet (curated statutory summary). "
                        "Compare against the Official URL above or attach the official PDF/TXT below."
                    )

                attach_file = st.file_uploader(
                    "Attach / Replace Official PDF or TXT for this Source",
                    type=["pdf", "txt"],
                    key=f"attach_file_{sel_src_id}",
                )
                if attach_file is not None and st.button("📎 Attach Official Document", key=f"btn_attach_{sel_src_id}"):
                    try:
                        att_res = LegalRAGService.attach_source_document(
                            source_id=sel_src_id,
                            filename=attach_file.name,
                            file_bytes=attach_file.getvalue(),
                        )
                        st.success(f"Attached '{attach_file.name}' ({att_res['chunks_indexed']} chunks extracted). Status remains `{att_res['verification_status']}` pending human approval.")
                        st.rerun()
                    except Exception as att_exc:
                        st.error(f"Failed to attach file: {att_exc}")

            with col_ext:
                st.markdown("###### 📑 Extracted Legal Text & Section Metadata")
                chunks = LegalRAGService.get_source_chunks(sel_src_id)
                if not chunks:
                    st.caption("No extracted chunks stored for this source.")
                else:
                    meta_df = pd.DataFrame([
                        {
                            "Chunk ID": ch["chunk_id"],
                            "Chapter": ch.get("chapter") or "—",
                            "Section / Rule": ch.get("section_number") or ch.get("rule_number") or "General",
                            "Subsection": ch.get("subsection") or "—",
                            "Page": ch.get("page_number") if ch.get("page_number") is not None else "N/A (Summary)",
                            "Language": ch.get("language") or "English",
                            "Effective From": ch.get("effective_from") or "N/A",
                            "Effective To": ch.get("effective_to") or "Present",
                        }
                        for ch in chunks
                    ])
                    st.dataframe(meta_df, width="stretch", hide_index=True)

                    with st.expander(f"📝 View Full Extracted Text ({len(chunks)} provisions)", expanded=True):
                        for ch in chunks:
                            loc = ch.get("section_number") or ch.get("rule_number") or ch.get("hierarchy_path") or "Provision"
                            pg = ch.get("page_number")
                            st.markdown(f"**{loc}** (`{ch.get('hierarchy_path') or 'Root'}` | Page `{pg if pg is not None else 'N/A (Summary)'}`)")
                            st.text(ch.get("extracted_text") or "")
                            st.markdown("---")

            # Amendments
            ams = LegalRAGService.get_source_amendments(sel_src_id)
            with st.expander(f"📜 Recorded Amendments ({len(ams)})", expanded=False):
                if ams:
                    for a in ams:
                        st.info(f"**{a['amendment_reference']}** (Commenced: {a.get('commencement_date') or 'N/A'}) — {a['description']}")
                else:
                    st.caption("No separate amendment entries recorded for this source.")

            # Human Verification Confirmation & Decision Form
            st.markdown("###### Reviewer Confirmations, Metadata Verification & Decision")
            ed1, ed2 = st.columns([2, 1])
            with ed1:
                edited_url = st.text_input(
                    "Official Act / Rule / Gazette URL (specific URL required for Approval)",
                    value=cur_url,
                    key=f"rev_url_{sel_src_id}",
                )
            with ed2:
                jur_opts = ["Central", "Tamil Nadu"]
                cur_jur = sel_src.get("jurisdiction") or "Tamil Nadu"
                if cur_jur not in jur_opts:
                    jur_opts.append(cur_jur)
                edited_jur = st.selectbox(
                    "Confirmed Jurisdiction",
                    options=jur_opts,
                    index=jur_opts.index(cur_jur),
                    key=f"rev_jur_{sel_src_id}",
                )

            dt1, dt2, dt3 = st.columns(3)
            with dt1:
                edited_comm = st.text_input("Commencement Date (YYYY-MM-DD)", value=sel_src.get("commencement_date") or "", key=f"rev_comm_{sel_src_id}")
            with dt2:
                edited_eff_from = st.text_input("Effective From (YYYY-MM-DD)", value=sel_src.get("effective_from") or "", key=f"rev_eff_from_{sel_src_id}")
            with dt3:
                edited_eff_to = st.text_input("Effective To (YYYY-MM-DD or blank)", value=sel_src.get("effective_to") or "", key=f"rev_eff_to_{sel_src_id}")

            chk1, chk2 = st.columns(2)
            with chk1:
                c_url = st.checkbox("1. Source authenticity & specific official Act/Rule/Gazette URL confirmed", key=f"chk_url_{sel_src_id}")
                c_txt = st.checkbox("2. Exact extracted legal text compared and matches official source", key=f"chk_txt_{sel_src_id}")
                c_sec = st.checkbox("3. Act name, section/rule numbers & page metadata verified", key=f"chk_sec_{sel_src_id}")
            with chk2:
                c_jur = st.checkbox("4. Jurisdiction (Central / Tamil Nadu) confirmed", key=f"chk_jur_{sel_src_id}")
                c_dat = st.checkbox("5. Commencement & effective dates verified", key=f"chk_dat_{sel_src_id}")

            rc1, rc2 = st.columns([1, 2])
            with rc1:
                rev_name = st.text_input("Reviewer Name / Counsel ID *", placeholder="e.g., Adv. R. Karthik (TN Bar)", key=f"rev_name_{sel_src_id}")
            with rc2:
                rev_comments = st.text_area("Review Comments / Verification Notes *", placeholder="Document comparison notes, citation checks, or reason for rejection/return for review...", key=f"rev_comments_{sel_src_id}", height=68)

            b1, b2, b3, b4 = st.columns(4)
            checks_payload = {
                "url_verified": c_url,
                "text_matches_source": c_txt,
                "sections_verified": c_sec,
                "jurisdiction_verified": c_jur,
                "dates_verified": c_dat,
            }

            if b1.button("✅ Approve (VERIFIED_OFFICIAL)", key=f"btn_approve_{sel_src_id}"):
                try:
                    LegalRAGService.review_legal_source(
                        source_id=sel_src_id,
                        decision="APPROVE",
                        reviewer_name=rev_name,
                        comments=rev_comments,
                        official_url=edited_url.strip(),
                        jurisdiction=edited_jur,
                        commencement_date=edited_comm,
                        effective_from=edited_eff_from,
                        effective_to=edited_eff_to,
                        checks=checks_payload,
                    )
                    st.success("Source approved as VERIFIED_OFFICIAL and enabled immediately for RAG retrieval.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Approval blocked: {exc}")

            if b2.button("↩️ Return for Review (NEEDS_REVIEW)", key=f"btn_flag_rev_{sel_src_id}"):
                try:
                    LegalRAGService.review_legal_source(
                        source_id=sel_src_id,
                        decision="FLAG_FOR_REVIEW",
                        reviewer_name=rev_name,
                        comments=rev_comments or "Returned for further legal verification.",
                        official_url=edited_url.strip(),
                        jurisdiction=edited_jur,
                        commencement_date=edited_comm,
                        effective_from=edited_eff_from,
                        effective_to=edited_eff_to,
                        checks=checks_payload,
                    )
                    st.warning("Source returned to NEEDS_REVIEW (excluded from verified RAG retrieval).")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Action failed: {exc}")

            if b3.button("🚫 Reject (UNOFFICIAL_REJECTED)", key=f"btn_reject_{sel_src_id}"):
                try:
                    LegalRAGService.review_legal_source(
                        source_id=sel_src_id,
                        decision="REJECT",
                        reviewer_name=rev_name,
                        comments=rev_comments or "Rejected as unofficial or unverified.",
                        official_url=edited_url.strip(),
                        jurisdiction=edited_jur,
                        commencement_date=edited_comm,
                        effective_from=edited_eff_from,
                        effective_to=edited_eff_to,
                        checks=checks_payload,
                    )
                    st.error("Source marked as UNOFFICIAL_REJECTED (excluded from RAG retrieval).")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Action failed: {exc}")

            if b4.button("⚠️ Mark Outdated (OUTDATED)", key=f"btn_outdated_{sel_src_id}"):
                try:
                    LegalRAGService.review_legal_source(
                        source_id=sel_src_id,
                        decision="MARK_OUTDATED",
                        reviewer_name=rev_name,
                        comments=rev_comments or "Marked outdated / superseded.",
                        official_url=edited_url.strip(),
                        jurisdiction=edited_jur,
                        commencement_date=edited_comm,
                        effective_from=edited_eff_from,
                        effective_to=edited_eff_to,
                        checks=checks_payload,
                    )
                    st.warning("Source marked as OUTDATED (excluded from RAG retrieval).")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Action failed: {exc}")

            # Verification History Timeline
            raw_hist = sel_src.get("verification_history")
            with st.expander("🕒 Verification History (Preserved Audit Trail)", expanded=False):
                if raw_hist:
                    try:
                        hist_items = json.loads(raw_hist)
                    except Exception:
                        hist_items = []
                    if hist_items:
                        for h in reversed(hist_items):
                            st.markdown(
                                f"- **{h.get('timestamp')}** | Reviewer: `{h.get('reviewer')}` | "
                                f"Decision: `{h.get('decision')}` (`{h.get('previous_status')}` → `{h.get('new_status')}`)  \n"
                                f"  Jurisdiction: `{h.get('jurisdiction', 'N/A')}` | Effective: `{h.get('effective_from', 'N/A')}` → `{h.get('effective_to') or 'Present'}`  \n"
                                f"  Comments: {h.get('comments') or '—'}"
                            )
                    else:
                        st.caption("No prior human verification decisions recorded.")
                else:
                    st.caption("No prior human verification decisions recorded.")

    # -------------------------------------------------------------------------
    # TAB 4: INGEST LEGAL DOCUMENT
    # -------------------------------------------------------------------------
    with tab_ingest:
        st.markdown("#### 📤 Upload & Ingest Legal Source (PDF / TXT)")
        st.caption("Supports Tamil, English, and Bilingual digital or scanned legal documents. Official government URLs are verified against authoritative domains.")

        up_file = st.file_uploader("Upload Legal Document (.pdf or .txt)", type=["pdf", "txt"], key="kb_upload_file")
        ic1, ic2 = st.columns(2)
        with ic1:
            in_title = st.text_input("Source Title", placeholder="e.g., TN Registration Rule 55A Gazette Notification", key="in_title")
            in_act = st.text_input("Act / Rule Name", placeholder="e.g., Tamil Nadu Registration Rules", key="in_act")
            in_jur = st.selectbox("Jurisdiction", ["Tamil Nadu", "Central"], key="in_jur")
            in_cat = st.selectbox("Category", ["Act", "Rules", "Government Order", "Gazette Notification"], key="in_cat")
        with ic2:
            in_url = st.text_input("Official Source URL", placeholder="https://www.indiacode.nic.in/...", key="in_url")
            in_pub = st.text_input("Official Publisher", placeholder="e.g., Tamil Nadu Government Gazette", key="in_pub")
            in_eff = st.text_input("Effective From (YYYY-MM-DD)", placeholder="2022-08-16", key="in_eff")
            in_stat = st.selectbox("Legal Status", ["ENACTED_OPERATIVE", "AMENDED", "DRAFT_NOT_OPERATIVE"], key="in_stat")

        if st.button("⚡ Ingest & Index Legal Document", type="primary", key="btn_ingest_kb"):
            if not up_file or not in_title.strip() or not in_act.strip():
                st.warning("Please upload a file and provide Source Title and Act / Rule Name.")
            else:
                with st.spinner("Extracting text (with OCR fallback if scanned), chunking by legal hierarchy, and indexing..."):
                    res = LegalRAGService.ingest_legal_document(
                        filename=up_file.name,
                        file_bytes=up_file.read(),
                        title=in_title.strip(),
                        act_name=in_act.strip(),
                        jurisdiction=in_jur,
                        category=in_cat,
                        source_url=in_url.strip() or None,
                        official_publisher=in_pub.strip() or None,
                        effective_from=in_eff.strip() or None,
                        legal_status=in_stat,
                    )
                st.success(f"Ingested '{res['title']}' — {res.get('chunks_indexed', 0)} chunks indexed (Verification: {res['verification_status']}).")
                st.rerun()
