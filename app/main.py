"""Main Streamlit application entrypoint for AI Legal Property Document Analyzer – Tamil Nadu.
Phase 1: Application Foundation.
"""

import sys
from pathlib import Path

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import streamlit as st
from app.config import APP_NAME
from app.database.init_db import init_database
from app.modules.dashboard import render_dashboard
from app.modules.property_management import render_property_management
from app.modules.document_upload import render_document_upload
from app.modules.document_repository import render_document_repository
from app.modules.document_processing import render_document_processing
from app.modules.document_translation import render_document_translation
from app.modules.property_data_extraction import render_property_data_extraction
from app.modules.ownership_chain_analysis import render_ownership_chain_analysis
from app.modules.legal_knowledge_base import render_legal_knowledge_base
from app.modules.legal_validity_assessment import render_legal_validity_assessment
from app.modules.government_record_verification import render_government_record_verification
from app.modules.legal_risk_assessment import render_legal_risk_assessment
from app.modules.final_due_diligence_report import render_final_due_diligence_report
from app.modules.system_validation_dashboard import render_system_validation_dashboard
from app.modules.settings import render_settings
from app.services.auth_service import ALL_PORTAL_PAGES, AuthService
from app.services.property_service import PropertyService
from app.services.document_service import DocumentService
from app.utils.helpers import format_readable_datetime


def apply_custom_styling():
    """Inject classic, formal Tamil Nadu Government-inspired LegalTech portal CSS styling."""
    st.markdown(
        """
        <style>
            /* Main container typography and cream/white background */
            .stApp, .main {
                background-color: #FAF8F3;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
                color: #0F172A;
            }

            /* Metric cards styling */
            div[data-testid="stMetric"] {
                background-color: #FFFFFF;
                border: 1px solid #D9D2C5;
                border-top: 3px solid #C8A24A;
                padding: 14px 16px;
                border-radius: 4px;
                box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
            }
            div[data-testid="stMetricLabel"] {
                color: #1B2A4A;
                font-size: 12px;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.45px;
            }
            div[data-testid="stMetricValue"] {
                color: #0F172A;
                font-family: Georgia, "Times New Roman", serif;
                font-size: 26px;
                font-weight: 700;
            }

            /* Buttons */
            .stButton>button {
                border-radius: 4px;
                font-weight: 600;
                border: 1px solid #C8A24A;
                transition: background-color 0.15s ease, border-color 0.15s ease;
            }
            .stButton>button[kind="primary"] {
                background-color: #5C0A1E;
                color: #FFFFFF;
                border-color: #5C0A1E;
            }
            .stButton>button[kind="primary"]:hover {
                background-color: #4A0817;
                border-color: #D4AF37;
            }

            /* Classic Navy Sidebar with Gold Accent */
            section[data-testid="stSidebar"] {
                background-color: #132238;
                border-right: 2px solid #C8A24A;
            }
            section[data-testid="stSidebar"] * {
                color: #F8FAFC !important;
            }
            section[data-testid="stSidebar"] hr {
                border-color: #2B3F5C !important;
            }
            section[data-testid="stSidebar"] .stRadio label {
                padding: 6px 10px;
                border-radius: 4px;
            }

            /* Formal Headers */
            h1, h2, h3 {
                color: #1B2A4A;
                font-family: Georgia, "Times New Roman", serif;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def initialize_app():
    """One-time startup initialization for database and session state."""
    if "db_initialized" not in st.session_state:
        init_database()
        st.session_state["db_initialized"] = True

    if "nav_page" not in st.session_state:
        st.session_state["nav_page"] = "Dashboard"


def _render_login_gate():
    """Render secure authentication portal before granting access to workspace modules."""
    st.markdown(
        """
        <div style="
            max-width: 560px;
            margin: 24px auto 18px auto;
            background-color: #5C0A1E;
            border-bottom: 4px solid #D4AF37;
            border-radius: 4px;
            padding: 20px 24px;
            color: #FFFFFF;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.14);
        ">
            <div style="font-size: 11px; letter-spacing: 1px; color: #F3E5AB; text-transform: uppercase;">
                Controlled Pilot Access · Role-Based Security Enabled
            </div>
            <h1 style="margin: 6px 0 4px 0; font-family: Georgia, serif; font-size: 24px; color: #FFFFFF;">
                LEGAL DOCUMENT ANALYZER
            </h1>
            <div style="font-size: 13.5px; color: #F8FAFC;">
                Tamil Nadu Property Document Due Diligence &amp; Verification System
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, center_col, _ = st.columns([1, 1.5, 1])
    with center_col:
        if st.session_state.pop("session_expired_notice", False):
            st.warning("Your session has expired or been revoked. Please sign in again.")

        with st.form("portal_login_form"):
            st.subheader("Authorized Officer / User Sign In")
            email = st.text_input("Email Address", placeholder="officer@tnlegal.gov.in", key="login_email")
            password = st.text_input("Password", type="password", key="login_password")
            submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)

            if submitted:
                auth_info, err_msg = AuthService.authenticate_user(email, password)
                if auth_info:
                    st.session_state["session_token"] = auth_info["session_token"]
                    st.session_state["auth_user"] = {
                        "user_id": auth_info["user_id"],
                        "name": auth_info["name"],
                        "email": auth_info["email"],
                        "role": auth_info["role"],
                        "expires_at": auth_info["expires_at"],
                    }
                    st.session_state["nav_page"] = "Dashboard"
                    st.session_state["_synced_nav_page"] = "Dashboard"
                    st.rerun()
                else:
                    st.error(err_msg)

        st.caption(
            "Independent AI-assisted due-diligence portal (not an official Government of Tamil Nadu service). "
            "All logins, file downloads, and access denials are cryptographically audited."
        )


def main():
    """Main application layout and router with mandatory session authentication & RBAC."""
    st.set_page_config(
        page_title="LEGAL DOCUMENT ANALYZER – Tamil Nadu Property Due Diligence",
        page_icon="⚖️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    initialize_app()
    apply_custom_styling()

    # Validate active server session on every request
    token = st.session_state.get("session_token")
    validated_user = AuthService.validate_session(token) if token else None
    if token and not validated_user:
        # Clear expired/revoked session cleanly
        st.session_state.pop("session_token", None)
        st.session_state.pop("auth_user", None)
        st.session_state["session_expired_notice"] = True

    if not validated_user:
        _render_login_gate()
        return

    st.session_state["auth_user"] = validated_user
    current_uid = validated_user["user_id"]
    current_role = validated_user["role"]
    allowed_pages = AuthService.get_allowed_pages(current_role)

    # Sidebar Branding
    with st.sidebar:
        st.markdown(
            """
            <div style="padding: 10px 0 14px 0; border-bottom: 2px solid #C8A24A; margin-bottom: 12px;">
                <div style="font-family: Georgia, 'Times New Roman', serif; font-size: 15px; font-weight: 700; color: #FFFFFF; line-height: 1.25; letter-spacing: 0.4px;">
                    LEGAL DOCUMENT ANALYZER
                </div>
                <div style="font-size: 11px; color: #E2D5A7; margin-top: 3px; line-height: 1.3;">
                    Tamil Nadu Property Document Due Diligence &amp; Verification System
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Authenticated Session Card & Logout
        st.markdown(
            f"""
            <div style="background:#1B2F4A;border:1px solid #C8A24A;border-radius:4px;padding:8px 10px;margin-bottom:10px;font-size:12px;">
                <div style="font-weight:700;color:#FFFFFF;">{validated_user['name']}</div>
                <div style="color:#F3E5AB;font-size:11px;">Role: <strong>{current_role}</strong></div>
                <div style="color:#CBD5E1;font-size:10px;">Expires: {format_readable_datetime(validated_user.get('expires_at'))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Sign Out", key="btn_sidebar_logout", use_container_width=True):
            AuthService.revoke_session(token, user_id=current_uid)
            st.session_state.pop("session_token", None)
            st.session_state.pop("auth_user", None)
            st.rerun()

        st.markdown("---")

        nav_options = [p for p in ALL_PORTAL_PAGES if p in allowed_pages]

        # Sync navigation state cleanly across sidebar radio & programmatic quick-action redirects
        current_nav = st.session_state.get("nav_page", "Dashboard")
        if current_nav not in nav_options:
            current_nav = "Dashboard"

        if current_nav != st.session_state.get("_synced_nav_page"):
            st.session_state["sidebar_nav_radio"] = current_nav
            st.session_state["_synced_nav_page"] = current_nav

        nav_index = nav_options.index(current_nav)

        selected_page = st.radio(
            "Navigation",
            options=nav_options,
            index=nav_index,
            key="sidebar_nav_radio",
            label_visibility="collapsed",
        )

        if selected_page != st.session_state.get("nav_page"):
            st.session_state["nav_page"] = selected_page
            st.session_state["_synced_nav_page"] = selected_page

        st.markdown("---")

        # Quick stats footer in sidebar (scoped for Standard User)
        try:
            scoped_props = PropertyService.get_all_properties(
                acting_user_id=current_uid, acting_role=current_role
            )
            prop_count = len(scoped_props)
            doc_count = sum(len(p.documents) for p in scoped_props)
            st.markdown(
                f"""
                <div style="font-size: 12px; color: #94A3B8; line-height: 1.6;">
                    <strong>Active Records:</strong><br/>
                    • Properties: <span style="color: #38BDF8; font-weight: 600;">{prop_count}</span><br/>
                    • Documents: <span style="color: #38BDF8; font-weight: 600;">{doc_count}</span><br/>
                    • Jurisdiction: <span style="color: #A3E635;">Tamil Nadu (38 Dists)</span><br/>
                    • Access Mode: <span style="color: #E2E8F0;">{current_role}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        except Exception:
            pass

        st.markdown("---")
        st.markdown(
            """
            <div style="font-size: 11px; color: #64748B; line-height: 1.4;">
                🔒 Untrusted input sandbox active.<br/>
                SHA-256 cryptographic hashing enabled.
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Main Area Router with Role-Based Access Enforcement
    active_page = st.session_state.get("nav_page", "Dashboard")
    if not AuthService.is_page_allowed(current_role, active_page):
        st.error(f"Access Denied: Role '{current_role}' is not permitted to open '{active_page}'.")
        return

    if active_page == "Dashboard":
        render_dashboard()
    elif active_page == "Property Management":
        render_property_management()
    elif active_page == "Upload Documents":
        render_document_upload()
    elif active_page == "Document Repository":
        render_document_repository()
    elif active_page == "Document Processing":
        render_document_processing()
    elif active_page == "Document Translation":
        render_document_translation()
    elif active_page == "Property Data Extraction":
        render_property_data_extraction()
    elif active_page == "Ownership Chain Analysis":
        render_ownership_chain_analysis()
    elif active_page == "Legal Knowledge Base & Research":
        render_legal_knowledge_base()
    elif active_page == "Legal Validity & Authenticity":
        render_legal_validity_assessment()
    elif active_page == "Government Record Verification":
        render_government_record_verification()
    elif active_page == "Legal Risk & Fraud Assessment":
        render_legal_risk_assessment()
    elif active_page == "Final Due-Diligence Report":
        render_final_due_diligence_report()
    elif active_page == "Validation & Security Audit":
        render_system_validation_dashboard()
    elif active_page == "Settings":
        render_settings()
    else:
        render_dashboard()


if __name__ == "__main__":
    main()
