"""UI Render test verifying login gate and all authenticated Streamlit navigation pages load without error."""
from pathlib import Path
from streamlit.testing.v1 import AppTest

from app.services.auth_service import AuthService


def test_all_pages_render():
    # Seed a deterministic Administrator inside isolated test DB for real form authentication
    try:
        AuthService.create_user(
            name="UI Test Admin",
            email="ui_admin@tnlegal.gov.in",
            password="UiAdminPass123",
            role="Administrator",
        )
    except ValueError:
        pass

    app_main = Path(__file__).resolve().parent.parent / "app" / "main.py"
    at = AppTest.from_file(str(app_main), default_timeout=30)
    at.run()
    assert not at.exception, f"Login screen exception: {at.exception}"

    # Verify authentication gate blocks unauthenticated access until legitimate login
    assert len(at.sidebar.radio) == 0, "Sidebar navigation must not be exposed before authentication!"

    at.text_input(key="login_email").set_value("ui_admin@tnlegal.gov.in")
    at.text_input(key="login_password").set_value("UiAdminPass123")
    at.button[0].click().run()
    assert not at.exception, f"Post-login exception: {at.exception}"

    sidebar_radio = at.sidebar.radio[0]
    for page in sidebar_radio.options:
        sidebar_radio.set_value(page).run()
        assert not at.exception, f"Error rendering page '{page}': {at.exception}"
