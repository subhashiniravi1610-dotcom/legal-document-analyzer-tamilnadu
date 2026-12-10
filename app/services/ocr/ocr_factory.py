"""Factory for instantiating and selecting the best available OCR engine."""

from typing import Optional, Dict
from app.config import logger
from app.services.ocr.base_ocr import BaseOCREngine, OCRResult
from app.services.ocr.easyocr_engine import EasyOCREngine
from app.services.ocr.tesseract_engine import TesseractOCREngine

_ENGINE_CACHE: Dict[str, BaseOCREngine] = {}


class FallbackOCREngine(BaseOCREngine):
    """Fallback engine when no external OCR runtime is installed.
    Provides clear diagnostic error messages for missing dependencies.
    """

    @property
    def name(self) -> str:
        return "Fallback (No OCR Engine Available)"

    def is_available(self) -> bool:
        return True

    def extract_text(self, image_input, languages=None) -> OCRResult:
        return OCRResult(
            text="",
            confidence=0.0,
            engine_name=self.name,
            status="FAILED",
            error_message="No OCR engine is available. Please install easyocr or configure Tesseract.",
        )


def get_ocr_engine(preferred_engine: Optional[str] = None) -> BaseOCREngine:
    """Select, cache, and return an OCR engine instance."""
    global _ENGINE_CACHE

    pref = (preferred_engine or "").lower().strip()

    # 1. Check preferred engine if specified
    if "tesseract" in pref:
        if "tesseract" not in _ENGINE_CACHE:
            _ENGINE_CACHE["tesseract"] = TesseractOCREngine()
        if _ENGINE_CACHE["tesseract"].is_available():
            return _ENGINE_CACHE["tesseract"]

    if "easyocr" in pref:
        if "easyocr" not in _ENGINE_CACHE:
            _ENGINE_CACHE["easyocr"] = EasyOCREngine()
        if _ENGINE_CACHE["easyocr"].is_available():
            return _ENGINE_CACHE["easyocr"]

    # 2. Default priority: EasyOCR (native Tamil deep learning) -> Tesseract -> Fallback
    if "easyocr" not in _ENGINE_CACHE:
        _ENGINE_CACHE["easyocr"] = EasyOCREngine()
    if _ENGINE_CACHE["easyocr"].is_available():
        return _ENGINE_CACHE["easyocr"]

    if "tesseract" not in _ENGINE_CACHE:
        _ENGINE_CACHE["tesseract"] = TesseractOCREngine()
    if _ENGINE_CACHE["tesseract"].is_available():
        return _ENGINE_CACHE["tesseract"]

    # 3. Fallback
    if "fallback" not in _ENGINE_CACHE:
        _ENGINE_CACHE["fallback"] = FallbackOCREngine()
    return _ENGINE_CACHE["fallback"]
