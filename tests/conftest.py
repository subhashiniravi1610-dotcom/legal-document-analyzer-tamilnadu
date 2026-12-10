"""Pytest configuration and fixtures.
Provides isolated test database, temporary storage, and synthetic document fixtures.
"""

import io
import os
import shutil
import tempfile
from pathlib import Path
import pytest
from PIL import Image
import pymupdf

import app.config as config
from app.database.connection import engine, SessionLocal
from app.database.models import (
    Base,
    User,
    Property,
    Document,
    AuditLog,
    DocumentProcessing,
    ExtractedPage,
    Translation,
)
from app.database.init_db import init_database


@pytest.fixture(scope="session", autouse=True)
def setup_test_environment():
    """Setup isolated temporary directory and test database for the entire test session."""
    temp_dir = tempfile.mkdtemp(prefix="tn_legal_test_")
    test_storage = Path(temp_dir) / "storage"
    test_storage.mkdir(parents=True, exist_ok=True)
    test_db_path = Path(temp_dir) / "test_property.db"

    # Patch configuration
    original_db_url = config.DATABASE_URL
    original_storage = config.STORAGE_DIR
    config.DATABASE_URL = f"sqlite:///{test_db_path.as_posix()}"
    config.STORAGE_DIR = test_storage

    # Ensure engine connects to test db
    from sqlalchemy import create_engine
    test_engine = create_engine(
        config.DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
    # Rebind SessionLocal to test_engine
    SessionLocal.configure(bind=test_engine)

    # Initialize tables
    Base.metadata.create_all(bind=test_engine)
    init_database()

    yield {
        "temp_dir": temp_dir,
        "storage_dir": test_storage,
        "db_path": test_db_path,
        "engine": test_engine,
    }

    # Cleanup
    shutil.rmtree(temp_dir, ignore_errors=True)
    config.DATABASE_URL = original_db_url
    config.STORAGE_DIR = original_storage


@pytest.fixture
def sample_valid_pdf_bytes() -> bytes:
    """Generate minimal valid PDF bytes with PyMuPDF."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4 size
    page.insert_text((50, 72), "TAMIL NADU REGISTRATION DEPARTMENT - SALE DEED")
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture
def sample_valid_png_bytes() -> bytes:
    """Generate minimal valid PNG bytes with Pillow."""
    img = Image.new("RGB", (120, 120), color=(30, 58, 138))
    bio = io.BytesIO()
    img.save(bio, format="PNG")
    return bio.getvalue()


@pytest.fixture
def sample_valid_jpg_bytes() -> bytes:
    """Generate minimal valid JPEG bytes with Pillow."""
    img = Image.new("RGB", (120, 120), color=(220, 38, 38))
    bio = io.BytesIO()
    img.save(bio, format="JPEG")
    return bio.getvalue()


@pytest.fixture
def sample_corrupted_pdf_bytes() -> bytes:
    """Generate fake/corrupted PDF bytes (invalid magic number and body)."""
    return b"This is not a real PDF file despite having a .pdf extension"


@pytest.fixture
def sample_executable_bytes() -> bytes:
    """Generate mock executable bytes."""
    return b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00"
