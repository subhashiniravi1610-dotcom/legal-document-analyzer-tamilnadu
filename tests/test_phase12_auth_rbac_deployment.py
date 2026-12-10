"""
Phase 12 Tests: Authentication, Session Management/Expiration, Brute-Force Lockout,
4-Role RBAC, Row-Level Property/Document/Report Isolation, Isolated Temp Processing,
Active-Script PDF Rejection, and Deployment Preflight Checks.
"""

from __future__ import annotations

import datetime
from pathlib import Path
import pymupdf
import pytest

import app.config as config
from app.database.connection import get_db_session
from app.database.models import UserSession
from app.services.auth_service import AuthService
from app.services.document_service import DocumentService
from app.services.file_storage import FileStorageService
from app.services.property_service import PropertyService
from app.services.reporting.due_diligence_service import DueDiligenceReportService
from app.utils.validators import validate_file_content
from start_pilot import run_preflight_checks


def _pdf_bytes(text_body: str) -> bytes:
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((50, 72), text_body)
    data = doc.tobytes()
    doc.close()
    return data


def test_phase12_auth_session_expiration_lockout_and_logout():
    """Verify password hashing, session token issuance/validation, expiration, logout, and lockout."""
    u = AuthService.create_user(
        name="Pilot Reviewer",
        email="reviewer_p12@tnlegal.gov.in",
        password="ValidPassword9",
        role="Legal Reviewer",
    )
    assert u["role"] == "Legal Reviewer"

    # Invalid password increments attempts and fails
    for _ in range(config.MAX_LOGIN_ATTEMPTS):
        res_bad, err = AuthService.authenticate_user("reviewer_p12@tnlegal.gov.in", "WrongPass1")
        assert res_bad is None
        assert err

    # Account is now locked even with right password
    res_locked, lock_err = AuthService.authenticate_user("reviewer_p12@tnlegal.gov.in", "ValidPassword9")
    assert res_locked is None
    assert "locked" in lock_err.lower()

    # Admin login succeeds cleanly
    u2 = AuthService.create_user(
        name="Pilot Analyst",
        email="analyst_p12@tnlegal.gov.in",
        password="AnalystPass99",
        role="Property Analyst",
    )
    auth_ok, err2 = AuthService.authenticate_user("analyst_p12@tnlegal.gov.in", "AnalystPass99")
    assert err2 == ""
    assert auth_ok is not None
    tok = auth_ok["session_token"]

    # Active session validates
    val = AuthService.validate_session(tok)
    assert val is not None
    assert val["user_id"] == u2["user_id"]
    assert val["role"] == "Property Analyst"

    # Simulate session expiration directly in DB
    with get_db_session() as session:
        sr = session.query(UserSession).filter_by(user_id=u2["user_id"], is_active=True).first()
        sr.expires_at = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(minutes=5)
        session.commit()

    assert AuthService.validate_session(tok) is None

    # Fresh login + explicit logout revokes token
    auth_ok2, _ = AuthService.authenticate_user("analyst_p12@tnlegal.gov.in", "AnalystPass99")
    tok2 = auth_ok2["session_token"]
    assert AuthService.validate_session(tok2) is not None
    assert AuthService.revoke_session(tok2) is True
    assert AuthService.validate_session(tok2) is None


def test_phase12_rbac_and_row_level_property_document_report_isolation():
    """Verify Standard Users are strictly isolated from accessing/downloading other users' records."""
    std_a = AuthService.create_user("User A", "user_a_p12@tnlegal.gov.in", "UserAlpha123", role="Standard User")
    std_b = AuthService.create_user("User B", "user_b_p12@tnlegal.gov.in", "UserBeta123", role="Standard User")
    admin = AuthService.create_user("Admin User", "admin_p12@tnlegal.gov.in", "AdminPass123", role="Administrator")

    # Page permissions check
    assert AuthService.is_page_allowed("Standard User", "Settings") is False
    assert AuthService.is_page_allowed("Standard User", "Validation & Security Audit") is False
    assert AuthService.is_page_allowed("Standard User", "Final Due-Diligence Report") is True
    assert AuthService.is_page_allowed("Legal Reviewer", "Settings") is False
    assert AuthService.is_page_allowed("Legal Reviewer", "Legal Risk & Fraud Assessment") is True
    assert AuthService.is_page_allowed("Administrator", "Settings") is True

    # User A registers a property + uploads doc + generates report
    prop_a = PropertyService.create_property(
        {
            "property_name": "User A Private Plot",
            "district": "Chennai",
            "survey_number": "901/2",
            "owner_name": "User A",
        },
        user_id=std_a["user_id"],
    )
    doc_svc = DocumentService()
    doc_a = doc_svc.upload_document(
        prop_a.property_id,
        "UserA_SaleDeed.pdf",
        _pdf_bytes("Sale Deed Survey 901/2 Chennai Property owned by User A."),
        "Sale Deed",
        user_id=std_a["user_id"],
        acting_role="Standard User",
    )
    rep_a = DueDiligenceReportService.generate_report(prop_a.property_id, user_id=std_a["user_id"])

    # User A can list & download own property, doc, and report
    assert len(PropertyService.get_all_properties(acting_user_id=std_a["user_id"], acting_role="Standard User")) == 1
    assert doc_svc.get_document_file_bytes(doc_a.document_id, acting_user_id=std_a["user_id"], acting_role="Standard User").startswith(b"%PDF")
    assert DueDiligenceReportService.export_pdf_bytes(rep_a["report_id"], acting_user_id=std_a["user_id"], acting_role="Standard User").startswith(b"%PDF")

    # User B MUST be blocked from viewing, downloading, or deleting User A's records
    assert len(PropertyService.get_all_properties(acting_user_id=std_b["user_id"], acting_role="Standard User")) == 0
    with pytest.raises(PermissionError):
        PropertyService.get_property_by_id(prop_a.property_id, acting_user_id=std_b["user_id"], acting_role="Standard User")
    with pytest.raises(PermissionError):
        doc_svc.get_document_file_bytes(doc_a.document_id, acting_user_id=std_b["user_id"], acting_role="Standard User")
    with pytest.raises(PermissionError):
        DueDiligenceReportService.export_pdf_bytes(rep_a["report_id"], acting_user_id=std_b["user_id"], acting_role="Standard User")
    with pytest.raises(PermissionError):
        PropertyService.delete_property(prop_a.property_id, user_id=std_b["user_id"], acting_role="Standard User")

    # Administrator can access everything
    assert PropertyService.get_property_by_id(prop_a.property_id, acting_user_id=admin["user_id"], acting_role="Administrator") is not None


def test_phase12_pdf_active_script_rejection_and_isolated_temp_workspace():
    """Verify PDF /JavaScript active content is blocked and temp workspaces self-clean deterministically."""
    malicious_pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R /OpenAction << /S /JavaScript /JS (app.alert('xss')) >> >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >> endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000109 00000 n \n0000000166 00000 n \n"
        b"trailer << /Size 4 /Root 1 0 R >>\nstartxref\n236\n%%EOF"
    )
    ok, msg = validate_file_content(malicious_pdf, "pdf")
    assert ok is False
    assert "script" in msg.lower() or "javascript" in msg.lower() or "launch" in msg.lower() or "invalid" in msg.lower()

    created_dirs = []
    with FileStorageService.isolated_temp_workspace("p12_") as wdir:
        created_dirs.append(wdir)
        assert wdir.is_dir()
        (wdir / "scratch.txt").write_text("temp ocr artifact", encoding="utf-8")
    assert not created_dirs[0].exists(), "Isolated temp workspace must be cleaned immediately after exit."


def test_phase12_deployment_preflight_and_db_architecture():
    """Verify preflight health checks pass cleanly and DB architecture assessment works."""
    assert run_preflight_checks(strict_pilot=False) is True
    arch = config.get_database_architecture_assessment()
    assert "backend" in arch and "recommendation" in arch


def test_phase12_change_password_and_env_admin_seeding(monkeypatch):
    """Verify password rotation, old-password rejection, and env-driven admin creation (no hardcoded creds)."""
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "env_admin_p12@legalanalyzer.local")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "TempInit99")
    created = AuthService.ensure_admin_from_env()
    assert created is not None
    assert created["email"] == "env_admin_p12@legalanalyzer.local"
    assert created["role"] == "Administrator"

    # Wrong current password rejected
    with pytest.raises(ValueError):
        AuthService.change_password(created["user_id"], "WrongOld99", "NewStrong88")

    # Valid password change succeeds, invalidates old password, authenticates with new
    assert AuthService.change_password(created["user_id"], "TempInit99", "RotatedStrong88") is True
    old_res, _ = AuthService.authenticate_user("env_admin_p12@legalanalyzer.local", "TempInit99")
    assert old_res is None
    new_res, err = AuthService.authenticate_user("env_admin_p12@legalanalyzer.local", "RotatedStrong88")
    assert err == ""
    assert new_res is not None
    assert new_res["role"] == "Administrator"


def test_phase12_openai_error_handling_and_config_diagnostics(monkeypatch):
    """Verify OpenAI config helpers, placeholder rejection, and sanitized error classification."""
    import httpx
    from openai import APIConnectionError, APITimeoutError, AuthenticationError, RateLimitError
    from app.services.translation.openai_provider import OpenAITranslationProvider

    monkeypatch.setenv("OPENAI_API_KEY", "your-openai-api-key-here")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "your-openai-api-key-here")
    assert config.is_openai_configured() is False
    summary = config.get_openai_status_summary()
    assert summary["api_key_configured"] is False
    assert "api_key" not in summary

    prov = OpenAITranslationProvider(api_key="your-openai-api-key-here")
    probe = prov.verify_connection()
    assert probe["ok"] is False
    assert "placeholder" in probe["error"].lower() or "missing" in probe["error"].lower()

    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    resp_401 = httpx.Response(401, request=req)
    resp_429 = httpx.Response(429, request=req)

    assert "authentication failed" in OpenAITranslationProvider._classify_api_error(
        AuthenticationError("bad key sk-secretkey1234567890", response=resp_401, body=None),
        "https://api.openai.com/v1",
        30,
    ).lower()
    assert "rate limit" in OpenAITranslationProvider._classify_api_error(
        RateLimitError("429 quota", response=resp_429, body=None),
        "https://api.openai.com/v1",
        30,
    ).lower()
    assert "timed out" in OpenAITranslationProvider._classify_api_error(
        APITimeoutError(request=req),
        "https://api.openai.com/v1",
        30,
    ).lower()
    assert "network error" in OpenAITranslationProvider._classify_api_error(
        APIConnectionError(request=req),
        "https://api.openai.com/v1",
        30,
    ).lower()
