"""
Phase 11 Testing, Validation, Security Audit & Deployment Readiness Dashboard.
Displays the 6 validation reports (Functional, Regression, Security Audit, AI Evaluation,
Performance, Known Limitations) with structured defect/evidence tables and non-destructive probes.
"""

import json
import pandas as pd
import streamlit as st

from app.services.validation import REPORT_CATEGORIES, SystemValidationService


def render_system_validation_dashboard():
    """Render the Phase 11 System Validation & Security Audit Dashboard."""
    st.title("🛡️ System Validation, Security Audit & Readiness (Phase 11)")
    st.caption(
        "End-to-End Verification, Security Hardening Checks, AI Safety Evaluation, "
        "SQLite Integrity & Concurrency Benchmarks, and Honest Deployment Readiness Assessment."
    )

    col_btn1, col_btn2, col_info = st.columns([2, 2, 4])
    with col_btn1:
        run_probes = st.button("🔍 Run Live Security & Integrity Audit", type="primary", use_container_width=True)
    with col_btn2:
        refresh_view = st.button("🔄 Reload Saved Snapshot", use_container_width=True)

    snapshot = SystemValidationService.load_latest_snapshot()
    if run_probes or (snapshot is None and not refresh_view):
        rows = SystemValidationService.run_live_security_and_integrity_probes()
        existing_pytest = (snapshot or {}).get("pytest_summary", {})
        if existing_pytest and snapshot:
            # Preserve previously merged pytest suite records alongside freshly executed live probes
            live_ids = {r["Test ID"] for r in rows}
            preserved = [r for r in snapshot.get("records", []) if r.get("Test ID") not in live_ids]
            rows = rows + preserved
        snapshot = SystemValidationService.save_snapshot(rows, pytest_summary=existing_pytest)
        if run_probes:
            st.success("Live non-destructive security, integrity, and AI safety checks completed.")

    if not snapshot:
        st.info("No validation snapshot found yet. Click 'Run Live Security & Integrity Audit' above.")
        return

    summary = snapshot.get("summary", {})
    readiness = summary.get("readiness", "READY FOR FURTHER VALIDATION")
    reason = summary.get("readiness_reason", "")
    pytest_sum = snapshot.get("pytest_summary", {})

    # Readiness Banner
    if readiness == "NOT READY FOR DEPLOYMENT":
        st.error(f"🚨 **Deployment Readiness: {readiness}** — {reason}")
    elif readiness == "READY FOR CONTROLLED PILOT":
        st.warning(f"🟡 **Deployment Readiness: {readiness}** — {reason}")
    else:
        st.success(f"🟢 **Deployment Readiness: {readiness}** — {reason}")

    # KPI Summary Cards
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Checks", summary.get("total_checks", 0))
    c2.metric("Passed", summary.get("passed", 0))
    c3.metric("Failed", summary.get("failed", 0))
    c4.metric("Blocked / External", summary.get("blocked", 0))
    c5.metric(
        "Pytest Regression",
        f"{pytest_sum.get('passed', 'Run CLI')} / {pytest_sum.get('total', '-')}" if pytest_sum else "Not synced",
    )

    st.caption(f"Last Updated: `{snapshot.get('generated_at', 'N/A')}`")

    # Download buttons
    dl_col1, dl_col2, _ = st.columns([2, 2, 4])
    with dl_col1:
        st.download_button(
            "⬇️ Download Full Report (Markdown)",
            data=SystemValidationService.generate_markdown_report(snapshot).encode("utf-8"),
            file_name="phase11_validation_security_report.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with dl_col2:
        st.download_button(
            "⬇️ Download Full Report (JSON)",
            data=json.dumps(snapshot, indent=2, ensure_ascii=False).encode("utf-8"),
            file_name="phase11_validation_security_report.json",
            mime="application/json",
            use_container_width=True,
        )

    st.divider()

    # 6 Required Report Tabs
    tabs = st.tabs(REPORT_CATEGORIES)
    all_records = snapshot.get("records", [])

    for tab, category in zip(tabs, REPORT_CATEGORIES):
        with tab:
            cat_rows = [r for r in all_records if r.get("Category") == category]
            st.subheader(category)
            if not cat_rows:
                st.info(
                    f"No entries recorded for '{category}' yet. Run `pytest tests/test_phase11_e2e_and_security.py` "
                    "to populate automated test suite records into the validation snapshot."
                )
                continue

            df = pd.DataFrame(cat_rows)[
                [
                    "Test ID",
                    "Module",
                    "Test Scenario",
                    "Expected Result",
                    "Actual Result",
                    "Status",
                    "Severity",
                    "Defect Details",
                    "Evidence / Logs",
                    "Fix Status",
                ]
            ]
            st.dataframe(df, use_container_width=True, hide_index=True)
