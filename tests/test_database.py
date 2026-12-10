"""Unit tests for Database Initialization and Audit Logging.
Verifies Requirement 1 (Database initialisation) and Requirement 11 (Audit log creation).
"""

import pytest
from sqlalchemy import inspect
from app.database.connection import get_db_session
from app.database.models import User, Property, Document, AuditLog, DocumentProcessing, ExtractedPage
from app.database.init_db import init_database
from app.services.audit_service import AuditService
from app.utils.helpers import verify_password
from app.utils.constants import AuditAction


def test_database_initialization():
    """Test 1: Verify database tables are initialized, default user created, and constraints exist."""
    success = init_database()
    assert success is True, "Database initialization function returned False"

    with get_db_session() as session:
        # Check tables existence via inspector
        inspector = inspect(session.bind)
        table_names = inspector.get_table_names()

        assert "users" in table_names, "users table missing"
        assert "properties" in table_names, "properties table missing"
        assert "documents" in table_names, "documents table missing"
        assert "audit_logs" in table_names, "audit_logs table missing"
        assert "document_processing" in table_names, "document_processing table missing"
        assert "extracted_pages" in table_names, "extracted_pages table missing"

        # Check default seeded user
        officer = session.query(User).filter_by(email="officer@tnlegal.gov.in").first()
        assert officer is not None, "Default legal officer user was not seeded"
        assert officer.name == "Legal Officer (TN Due Diligence)"
        assert officer.password_hash != "TNDueDiligence@2026", "Password must be hashed, not plaintext"
        assert verify_password("TNDueDiligence@2026", officer.password_hash) is True
        assert verify_password("WrongPassword", officer.password_hash) is False


def test_audit_log_creation():
    """Test 11: Verify audit log entries are created and retrievable."""
    log_entry = AuditService.log_action(
        action=AuditAction.PROPERTY_CREATE,
        entity_type="PROPERTY",
        entity_id="TN-TEST-001",
        details="Automated test property creation",
        user_id=1,
    )

    assert log_entry is not None, "Audit log creation returned None"
    assert log_entry.log_id is not None, "Audit log was not assigned an ID"
    assert log_entry.action == AuditAction.PROPERTY_CREATE
    assert log_entry.entity_id == "TN-TEST-001"

    # Query recent logs
    recent_logs = AuditService.get_recent_logs(limit=5)
    assert len(recent_logs) > 0, "No audit logs returned from query"
    assert any(log["action"] == AuditAction.PROPERTY_CREATE for log in recent_logs)
