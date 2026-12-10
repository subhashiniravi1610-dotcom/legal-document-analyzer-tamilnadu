"""Abstract Base Class and data structures for modular OCR engines."""

from abc import ABC, abstractmethod
from typing import List, Optional, Union
import numpy as np
from PIL import Image


class OCRResult:
    """Standardized result returned by any OCR engine."""

    def __init__(
        self,
        text: str,
        confidence: float,
        engine_name: str,
        status: str = "SUCCESS",
        error_message: Optional[str] = None,
        boxes: Optional[List[dict]] = None,
    ):
        self.text = text
        self.confidence = round(confidence, 4)
        self.engine_name = engine_name
        self.status = status
        self.error_message = error_message
        self.boxes = boxes or []

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "confidence": self.confidence,
            "engine_name": self.engine_name,
            "status": self.status,
            "error_message": self.error_message,
            "boxes_count": len(self.boxes),
        }


class BaseOCREngine(ABC):
    """Abstract interface for pluggable OCR engines."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Name of the OCR engine."""
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Check whether the engine dependencies and models are loaded and available."""
        pass

    @abstractmethod
    def extract_text(
        self,
        image_input: Union[Image.Image, np.ndarray, bytes],
        languages: Optional[List[str]] = None,
    ) -> OCRResult:
        """Extract text and confidence score from image."""
        pass
