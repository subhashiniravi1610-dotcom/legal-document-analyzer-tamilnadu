"""Database initialization script.
Creates tables, applies schema indexes, seeds default user, and records system audit log.
"""

import os
import secrets
from sqlalchemy import inspect, text
from app.config import APP_ENV, logger
from app.database.connection import engine, SessionLocal
from app.database.models import (
    Base,
    User,
    UserSession,
    Property,
    Document,
    AuditLog,
    DocumentProcessing,
    ExtractedPage,
    Translation,
    PropertyExtraction,
    OwnershipEvent,
    OwnershipRelationship,
    OwnershipAnalysis,
    LegalSource,
    LegalChunk,
    LegalAmendment,
    LegalResearchHistory,
    DocumentOfficialVerification,
    PropertyAssessment,
    GovernmentVerification,
    GovernmentVerificationEvidence,
    PropertyRiskAssessment,
    PropertyRiskFinding,
    RiskEvidence,
    RiskReviewHistory,
    DueDiligenceReport,
)
from app.utils.helpers import hash_password
from app.utils.constants import AuditAction


def _migrate_documents_schema(eng) -> None:
    """Safely add translated_pdf_path to documents table if missing."""
    try:
        inspector = inspect(eng)
        table_names = inspector.get_table_names()
        if "documents" not in table_names:
            return

        existing_columns = {col["name"] for col in inspector.get_columns("documents")}
        if "translated_pdf_path" not in existing_columns:
            logger.info("Adding missing column 'translated_pdf_path' to 'documents' table...")
            with eng.connect() as conn:
                conn.execute(text("ALTER TABLE documents ADD COLUMN translated_pdf_path VARCHAR(500)"))
                conn.commit()
    except Exception as e:
        logger.warning(f"Documents schema migration check encountered non-critical error: {e}")


def _migrate_extracted_pages_schema(eng) -> None:
    """Safely add Phase 2 Quality Control and Translation columns to extracted_pages if missing."""
    try:
        inspector = inspect(eng)
        table_names = inspector.get_table_names()
        if "extracted_pages" not in table_names:
            return

        existing_columns = {col["name"] for col in inspector.get_columns("extracted_pages")}
        new_columns = [
            ("reviewed_text", "TEXT"),
            ("is_reviewed", "BOOLEAN DEFAULT 0"),
            ("reviewed_at", "DATETIME"),
            ("review_notes", "TEXT"),
            ("translated_text", "TEXT"),
            ("translation_source", "VARCHAR(50)"),
            ("translation_status", "VARCHAR(50)"),
            ("translation_warning", "TEXT"),
            ("translation_engine", "VARCHAR(100)"),
            ("translated_at", "DATETIME"),
        ]

        with eng.connect() as conn:
            for col_name, col_type in new_columns:
                if col_name not in existing_columns:
                    logger.info(f"Adding missing column '{col_name}' to 'extracted_pages' table...")
                    conn.execute(text(f"ALTER TABLE extracted_pages ADD COLUMN {col_name} {col_type}"))
            conn.commit()
    except Exception as e:
        logger.warning(f"Schema migration check encountered non-critical error: {e}")


def _migrate_legal_sources_schema(eng) -> None:
    """Safely add Phase 7 human review & verification history columns to legal_sources if missing."""
    try:
        inspector = inspect(eng)
        table_names = inspector.get_table_names()
        if "legal_sources" not in table_names:
            return

        existing_columns = {col["name"] for col in inspector.get_columns("legal_sources")}
        new_columns = [
            ("reviewer_name", "VARCHAR(200)"),
            ("review_comments", "TEXT"),
            ("verification_history", "TEXT"),
        ]

        with eng.connect() as conn:
            for col_name, col_type in new_columns:
                if col_name not in existing_columns:
                    logger.info(f"Adding missing column '{col_name}' to 'legal_sources' table...")
                    conn.execute(text(f"ALTER TABLE legal_sources ADD COLUMN {col_name} {col_type}"))
            conn.commit()
    except Exception as e:
        logger.warning(f"Legal sources schema migration check encountered non-critical error: {e}")


def _migrate_users_schema(eng) -> None:
    """Safely add Phase 12 RBAC and lockout columns to users table if missing."""
    try:
        inspector = inspect(eng)
        if "users" not in inspector.get_table_names():
            return
        existing_columns = {col["name"] for col in inspector.get_columns("users")}
        new_columns = [
            ("role", "VARCHAR(40) DEFAULT 'Standard User' NOT NULL"),
            ("is_active", "BOOLEAN DEFAULT 1 NOT NULL"),
            ("failed_login_attempts", "INTEGER DEFAULT 0 NOT NULL"),
            ("locked_until", "DATETIME"),
        ]
        with eng.connect() as conn:
            for col_name, col_type in new_columns:
                if col_name not in existing_columns:
                    logger.info(f"Adding missing column '{col_name}' to 'users' table...")
                    conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}"))
            conn.commit()
    except Exception as e:
        logger.warning(f"Users schema migration check encountered non-critical error: {e}")


def _migrate_properties_schema(eng) -> None:
    """Safely add created_by_user_id ownership column to properties table if missing."""
    try:
        inspector = inspect(eng)
        if "properties" not in inspector.get_table_names():
            return
        existing_columns = {col["name"] for col in inspector.get_columns("properties")}
        if "created_by_user_id" not in existing_columns:
            logger.info("Adding missing column 'created_by_user_id' to 'properties' table...")
            with eng.connect() as conn:
                conn.execute(text("ALTER TABLE properties ADD COLUMN created_by_user_id INTEGER"))
                conn.commit()
    except Exception as e:
        logger.warning(f"Properties schema migration check encountered non-critical error: {e}")


def init_database() -> bool:
    """Initialize database tables and create initial system state if empty."""
    try:
        logger.info("Initializing database schema...")
        Base.metadata.create_all(bind=engine)
        _migrate_documents_schema(engine)
        _migrate_extracted_pages_schema(engine)
        _migrate_legal_sources_schema(engine)
        _migrate_users_schema(engine)
        _migrate_properties_schema(engine)
        logger.info("Database tables verified/created successfully.")

        session = SessionLocal()
        try:
            # Check if default user exists
            admin_user = session.query(User).filter_by(email="officer@tnlegal.gov.in").first()
            if not admin_user:
                logger.info("Seeding default legal officer account...")
                env_pw = os.getenv("DEFAULT_OFFICER_PASSWORD", "").strip()
                if env_pw:
                    officer_pw = env_pw
                elif APP_ENV.lower() != "development":
                    officer_pw = secrets.token_urlsafe(16)
                    logger.warning(
                        "DEFAULT_OFFICER_PASSWORD not configured outside development; seeded random ephemeral officer password."
                    )
                else:
                    officer_pw = "TNDueDiligence@2026"
                    logger.warning(
                        "Using development fallback password for default officer account. Set DEFAULT_OFFICER_PASSWORD in .env."
                    )
                default_user = User(
                    name="Legal Officer (TN Due Diligence)",
                    email="officer@tnlegal.gov.in",
                    password_hash=hash_password(officer_pw),
                    role="Administrator",
                    is_active=True,
                )
                session.add(default_user)
                session.flush()

                # Record initialization audit log
                init_log = AuditLog(
                    user_id=default_user.user_id,
                    action=AuditAction.SYSTEM_INIT,
                    entity_type="SYSTEM",
                    entity_id="SCHEMA_V1",
                    details="Database schema initialized and default legal officer profile created.",
                )
                session.add(init_log)
                session.commit()
                logger.info(f"Default user seeded with ID: {default_user.user_id}")
            else:
                if getattr(admin_user, "role", None) in (None, "", "Standard User"):
                    admin_user.role = "Administrator"
                session.commit()

            # Provision optional env-configured admin without hardcoding credentials in source
            try:
                from app.services.auth_service import AuthService
                AuthService.ensure_admin_from_env()
            except Exception as env_seed_err:
                logger.warning(f"Optional SEED_ADMIN bootstrap skipped: {env_seed_err}")

            return True
        except Exception as e:
            session.rollback()
            logger.error(f"Error seeding initial data: {e}")
            raise
        finally:
            session.close()

    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        return False


if __name__ == "__main__":
    success = init_database()
    if success:
        print("Database initialized successfully.")
    else:
        print("Database initialization failed.")
