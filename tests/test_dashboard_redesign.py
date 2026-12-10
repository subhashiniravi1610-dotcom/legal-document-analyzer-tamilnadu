"""Dashboard visual redesign & authenticated navigation regression tests."""

from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from app.modules.dashboard import _resolve_asset_data_uri
from app.services.auth_service import AuthService
from app.services.property_service import PropertyService


def test_dashboard_redesign_renders_all_sections_and_quick_actions():
    """Verify the redesigned government-style dashboard renders dynamic DB data after real login."""
    try:
        AuthService.create_user(
            name="Dashboard Test Admin",
            email="dash_admin@tnlegal.gov.in",
            password="DashAdmin123",
            role="Administrator",
        )
    except ValueError:
        pass

    PropertyService.create_property(
        {
            "property_name": "Portal Redesign Test Plot",
            "district": "Chennai",
            "taluk": "Mylapore",
            "village": "Adyar",
            "survey_number": "42/1",
            "owner_name": "R. Natarajan",
        }
    )

    app_main = Path(__file__).resolve().parent.parent / "app" / "main.py"
    at = AppTest.from_file(str(app_main), default_timeout=30)
    at.run()
    assert not at.exception

    # Sign in legitimately via portal login form
    at.text_input(key="login_email").set_value("dash_admin@tnlegal.gov.in")
    at.text_input(key="login_password").set_value("DashAdmin123")
    at.button[0].click().run()
    assert not at.exception, f"Dashboard render exception: {at.exception}"

    all_md = "\n".join(m.value for m in at.markdown)
    assert "LEGAL DOCUMENT ANALYZER" in all_md
    assert "Tamil Nadu Property Document Due Diligence &amp; Verification System" in all_md
    assert "Total Properties" in all_md
    assert "Documents Uploaded" in all_md
    assert "Government Verification Status" in all_md
    assert "Property Risk Assessments" in all_md
    assert "not an official website or service of the Government of Tamil Nadu" in all_md
    assert "LEGAL DOCUMENT ANALYZER – Tamil Nadu Property Document Due Diligence System" in all_md

    button_labels = {b.label for b in at.button}
    expected_buttons = {
        "Register Property",
        "Upload Documents",
        "Document Repository",
        "Ownership Chain Analysis",
        "Legal Research",
        "Government Record Verification",
        "Property Risk Assessment",
        "Due-Diligence Report",
        "System Settings",
        "View Details",
    }
    assert expected_buttons.issubset(button_labels), f"Missing buttons: {expected_buttons - button_labels}"

    reg_btn = next(b for b in at.button if b.label == "Register Property")
    reg_btn.click().run()
    assert not at.exception
    assert at.session_state["nav_page"] == "Property Management"


def test_dashboard_asset_fallback_when_missing(tmp_path):
    """Verify missing emblem or portrait image assets fall back gracefully without raising exceptions."""
    with patch("app.modules.dashboard.ASSETS_DIR", tmp_path / "nonexistent_assets"):
        uri, is_placeholder = _resolve_asset_data_uri("tn_emblem", "tn_emblem_placeholder.png")
        assert uri is None
        assert is_placeholder is True
