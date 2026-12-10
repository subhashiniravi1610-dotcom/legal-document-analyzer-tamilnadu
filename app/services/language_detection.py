"""Page-level Language Detection Service for Tamil Nadu legal documents.
Classifies text into Tamil, English, Mixed (Tamil+English), or Blank/No Text.
"""

import re
from typing import Dict, Any


class LanguageDetectionService:
    """Detects script and language distribution for extracted legal document text."""

    # Tamil Unicode block: U+0B80 to U+0BFF
    TAMIL_REGEX = re.compile(r"[\u0B80-\u0BFF]")
    # Latin / English characters
    ENGLISH_REGEX = re.compile(r"[a-zA-Z]")

    @classmethod
    def detect_language(cls, text: str) -> Dict[str, Any]:
        """Analyze text and determine script classification.

        Returns:
            dict containing:
                - primary_language: 'Tamil', 'English', 'Mixed (Tamil+English)', or 'Blank / No Text'
                - tamil_count: int
                - english_count: int
                - tamil_ratio: float
                - english_ratio: float
                - total_alpha: int
        """
        if not text or not text.strip():
            return {
                "primary_language": "Blank / No Text",
                "detected_language": "Blank / No Text",
                "tamil_count": 0,
                "english_count": 0,
                "tamil_ratio": 0.0,
                "english_ratio": 0.0,
                "total_alpha": 0,
            }

        tamil_chars = len(cls.TAMIL_REGEX.findall(text))
        english_chars = len(cls.ENGLISH_REGEX.findall(text))
        total_alpha = tamil_chars + english_chars

        if total_alpha < 10:
            # Insufficient text to reliably classify
            if total_alpha == 0:
                lang = "Blank / No Text"
            elif tamil_chars > english_chars:
                lang = "Tamil"
            else:
                lang = "English"

            return {
                "primary_language": lang,
                "detected_language": lang,
                "tamil_count": tamil_chars,
                "english_count": english_chars,
                "tamil_ratio": float(tamil_chars) / max(1, total_alpha),
                "english_ratio": float(english_chars) / max(1, total_alpha),
                "total_alpha": total_alpha,
            }

        tamil_ratio = tamil_chars / total_alpha
        english_ratio = english_chars / total_alpha

        # Classification logic based on script proportion
        if tamil_ratio >= 0.75:
            primary_lang = "Tamil"
        elif english_ratio >= 0.75:
            primary_lang = "English"
        elif tamil_ratio >= 0.15 and english_ratio >= 0.15:
            primary_lang = "Mixed (Tamil+English)"
        elif tamil_chars > english_chars:
            primary_lang = "Tamil"
        else:
            primary_lang = "English"

        res = {
            "primary_language": primary_lang,
            "detected_language": primary_lang,
            "tamil_count": tamil_chars,
            "english_count": english_chars,
            "tamil_ratio": round(tamil_ratio, 3),
            "english_ratio": round(english_ratio, 3),
            "total_alpha": total_alpha,
        }
        return res
