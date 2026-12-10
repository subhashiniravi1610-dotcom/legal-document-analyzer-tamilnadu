"""Dashboard Module – Classic Government-Inspired Portal UI.
Displays overview summary metrics, quick actions, dynamic property register,
recent activity feed, 16 document categories, and legal safeguards footer.
"""

import base64
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st

from app.config import BASE_DIR
from app.database.connection import get_db_session
from app.database.models import (
    DueDiligenceReport,
    GovernmentVerification,
    Property,
    PropertyRiskAssessment,
)
from app.services.audit_service import AuditService
from app.services.document_service import DocumentService
from app.services.property_service import PropertyService
from app.utils.constants import DOCUMENT_CATEGORY_DETAILS
from app.utils.helpers import format_readable_datetime


ASSETS_DIR = BASE_DIR / "app" / "assets"


def _resolve_asset_data_uri(stem_name: str, placeholder_name: str) -> Tuple[Optional[str], bool]:
    """Load an official asset or local placeholder as base64 data URI with safe fallback."""
    if ASSETS_DIR.is_dir():
        for ext in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
            candidate = ASSETS_DIR / f"{stem_name}{ext}"
            if candidate.is_file():
                mime = "image/svg+xml" if ext == ".svg" else f"image/{'jpeg' if ext in ('.jpg', '.jpeg') else ext.lstrip('.')}"
                b64 = base64.b64encode(candidate.read_bytes()).decode("ascii")
                return f"data:{mime};base64,{b64}", False

        placeholder = ASSETS_DIR / placeholder_name
        if placeholder.is_file():
            b64 = base64.b64encode(placeholder.read_bytes()).decode("ascii")
            return f"data:image/png;base64,{b64}", True

    return None, True


def _fetch_portal_dashboard_state() -> Dict[str, Any]:
    """Dynamically query SQLite for property register rows, verification summary, and risk metrics."""
    auth_user = st.session_state.get("auth_user") or {}
    uid = auth_user.get("user_id")
    role = auth_user.get("role")

    prop_service = PropertyService()
    doc_service = DocumentService()

    properties = prop_service.get_all_properties(acting_user_id=uid, acting_role=role)
    if role == "Standard User":
        total_docs = sum(len(p.documents) for p in properties)
        prop_stats = {
            "total_properties": len(properties),
            "districts_count": len({p.district for p in properties if p.district}),
        }
        category_counts = {cat: 0 for cat in DOCUMENT_CATEGORY_DETAILS}
        for p in properties:
            for d in p.documents:
                if d.document_category in category_counts:
                    category_counts[d.document_category] += 1
    else:
        prop_stats = prop_service.get_summary_metrics()
        total_docs = doc_service.get_total_document_count()
        category_counts = doc_service.get_document_category_distribution()

    recent_logs = AuditService.get_recent_logs(limit=10)
    if role == "Standard User" and uid is not None:
        recent_logs = [item for item in recent_logs if item.get("user_id") == uid]

    prop_ref_by_id: Dict[int, str] = {p.property_id: p.property_reference for p in properties}

    latest_gov_by_prop: Dict[int, str] = {}
    gov_total = 0
    gov_verified_cnt = 0
    gov_pending_cnt = 0

    latest_risk_by_prop: Dict[int, str] = {}
    risk_assessed_props = 0
    critical_high_cnt = 0

    latest_report_by_prop: Dict[int, str] = {}

    with get_db_session() as session:
        gov_rows = (
            session.query(GovernmentVerification)
            .order_by(GovernmentVerification.verification_id.desc())
            .all()
        )
        gov_total = len(gov_rows)
        for gv in gov_rows:
            st_val = (gv.verification_status or "PENDING").upper()
            if "OFFICIAL_VERIFIED" in st_val or "MATCH" in st_val:
                gov_verified_cnt += 1
            else:
                gov_pending_cnt += 1
            if gv.property_id not in latest_gov_by_prop:
                latest_gov_by_prop[gv.property_id] = gv.verification_status or "VERIFICATION_PENDING"

        risk_rows = (
            session.query(PropertyRiskAssessment)
            .order_by(PropertyRiskAssessment.risk_assessment_id.desc())
            .all()
        )
        for ra in risk_rows:
            if ra.property_id not in latest_risk_by_prop:
                cat = ra.overall_risk_category or "PENDING"
                latest_risk_by_prop[ra.property_id] = cat
                risk_assessed_props += 1
                if "CRITICAL" in cat.upper() or "HIGH" in cat.upper():
                    critical_high_cnt += 1

        report_rows = (
            session.query(DueDiligenceReport)
            .order_by(DueDiligenceReport.report_id.desc())
            .all()
        )
        for rep in report_rows:
            if rep.property_id not in latest_report_by_prop:
                latest_report_by_prop[rep.property_id] = (
                    f"v{rep.report_version} ({rep.overall_risk_category})"
                )

    return {
        "prop_stats": prop_stats,
        "total_docs": total_docs,
        "category_counts": category_counts,
        "properties": properties,
        "prop_ref_by_id": prop_ref_by_id,
        "recent_logs": recent_logs,
        "gov_summary": {
            "total_records": gov_total,
            "verified_count": gov_verified_cnt,
            "pending_count": gov_pending_cnt,
            "latest_by_prop": latest_gov_by_prop,
        },
        "risk_summary": {
            "assessed_properties": risk_assessed_props,
            "critical_high_count": critical_high_cnt,
            "latest_by_prop": latest_risk_by_prop,
        },
        "latest_report_by_prop": latest_report_by_prop,
    }


def _render_portal_header() -> None:
    """Render the formal Tamil Nadu Government-inspired header with safe image fallbacks."""
    emblem_uri, emblem_is_placeholder = _resolve_asset_data_uri("tn_emblem", "tn_emblem_placeholder.png")
    portrait_uri, _ = _resolve_asset_data_uri("cm_portrait", "cm_portrait_placeholder.png")

    if emblem_uri:
        emblem_bg = "#4A0817" if emblem_is_placeholder else "#FFFFFF"
        emblem_radius = "4px" if emblem_is_placeholder else "50%"
        left_html = (
            f'<img src="{emblem_uri}" alt="Tamil Nadu Government Emblem" '
            f'style="width:76px;height:76px;object-fit:contain;border-radius:{emblem_radius};'
            f'border:1.5px solid #D4AF37;background:{emblem_bg};padding:3px;" />'
        )
    else:
        left_html = (
            '<div style="width:76px;height:76px;border:1.5px solid #D4AF37;border-radius:4px;'
            'background:#4A0817;color:#F5E098;display:flex;align-items:center;justify-content:center;'
            'text-align:center;font-size:10px;font-weight:700;line-height:1.25;padding:4px;">'
            "EMBLEM<br/>PLACEHOLDER</div>"
        )

    if portrait_uri:
        right_html = (
            f'<img src="{portrait_uri}" alt="Chief Minister Portrait Placeholder" '
            'style="width:70px;height:82px;object-fit:cover;border-radius:4px;border:1.5px solid #D4AF37;background:#4A0817;" />'
        )
    else:
        right_html = (
            '<div style="width:70px;height:82px;border:1.5px solid #D4AF37;border-radius:4px;'
            'background:#4A0817;color:#F5E098;display:flex;align-items:center;justify-content:center;'
            'text-align:center;font-size:10px;font-weight:700;line-height:1.25;padding:4px;">'
            "CM PORTRAIT<br/>PLACEHOLDER</div>"
        )

    st.markdown(
        f"""
        <div style="
            background-color: #5C0A1E;
            border: 1px solid #3F0614;
            border-bottom: 4px solid #D4AF37;
            border-radius: 4px;
            padding: 18px 24px;
            margin-bottom: 22px;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.12);
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 20px;
            flex-wrap: wrap;
        ">
            <div style="display:flex; align-items:center; gap:18px; flex:1 1 380px;">
                <div style="flex-shrink:0;">{left_html}</div>
                <div>
                    <div style="
                        font-size: 11px;
                        letter-spacing: 1.2px;
                        text-transform: uppercase;
                        color: #F3E5AB;
                        font-weight: 600;
                        margin-bottom: 4px;
                    ">
                        INDEPENDENT AI-ASSISTED DUE DILIGENCE PORTAL · NOT AN OFFICIAL GOVERNMENT WEBSITE
                    </div>
                    <h1 style="
                        margin: 0;
                        font-family: Georgia, 'Times New Roman', serif;
                        font-size: 27px;
                        font-weight: 700;
                        color: #FFFFFF;
                        letter-spacing: 0.6px;
                        line-height: 1.2;
                    ">
                        LEGAL DOCUMENT ANALYZER
                    </h1>
                    <p style="
                        margin: 5px 0 0 0;
                        font-size: 14.5px;
                        color: #F8FAFC;
                        font-weight: 400;
                        letter-spacing: 0.2px;
                    ">
                        Tamil Nadu Property Document Due Diligence &amp; Verification System
                    </p>
                </div>
            </div>
            <div style="flex-shrink:0; text-align:center;">
                {right_html}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_overview_card(col, icon_text: str, title: str, value_text: str, subtitle: str) -> None:
    """Render a consistent classic rectangular overview summary card."""
    with col:
        st.markdown(
            f"""
            <div style="
                background-color: #FFFFFF;
                border: 1px solid #D9D2C5;
                border-top: 3px solid #C8A24A;
                border-radius: 4px;
                padding: 16px 18px;
                height: 148px;
                box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
                display: flex;
                flex-direction: column;
                justify-content: space-between;
            ">
                <div style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
                    <span style="
                        font-size: 12px;
                        font-weight: 700;
                        text-transform: uppercase;
                        letter-spacing: 0.5px;
                        color: #1B2A4A;
                    ">{title}</span>
                    <span style="
                        font-size: 16px;
                        color: #5C0A1E;
                        font-weight: 700;
                    ">{icon_text}</span>
                </div>
                <div style="
                    font-family: Georgia, 'Times New Roman', serif;
                    font-size: 26px;
                    font-weight: 700;
                    color: #0F172A;
                    margin: 8px 0 4px 0;
                    line-height: 1.15;
                ">{value_text}</div>
                <div style="font-size: 12px; color: #475569; line-height: 1.35;">
                    {subtitle}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _render_section_heading(title: str, subtitle: str = "") -> None:
    """Render a formal section heading with traditional gold bottom rule."""
    sub_html = f'<div style="font-size:12.5px;color:#475569;margin-top:2px;">{subtitle}</div>' if subtitle else ""
    st.markdown(
        f"""
        <div style="
            border-bottom: 2px solid #C8A24A;
            padding-bottom: 6px;
            margin: 22px 0 14px 0;
        ">
            <h2 style="
                margin: 0;
                font-family: Georgia, 'Times New Roman', serif;
                font-size: 19px;
                font-weight: 700;
                color: #1B2A4A;
            ">{title}</h2>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_dashboard() -> None:
    """Render the redesigned classic government-inspired Legal Document Analyzer dashboard."""
    _render_portal_header()
    data = _fetch_portal_dashboard_state()

    prop_stats = data["prop_stats"]
    total_props = prop_stats.get("total_properties", 0)
    districts_count = prop_stats.get("districts_count", 0)
    total_docs = data["total_docs"]
    gov = data["gov_summary"]
    risk = data["risk_summary"]
    properties = data["properties"]
    category_counts = data["category_counts"]
    recent_logs = data["recent_logs"]
    prop_ref_by_id = data["prop_ref_by_id"]
    latest_report_by_prop = data["latest_report_by_prop"]

    # -------------------------------------------------------------------------
    # 1. DASHBOARD OVERVIEW (4 SUMMARY CARDS)
    # -------------------------------------------------------------------------
    _render_section_heading("Dashboard Overview", "Live repository, verification, and due-diligence status")
    c1, c2, c3, c4 = st.columns(4)

    _render_overview_card(
        c1,
        "&#9878;",
        "Total Properties",
        str(total_props),
        f"Covering {districts_count} Tamil Nadu district(s)",
    )
    _render_overview_card(
        c2,
        "&#128196;",
        "Documents Uploaded",
        str(total_docs),
        f"Across {sum(1 for v in category_counts.values() if v > 0)} active of 16 categories",
    )

    if gov["total_records"] == 0:
        gov_val = "Pending"
        gov_sub = "No official verification runs recorded yet"
    else:
        gov_val = f"{gov['verified_count']} / {gov['total_records']}"
        gov_sub = f"Verified/Matched: {gov['verified_count']} | Pending/Review: {gov['pending_count']}"

    _render_overview_card(
        c3,
        "&#10004;",
        "Government Verification Status",
        gov_val,
        gov_sub,
    )

    if risk["assessed_properties"] == 0:
        risk_val = "0 Assessed"
        risk_sub = "Run Risk Assessment on registered properties"
    else:
        risk_val = f"{risk['assessed_properties']} Assessed"
        risk_sub = f"{risk['critical_high_count']} Critical/High Risk flagged"

    _render_overview_card(
        c4,
        "&#9888;",
        "Property Risk Assessments",
        risk_val,
        risk_sub,
    )

    # -------------------------------------------------------------------------
    # 2. QUICK ACTIONS (9 NAVIGATION BUTTONS)
    # -------------------------------------------------------------------------
    _render_section_heading("Quick Actions", "Direct access to property registration, analysis, verification, and reporting modules")

    from app.services.auth_service import AuthService

    auth_user = st.session_state.get("auth_user") or {}
    current_role = auth_user.get("role")
    all_quick_actions = [
        ("Register Property", "Property Management", "Create New", True),
        ("Upload Documents", "Upload Documents", None, False),
        ("Document Repository", "Document Repository", None, False),
        ("Ownership Chain Analysis", "Ownership Chain Analysis", None, False),
        ("Legal Research", "Legal Knowledge Base & Research", None, False),
        ("Government Record Verification", "Government Record Verification", None, False),
        ("Property Risk Assessment", "Legal Risk & Fraud Assessment", None, False),
        ("Due-Diligence Report", "Final Due-Diligence Report", None, False),
        ("System Settings", "Settings", None, False),
    ]
    quick_actions = [
        qa for qa in all_quick_actions
        if not current_role or AuthService.is_page_allowed(current_role, qa[1])
    ]

    for row_start in range(0, len(quick_actions), 3):
        cols = st.columns(3)
        for col, (label, target_page, prop_action, is_primary) in zip(
            cols, quick_actions[row_start : row_start + 3]
        ):
            with col:
                if st.button(
                    label,
                    key=f"qa_{target_page}_{label}",
                    use_container_width=True,
                    type="primary" if is_primary else "secondary",
                ):
                    st.session_state["nav_page"] = target_page
                    if prop_action:
                        st.session_state["prop_action"] = prop_action
                    st.rerun()

    # -------------------------------------------------------------------------
    # 3. PROPERTY MANAGEMENT (PROPERTY REGISTER TABLE + VIEW DETAILS)
    # -------------------------------------------------------------------------
    _render_section_heading("Property Management", "Registered property profiles with jurisdiction, verification, and risk summary")

    if properties:
        # Clean table header row matching formal government register
        st.markdown(
            """
            <div style="
                background-color: #1B2A4A;
                color: #FFFFFF;
                padding: 8px 12px;
                border-radius: 4px 4px 0 0;
                border-bottom: 2px solid #C8A24A;
                font-size: 12px;
                font-weight: 700;
                letter-spacing: 0.3px;
                margin-bottom: 4px;
            ">
                Property Register (Active Records)
            </div>
            """,
            unsafe_allow_html=True,
        )

        col_widths = [1.35, 1.45, 1.25, 0.85, 0.95, 0.55, 1.35, 0.95, 1.3]
        hdr_cols = st.columns(col_widths)
        headers = [
            "Property Reference ID",
            "Property Name",
            "Village",
            "Taluk",
            "District",
            "Docs",
            "Verification Status",
            "Risk Status",
            "Action",
        ]
        for hc, htxt in zip(hdr_cols, headers):
            hc.markdown(
                f"<div style='font-size:12px;font-weight:700;color:#1B2A4A;padding:4px 0;border-bottom:1px solid #C8A24A;'>{htxt}</div>",
                unsafe_allow_html=True,
            )

        for idx, p in enumerate(properties):
            v_raw = gov["latest_by_prop"].get(p.property_id, "VERIFICATION_PENDING")
            r_raw = risk["latest_by_prop"].get(p.property_id, "NOT_ASSESSED")
            v_status = v_raw.replace("_", " ").title()
            r_status = r_raw.replace("_", " ").title()
            row_cols = st.columns(col_widths)
            row_vals = [
                p.property_reference,
                p.property_name,
                p.village or "-",
                p.taluk or "-",
                p.district,
                str(len(p.documents)),
                v_status,
                r_status,
            ]
            for rc, val in zip(row_cols[:-1], row_vals):
                rc.markdown(
                    f"<div style='font-size:12.5px;color:#0F172A;padding:6px 0;line-height:1.35;'>{val}</div>",
                    unsafe_allow_html=True,
                )
            with row_cols[-1]:
                if st.button("View Details", key=f"prop_view_{p.property_id}_{idx}", use_container_width=True):
                    sel_lbl = f"{p.property_reference} – {p.property_name} ({p.district})"
                    st.session_state["selected_property_dropdown"] = sel_lbl
                    st.session_state["selected_property_id"] = p.property_id
                    st.session_state["nav_page"] = "Property Management"
                    st.rerun()
    else:
        st.info("No property profiles registered yet. Use 'Register Property' under Quick Actions to add a property.")

    # -------------------------------------------------------------------------
    # 4. RECENT ACTIVITY (FULL-WIDTH READABLE TABLE — NO TEXT CLIPPING)
    # -------------------------------------------------------------------------
    _render_section_heading("Recent Activity", "Audit trail, property references, and assessment/report outcomes")
    if recent_logs:
        activity_rows: List[Dict[str, Any]] = []
        for item in recent_logs:
            ent_type = (item.get("entity_type") or "").upper()
            ent_id = str(item.get("entity_id") or "").strip()
            if ent_type == "PROPERTY" and ent_id.isdigit():
                pid = int(ent_id)
                prop_ref = prop_ref_by_id.get(pid, f"PROP-{pid}")
                status_label = latest_report_by_prop.get(pid) or latest_risk_by_prop_text(
                    risk["latest_by_prop"].get(pid), gov["latest_by_prop"].get(pid)
                )
            else:
                prop_ref = f"{ent_type}:{ent_id}" if ent_id else (ent_type or "-")
                details_txt = (item.get("details") or "").strip()
                status_label = details_txt[:95] + ("..." if len(details_txt) > 95 else "") if details_txt else "Recorded"

            activity_rows.append(
                {
                    "Activity Date & Time": format_readable_datetime(item.get("timestamp")),
                    "Action Performed": str(item.get("action", "")).replace("_", " ").title(),
                    "Property Reference": prop_ref,
                    "Assessment / Report Status": status_label,
                }
            )
        df_logs = pd.DataFrame(activity_rows)
        st.dataframe(
            df_logs,
            column_config={
                "Activity Date & Time": st.column_config.TextColumn("Activity Date & Time", width="medium"),
                "Action Performed": st.column_config.TextColumn("Action Performed", width="medium"),
                "Property Reference": st.column_config.TextColumn("Property Reference", width="medium"),
                "Assessment / Report Status": st.column_config.TextColumn("Assessment / Report Status", width="large"),
            },
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No recent activity recorded yet.")

    # -------------------------------------------------------------------------
    # 5. DOCUMENT CATEGORIES (ALL 16 CATEGORIES — FULL-WIDTH CHART + TABLE)
    # -------------------------------------------------------------------------
    _render_section_heading("Document Categories", "All 16 Tamil Nadu legal deed & revenue record categories")
    cat_rows: List[Dict[str, Any]] = []
    for cat, count in category_counts.items():
        meta = DOCUMENT_CATEGORY_DETAILS.get(cat, {})
        cat_rows.append(
            {
                "Document Category": cat,
                "Tamil Classification": meta.get("tamil", ""),
                "Uploaded Files": int(count),
            }
        )
    df_cats = pd.DataFrame(cat_rows)

    chart_data = df_cats[df_cats["Uploaded Files"] > 0].set_index("Document Category")[["Uploaded Files"]]
    if not chart_data.empty:
        col_chart, col_table = st.columns([1, 1.65])
        with col_chart:
            st.bar_chart(chart_data, color="#5C0A1E", height=320)
        with col_table:
            st.dataframe(
                df_cats,
                column_config={
                    "Document Category": st.column_config.TextColumn("Document Category", width="medium"),
                    "Tamil Classification": st.column_config.TextColumn("Tamil Classification", width="large"),
                    "Uploaded Files": st.column_config.NumberColumn("Uploaded Files", format="%d", width="small"),
                },
                use_container_width=True,
                hide_index=True,
                height=340,
            )
    else:
        st.dataframe(
            df_cats,
            column_config={
                "Document Category": st.column_config.TextColumn("Document Category", width="medium"),
                "Tamil Classification": st.column_config.TextColumn("Tamil Classification", width="large"),
                "Uploaded Files": st.column_config.NumberColumn("Uploaded Files", format="%d", width="small"),
            },
            use_container_width=True,
            hide_index=True,
            height=340,
        )

    # -------------------------------------------------------------------------
    # 6. FORMAL FOOTER & LEGAL DISCLAIMER
    # -------------------------------------------------------------------------
    st.markdown(
        """
        <div style="
            margin-top: 28px;
            background-color: #FFFFFF;
            border: 1px solid #D9D2C5;
            border-top: 3px solid #5C0A1E;
            border-radius: 4px;
            padding: 18px 22px;
            color: #1E293B;
            font-size: 13px;
            line-height: 1.55;
        ">
            <div style="
                font-family: Georgia, 'Times New Roman', serif;
                font-weight: 700;
                font-size: 14px;
                color: #5C0A1E;
                margin-bottom: 6px;
            ">
                LEGAL DOCUMENT ANALYZER – Tamil Nadu Property Document Due Diligence System
            </div>
            <p style="margin: 0 0 8px 0;">
                <strong>Independent Tool Notice:</strong> This is an independent AI-assisted due-diligence software tool and is
                <strong>not an official website or service of the Government of Tamil Nadu</strong>.
            </p>
            <p style="margin: 0; color: #475569;">
                <strong>Official Legal Notice &amp; Scope of Due Diligence:</strong>
                This software provides administrative document management and preliminary due-diligence analysis for Tamil Nadu property records.
                Documents stored in this platform are treated as untrusted user inputs. The application <strong>does not</strong> certify the legal genuineness,
                marketability, encumbrance status, or validity of property title. Formal title opinions must always be obtained from an Advocate
                registered with the Bar Council of Tamil Nadu &amp; Puducherry, accompanied by verified encumbrance searches on TNREGINET and official revenue records.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def latest_risk_by_prop_text(risk_status: Optional[str], gov_status: Optional[str]) -> str:
    """Format concise Assessment / Verification label for Recent Activity rows."""
    parts = []
    if risk_status:
        parts.append(f"Risk: {risk_status}")
    if gov_status:
        parts.append(f"Verif: {gov_status}")
    return " | ".join(parts) if parts else "Processed"
