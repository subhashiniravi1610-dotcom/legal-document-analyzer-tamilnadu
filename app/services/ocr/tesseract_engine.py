"""Tesseract OCR Engine wrapper for Tamil and English legal text extraction."""

import os
import shutil
from typing import List, Optional, Union
import numpy as np
from PIL import Image

from app.config import logger
from app.services.ocr.base_ocr import BaseOCREngine, OCRResult


class TesseractOCREngine(BaseOCREngine):
    """Tesseract OCR integration supporting Tamil ('tam') and English ('eng')."""

    def __init__(self, tesseract_cmd: Optional[str] = None):
        self._cmd = tesseract_cmd or os.getenv("TESSERACT_CMD")
        self._available = False
        self._check_availability()

    @property
    def name(self) -> str:
        return "Tesseract OCR (tam+eng)"

    def _check_availability(self):
        try:
            import pytesseract
            if self._cmd and os.path.isfile(self._cmd):
                pytesseract.pytesseract.tesseract_cmd = self._cmd
            # Check if tesseract binary can be executed
            ver = pytesseract.get_tesseract_version()
            self._available = True
            logger.info(f"Tesseract OCR available: v{ver}")
        except Exception:
            self._available = False

    def is_available(self) -> bool:
        return self._available

    def extract_text(
        self,
        image_input: Union[Image.Image, np.ndarray, bytes],
        languages: Optional[List[str]] = None,
    ) -> OCRResult:
        if not self.is_available():
            return OCRResult(
                text="",
                confidence=0.0,
                engine_name=self.name,
                status="FAILED",
                error_message="Tesseract executable or language data not installed on system.",
            )

        try:
            import pytesseract
            from pytesseract import Output

            # Default to Tamil + English
            lang_str = "+".join(languages) if languages else "tam+eng"

            # Convert numpy to PIL if needed
            if isinstance(image_input, np.ndarray):
                pil_img = Image.fromarray(image_input)
            elif isinstance(image_input, bytes):
                import io
                pil_img = Image.open(io.BytesIO(image_input))
            else:
                pil_img = image_input

            data = pytesseract.image_to_data(
                pil_img,
                lang=lang_str,
                output_type=Output.DICT,
            )

            texts = []
            confidences = []
            boxes = []

            n_boxes = len(data["text"])
            for i in range(n_boxes):
                word = data["text"][i].strip()
                conf = float(data["conf"][i])
                if word and conf > 0:
                    texts.append(word)
                    confidences.append(conf)
                    boxes.append({
                        "word": word,
                        "confidence": conf / 100.0,
                        "bbox": [data["left"][i], data["top"][i], data["width"][i], data["height"][i]],
                    })

            full_text = " ".join(texts)
            avg_conf = (sum(confidences) / len(confidences) / 100.0) if confidences else 0.0

            status = "SUCCESS" if full_text.strip() else "BLANK"

            return OCRResult(
                text=full_text,
                confidence=avg_conf,
                engine_name=self.name,
                status=status,
                boxes=boxes,
            )

        except Exception as e:
            logger.error(f"Tesseract OCR failed: {e}")
            return OCRResult(
                text="",
                confidence=0.0,
                engine_name=self.name,
                status="FAILED",
                error_message=str(e),
            )
