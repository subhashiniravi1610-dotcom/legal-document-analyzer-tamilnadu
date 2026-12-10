"""Settings and System Diagnostics Module.
Exposes runtime configuration, database health checks, file system diagnostics, and audit configuration.
"""

from pathlib import Path
import streamlit as st
import pandas as pd
from app.config import (
    APP_NAME,
    APP_ENV,
    DATABASE_URL,
    STORAGE_DIR,
    TEMP_PROCESSING_DIR,
    MAX_UPLOAD_SIZE_MB,
    ALLOWED_EXTENSIONS,
    LOG_FILE,
    LOG_LEVEL,
    SESSION_TTL_MINUTES,
    get_database_architecture_assessment,
    get_openai_status_summary,
)
from app.database.connection import get_db_session, engine
from app.database.models import User, Property, Document, AuditLog
from app.services.auth_service import AuthService
from app.services.translation.openai_provider import OpenAITranslationProvider
from app.utils.constants import USER_ROLES


def render_settings():
    """Render Settings, User/Role Admin & Diagnostic View."""
    st.title("⚙️ System Configuration, Users & Diagnostics")
    st.caption("Environment configuration, role-based access administration, and system health status.")

    auth_user = st.session_state.get("auth_user") or {}
    current_role = auth_user.get("role", "Standard User")
    current_uid = auth_user.get("user_id")

    tab_config, tab_users, tab_health, tab_about = st.tabs(
        ["🔧 Configuration", "👥 Users & RBAC", "🏥 Health & Diagnostics", "📖 Architecture & Schema"]
    )

    with tab_config:
        st.subheader("Application Environment Settings")

        oai_stat = get_openai_status_summary()
        cfg_data = [
            {"Parameter": "Application Name", "Value": APP_NAME, "Configured In": ".env / config.py"},
            {"Parameter": "Environment", "Value": APP_ENV, "Configured In": "APP_ENV"},
            {"Parameter": "Database URL", "Value": DATABASE_URL.split("@")[-1], "Configured In": "DATABASE_URL"},
            {"Parameter": "Storage Directory", "Value": str(STORAGE_DIR), "Configured In": "STORAGE_DIR"},
            {"Parameter": "Isolated Temp Workspace", "Value": str(TEMP_PROCESSING_DIR), "Configured In": "TEMP_PROCESSING_DIR"},
            {"Parameter": "Session Expiration (TTL)", "Value": f"{SESSION_TTL_MINUTES} minutes", "Configured In": "SESSION_TTL_MINUTES"},
            {"Parameter": "OpenAI API Key", "Value": "Configured (Hidden)" if oai_stat["api_key_configured"] else "Not Configured", "Configured In": "OPENAI_API_KEY"},
            {"Parameter": "Translation Provider", "Value": oai_stat["translation_provider"], "Configured In": "TRANSLATION_PROVIDER"},
            {"Parameter": "OpenAI Endpoint & Model", "Value": f"{oai_stat['base_url']} ({oai_stat['model']}, temp={oai_stat['temperature']})", "Configured In": ".env"},
            {"Parameter": "Max Upload Size", "Value": f"{MAX_UPLOAD_SIZE_MB} MB", "Configured In": "MAX_UPLOAD_SIZE_MB"},
            {"Parameter": "Allowed Extensions", "Value": ", ".join(ALLOWED_EXTENSIONS).upper(), "Configured In": "ALLOWED_EXTENSIONS"},
            {"Parameter": "Log Level", "Value": LOG_LEVEL, "Configured In": "LOG_LEVEL"},
            {"Parameter": "Log File", "Value": LOG_FILE, "Configured In": "LOG_FILE"},
        ]

        st.dataframe(pd.DataFrame(cfg_data), use_container_width=True, hide_index=True)

        db_eval = get_database_architecture_assessment()
        st.markdown("#### Database Concurrency & PostgreSQL Migration Assessment")
        st.info(
            f"**Active Backend:** `{db_eval['backend']}` (`{db_eval['status']}`) — {db_eval['recommendation']}\n\n"
            "To migrate from SQLite to PostgreSQL for multi-user pilot/production:\n"
            "1. Back up `tn_legal_property.db` and `storage/`.\n"
            "2. Set `DATABASE_URL=postgresql://user:password@host:5432/tn_property_db` in `.env.pilot`.\n"
            "3. Install `psycopg2-binary` and run schema provisioning / migration script (`python start_pilot.py --preflight-only`)."
        )

    with tab_users:
        st.subheader("Role-Based Access Control & User Administration")
        if current_role != "Administrator":
            st.warning("User account administration requires `Administrator` privileges.")
        else:
            users_list = AuthService.list_users(acting_role=current_role)
            st.dataframe(pd.DataFrame(users_list), use_container_width=True, hide_index=True)

            st.markdown("#### Create New Portal Account")
            with st.form("admin_create_user_form"):
                u_name = st.text_input("Full Name")
                u_email = st.text_input("Email Address")
                u_role = st.selectbox("Assign Role", options=USER_ROLES, index=3)
                u_pw = st.text_input("Initial Password (min 8 chars, letters + digits)", type="password")
                if st.form_submit_button("Create User Account", type="primary"):
                    try:
                        created_u = AuthService.create_user(
                            name=u_name,
                            email=u_email,
                            password=u_pw,
                            role=u_role,
                            acting_user_id=current_uid,
                        )
                        st.success(f"Created user '{created_u['email']}' with role '{created_u['role']}'.")
                        st.rerun()
                    except Exception as err:
                        st.error(f"Could not create user: {err}")

            st.markdown("---")
            st.markdown("#### Change Your Password (Pre-Deployment Credential Rotation)")
            with st.form("change_own_password_form"):
                cur_pw = st.text_input("Current Password", type="password", key="chg_cur_pw")
                new_pw = st.text_input("New Password (min 8 chars, letters + digits)", type="password", key="chg_new_pw")
                conf_pw = st.text_input("Confirm New Password", type="password", key="chg_conf_pw")
                if st.form_submit_button("Update Password", type="primary"):
                    if new_pw != conf_pw:
                        st.error("New password and confirmation do not match.")
                    elif current_uid is None:
                        st.error("No active user session found.")
                    else:
                        try:
                            AuthService.change_password(
                                user_id=current_uid,
                                current_password=cur_pw,
                                new_password=new_pw,
                                keep_raw_token=st.session_state.get("session_token"),
                            )
                            st.success("Password updated successfully and older sessions revoked.")
                        except Exception as err:
                            st.error(f"Password update failed: {err}")

    with tab_health:
        st.subheader("System Diagnostic Checks")

        if st.button("🧪 Run Diagnostic Self-Test", type="primary"):
            results = []

            # 1. Database Connection & Read Test
            try:
                with get_db_session() as session:
                    user_count = session.query(User).count()
                    prop_count = session.query(Property).count()
                    doc_count = session.query(Document).count()
                    log_count = session.query(AuditLog).count()
                results.append(
                    {
                        "Subsystem": "Database Connectivity",
                        "Status": "✅ PASS",
                        "Details": f"Connected ({engine.name}). Counts: Users={user_count}, Props={prop_count}, Docs={doc_count}, Logs={log_count}",
                    }
                )
            except Exception as e:
                results.append(
                    {
                        "Subsystem": "Database Connectivity",
                        "Status": "❌ FAIL",
                        "Details": f"Connection error: {str(e)}",
                    }
                )

            # 2. Storage Directory Permissions Test
            try:
                test_file = Path(STORAGE_DIR) / ".perm_check.tmp"
                test_file.write_bytes(b"health_check_payload")
                test_bytes = test_file.read_bytes()
                test_file.unlink()
                if test_bytes == b"health_check_payload":
                    results.append(
                        {
                            "Subsystem": "File Storage (Read/Write)",
                            "Status": "✅ PASS",
                            "Details": f"Storage directory is writable: {STORAGE_DIR}",
                        }
                    )
                else:
                    results.append(
                        {
                            "Subsystem": "File Storage (Read/Write)",
                            "Status": "❌ FAIL",
                            "Details": "Data integrity mismatch during test write.",
                        }
                    )
            except Exception as e:
                results.append(
                    {
                        "Subsystem": "File Storage (Read/Write)",
                        "Status": "❌ FAIL",
                        "Details": f"Storage permission failure: {str(e)}",
                    }
                )

            # 3. Log File Accessibility
            try:
                log_p = Path(LOG_FILE)
                if log_p.exists():
                    results.append(
                        {
                            "Subsystem": "Application Logging",
                            "Status": "✅ PASS",
                            "Details": f"Log file accessible ({log_p.stat().st_size} bytes recorded).",
                        }
                    )
                else:
                    results.append(
                        {
                            "Subsystem": "Application Logging",
                            "Status": "⚠️ WARN",
                            "Details": f"Log file not yet created at {LOG_FILE}",
                        }
                    )
            except Exception as e:
                results.append(
                    {
                        "Subsystem": "Application Logging",
                        "Status": "❌ FAIL",
                        "Details": f"Logging failure: {str(e)}",
                    }
                )

            st.dataframe(pd.DataFrame(results), use_container_width=True, hide_index=True)

        st.markdown("---")
        st.subheader("OpenAI API Connectivity Probe")
        if st.button("Verify OpenAI API Connection", key="btn_verify_openai"):
            with st.spinner("Testing OpenAI endpoint connectivity (minimal request)..."):
                probe = OpenAITranslationProvider().verify_connection()
                if probe.get("ok"):
                    st.success(
                        f"Connected to `{probe.get('base_url')}` using model `{probe.get('model')}` (Reply: `{probe.get('reply')}`)."
                    )
                else:
                    st.error(f"OpenAI connection check failed: {probe.get('error')}")

    with tab_about:
        st.subheader("Data Schema & Table Inventory")
        st.markdown(
            """
            - **`users`**: User identities, credentials, role tracking.
            - **`properties`**: Tamil Nadu revenue details (District, Taluk, Village, Survey, Subdivision, Extent, Owner).
            - **`documents`**: Document storage path, original metadata, category, and SHA-256 integrity hash.
            - **`audit_logs`**: Immutable security and change log tracking user actions.
            """
        )
