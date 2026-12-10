"""
Base Translation Provider Interface for Tamil Nadu Property Documents.
Defines the standard contract and result data structures for LLM and fallback providers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, Dict, Any


@dataclass
class TranslationResult:
    """Standardized translation output object."""
    translated_text: str
    source_language: str
    target_language: str = "English"
    translation_status: str = "COMPLETED"  # "COMPLETED", "NOT_REQUIRED", "FAILED", "WARNING_LOW_CONFIDENCE"
    provider_name: str = "unknown"
    model_name: str = "unknown"
    requires_manual_review: bool = False
    warning_message: Optional[str] = None
    error_message: Optional[str] = None
    raw_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "translated_text": self.translated_text,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "translation_status": self.translation_status,
            "provider_name": self.provider_name,
            "model_name": self.model_name,
            "requires_manual_review": self.requires_manual_review,
            "warning_message": self.warning_message,
            "error_message": self.error_message,
            "raw_metadata": self.raw_metadata,
        }


class BaseTranslationProvider(ABC):
    """Abstract base class for all translation providers (OpenAI, Local LLM, Domain Engine)."""

    @abstractmethod
    def translate(
        self,
        text: str,
        source_lang: str,
        document_category: str,
        is_reviewed: bool = False,
        confidence_score: float = 100.0,
        page_num: int = 1,
    ) -> TranslationResult:
        """
        Translate Tamil or mixed content into English.

        Args:
            text: Source text to translate.
            source_lang: Detected language of source ('Tamil', 'English', 'Mixed (Tamil + English)').
            document_category: Property document category (Sale Deed, Patta, Chitta, EC, etc.).
            is_reviewed: True if user manually verified source text.
            confidence_score: Phase 2 OCR confidence score.
            page_num: Page number being translated.

        Returns:
            TranslationResult with translated text and quality metadata.
        """
        pass
