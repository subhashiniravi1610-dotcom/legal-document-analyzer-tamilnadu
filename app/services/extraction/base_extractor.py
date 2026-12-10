"""
Base Document Extractor Class.
Provides core utilities for evidence snippet extraction, deterministic validation,
Tamil/English discrepancy detection, and field normalization.
"""

import re
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional, Tuple

from app.services.extraction.schemas import ExtractedFieldResult, ReviewStatus
from app.config import logger


class BaseDocumentExtractor(ABC):
    """Abstract base class for document-specific property data extractors."""

    def __init__(self, document_category: str):
        self.document_category = document_category

    @abstractmethod
    def extract(self, document_id: int, pages_data: List[Dict[str, Any]]) -> List[ExtractedFieldResult]:
        """
        Execute document-specific field extraction across all pages.
        
        Args:
            document_id: Database ID of the document.
            pages_data: List of page dictionaries with keys:
                - page_number (int)
                - source_text (str)
                - translated_text (str)
                - detected_language (str)
                - is_reviewed (bool)
                - reviewed_text (str)

        Returns:
            List of ExtractedFieldResult objects.
        """
        pass

    # -------------------------------------------------------------------------
    # Evidence Snippet Extraction & Provenance
    # -------------------------------------------------------------------------
    @classmethod
    def find_evidence_snippet(
        cls,
        text: str,
        search_terms: List[str],
        max_length: int = 250,
    ) -> Optional[str]:
        """
        Extract supporting sentence/paragraph context around a matched term or regex.
        Provides verbatim evidence tracing for legal verification.
        """
        if not text or not search_terms:
            return None

        clean_text = " ".join(text.split())

        for term in search_terms:
            if not term:
                continue
            try:
                # Try regex search first
                match = re.search(term, clean_text, re.IGNORECASE)
                if match:
                    start_pos = max(0, match.start() - 60)
                    end_pos = min(len(clean_text), match.end() + 100)
                    snippet = clean_text[start_pos:end_pos].strip()
                    if start_pos > 0:
                        snippet = "..." + snippet
                    if end_pos < len(clean_text):
                        snippet = snippet + "..."
                    return snippet[:max_length]
            except re.error:
                # Fallback to plain substring
                pos = clean_text.lower().find(term.lower())
                if pos != -1:
                    start_pos = max(0, pos - 60)
                    end_pos = min(len(clean_text), pos + len(term) + 100)
                    snippet = clean_text[start_pos:end_pos].strip()
                    if start_pos > 0:
                        snippet = "..." + snippet
                    if end_pos < len(clean_text):
                        snippet = snippet + "..."
                    return snippet[:max_length]

        return None

    # -------------------------------------------------------------------------
    # Discrepancy Detection (Tamil vs English vs Extracted)
    # -------------------------------------------------------------------------
    @classmethod
    def check_discrepancy(
        cls,
        original_tamil: Optional[str],
        english_val: Optional[str],
        field_name: str,
    ) -> Tuple[bool, Optional[str]]:
        """
        Compare original Tamil OCR text and English translation.
        Flag discrepancies in numbers, identifiers, extents, or dates.
        Never silently resolve conflicting information.
        """
        if not original_tamil or not english_val:
            return False, None

        # Check numerical identifiers (survey numbers, patta numbers, doc numbers, amounts)
        orig_digits = re.findall(r"\d+", original_tamil)
        eng_digits = re.findall(r"\d+", english_val)

        # For numbers/dates, if both contain digits and there is complete mismatch
        if orig_digits and eng_digits:
            orig_set = set(orig_digits)
            eng_set = set(eng_digits)
            # If digits are completely disjoint in a numerical field
            if field_name in ["survey_number", "subdivision_number", "patta_number", "document_number", "extent", "assessment", "sale_consideration"]:
                if not orig_set.intersection(eng_set):
                    detail = f"Numerical mismatch in {field_name}: Tamil has '{', '.join(orig_digits)}' while English has '{', '.join(eng_digits)}'."
                    return True, detail

        return False, None

    # -------------------------------------------------------------------------
    # Normalization Helpers
    # -------------------------------------------------------------------------
    @classmethod
    def normalize_whitespace(cls, text: Optional[str]) -> Optional[str]:
        if not text:
            return None
        return " ".join(text.split()).strip()

    @classmethod
    def clean_currency(cls, val: Optional[str]) -> Optional[str]:
        if not val:
            return None
        val = val.strip()
        # Ensure Rs. prefix
        if not val.startswith("Rs.") and not val.startswith("₹") and not val.startswith("ரூ"):
            return f"Rs. {val}"
        return val

    @classmethod
    def create_not_available_field(
        cls,
        field_name: str,
        field_label: str,
        field_category: str,
        reason: str = "Not mentioned in document",
    ) -> ExtractedFieldResult:
        """Create a placeholder result when a field is absent from the source document."""
        return ExtractedFieldResult(
            field_name=field_name,
            field_label=field_label,
            field_category=field_category,
            original_value=None,
            english_value=None,
            extracted_value="Not Available",
            page_number=None,
            source_text=f"Field not found in source text ({reason})",
            confidence_score=0.0,
            extraction_method="DETERMINISTIC_RULE",
            review_status=ReviewStatus.NOT_AVAILABLE.value,
            discrepancy_flag=False,
            discrepancy_details=None,
        )
