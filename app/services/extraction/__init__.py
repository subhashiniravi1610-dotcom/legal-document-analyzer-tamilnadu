"""
Automated Property Data Extraction Engine Package.
Phase 4: Document-specific structured data extraction for Tamil Nadu legal documents.
"""

from app.services.extraction.schemas import DocumentCategory, FieldCategory, FieldDefinition
from app.services.extraction.extraction_service import PropertyExtractionService

__all__ = [
    "DocumentCategory",
    "FieldCategory",
    "FieldDefinition",
    "PropertyExtractionService",
]
