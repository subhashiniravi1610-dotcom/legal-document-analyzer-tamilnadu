"""
Tests for structured JSON serialization of Property Legal Validity Assessment reports
and Streamlit Legal Validity Assessment page rendering + JSON download output.
"""

import datetime
import json
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest

from app.database.models import Property
from app.services.property_service import PropertyService
from app.services.assessment import PropertyAssessmentService
from app.utils.helpers import safe_json_dumps, to_json_serializable


def test_json_serializer_datetime_date_nested_and_orm():
    """Verify datetime, date, nested dicts, lists containing dates, and SQLAlchemy models serialize cleanly."""
    dt = datetime.datetime(2026, 12, 8, 12, 34, 56, tzinfo=datetime.timezone.utc)
    d = datetime.date(2022, 6, 3)

    prop = Property(
        property_id=99,
        property_reference="TN-CHE-20261208-ABCD",
        property_name="Plot 80 Test",
        district="Chengalpattu",
        owner_name="Vivek Bhaskar",
        created_at=dt,
        updated_at=dt,
    )

    payload = {
        "timestamp": dt,
        "transaction_date": d,
        "nested": {
            "dates_list": [d, dt, {"inner_date": datetime.date(2021, 4, 30)}],
            "property_model": prop,
        },
        "list_of_dates": [datetime.date(2020, 1, 1), datetime.datetime(2023, 5, 10, 9, 15)],
    }

    serialized_str = safe_json_dumps(payload, indent=2, ensure_ascii=False)
    parsed = json.loads(serialized_str)

    assert parsed["timestamp"] == "2026-12-08T12:34:56+00:00"
    assert parsed["transaction_date"] == "2022-06-03"
    assert parsed["nested"]["dates_list"][0] == "2022-06-03"
    assert parsed["nested"]["dates_list"][1] == "2026-12-08T12:34:56+00:00"
    assert parsed["nested"]["dates_list"][2]["inner_date"] == "2021-04-30"
    assert parsed["nested"]["property_model"]["property_name"] == "Plot 80 Test"
    assert parsed["nested"]["property_model"]["created_at"] == "2026-12-08T12:34:56+00:00"
    assert parsed["list_of_dates"] == ["2020-01-01", "2023-05-10T09:15:00"]


def test_json_serializer_rejects_unrelated_custom_object():
    """Unrelated arbitrary objects without structured dict conversion raise TypeError."""
    class CustomOpaqueObject:
        pass

    with pytest.raises(TypeError, match="not JSON serializable"):
        to_json_serializable({"bad": CustomOpaqueObject()})


def test_run_assessment_returns_json_serializable_report_json():
    """Fresh run_assessment() result must serialize directly with standard json.dumps and safe_json_dumps."""
    prop = PropertyService.create_property({
        "property_name": "JSON Serialization Plot",
        "district": "Chennai",
        "survey_number": "12/3",
        "owner_name": "Test Buyer",
    })
    res = PropertyAssessmentService.run_assessment(prop.property_id)

    # Verify in-memory report_json has ISO strings (no raw datetime crash)
    rep = res["report_json"]
    raw_dumped = json.dumps(rep, indent=2, ensure_ascii=False)
    safe_dumped = safe_json_dumps(rep, indent=2, ensure_ascii=False)
    assert json.loads(raw_dumped)["property_info"]["property_name"] == "JSON Serialization Plot"
    assert json.loads(safe_dumped) == json.loads(raw_dumped)


def test_legal_validity_ui_loads_and_runs_without_datetime_error():
    """Navigate to Legal Validity & Authenticity in Streamlit AppTest, run assessment, and verify JSON download output."""
    PropertyService.create_property({
        "property_name": "UI Download Test Plot",
        "district": "Chengalpattu",
        "survey_number": "174/34",
        "owner_name": "Vivek Bhaskar",
    })

    from app.services.auth_service import AuthService
    try:
        AuthService.create_user("Assess UI Admin", "assess_ui_admin@tnlegal.gov.in", "AssessAdmin123", role="Administrator")
    except ValueError:
        pass

    app_main = Path(__file__).resolve().parent.parent / "app" / "main.py"
    at = AppTest.from_file(str(app_main), default_timeout=30)
    at.run()
    assert not at.exception
    at.text_input(key="login_email").set_value("assess_ui_admin@tnlegal.gov.in")
    at.text_input(key="login_password").set_value("AssessAdmin123")
    at.button[0].click().run()
    assert not at.exception

    at.sidebar.radio[0].set_value("Legal Validity & Authenticity").run()
    assert not at.exception

    # Click the "Run Validity & Authenticity Assessment" button
    run_buttons = [b for b in at.button if "Run Validity" in b.label]
    assert len(run_buttons) == 1
    run_buttons[0].click().run()
    assert not at.exception, f"Runtime exception after running assessment: {at.exception}"

    # Verify JSON export matches valid JSON
    newest_prop_id = PropertyService.get_all_properties()[0].property_id
    latest = PropertyAssessmentService.get_latest_assessment(newest_prop_id)
    assert latest is not None
    exported = PropertyAssessmentService.export_report_json(latest["assessment_id"])
    parsed = json.loads(exported)
    assert parsed["property_info"]["created_at"] is not None
    assert "legal_safeguards" in parsed
