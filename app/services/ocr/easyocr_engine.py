"""EasyOCR Engine integration for high-accuracy Tamil and English script recognition."""

import io
from typing import List, Optional, Union
import numpy as np
from PIL import Image

from app.config import logger
from app.services.ocr.base_ocr import BaseOCREngine, OCRResult


class EasyOCREngine(BaseOCREngine):
    """EasyOCR implementation utilizing deep learning (PyTorch) for Tamil and English."""

    def __init__(self, languages: Optional[List[str]] = None, use_gpu: bool = False):
        self._languages = languages or ["ta", "en"]
        self._use_gpu = use_gpu
        self._reader = None
        self._available = False
        self._check_availability()

    @property
    def name(self) -> str:
        return "EasyOCR (Tamil + English Deep Learning)"

    def _check_availability(self):
        """Check if easyocr is importable."""
        try:
            import easyocr
            self._available = True
        except ImportError:
            self._available = False

    def is_available(self) -> bool:
        if not self._available:
            self._check_availability()
        return self._available

    def _get_reader(self):
        """Lazy-load the EasyOCR Reader instance upon first OCR call."""
        if self._reader is None:
            import os
            import easyocr
            import easyocr.config as cfg

            # Fix upstream EasyOCR 1.7.x Tamil character set truncation bug
            # The pretrained checkpoint 'tamil.pth' requires 142 characters (143 output classes with CTC blank).
            # Upstream config truncated at 126 characters ('ழ'), missing 16 characters ('வ' through '்').
            tamil_chars = cfg.recognition_models['gen1']['tamil_g1']['characters']
            missing_tamil = "வஷஸஹாிீுூெேைொோௌ்"
            for ch in missing_tamil:
                if ch not in tamil_chars:
                    tamil_chars += ch
            cfg.recognition_models['gen1']['tamil_g1']['characters'] = tamil_chars

            model_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                ".models",
                "easyocr",
            )
            os.makedirs(model_dir, exist_ok=True)
            logger.info(f"Initializing EasyOCR Reader for languages: {self._languages} (GPU={self._use_gpu}, model_dir={model_dir})...")
            # In easyocr, 'ta' is the code for Tamil, 'en' is English
            self._reader = easyocr.Reader(
                self._languages,
                gpu=self._use_gpu,
                model_storage_directory=model_dir,
                user_network_directory=model_dir,
                download_enabled=False,
            )
            logger.info("EasyOCR Reader loaded successfully.")
        return self._reader

    def extract_text(
        self,
        image_input: Union[Image.Image, np.ndarray, bytes],
        languages: Optional[List[str]] = None,
    ) -> OCRResult:
        """Perform text recognition on preprocessed image."""
        if not self.is_available():
            return OCRResult(
                text="",
                confidence=0.0,
                engine_name=self.name,
                status="FAILED",
                error_message="EasyOCR package is not installed.",
            )

        try:
            # Convert input to numpy array
            if isinstance(image_input, bytes):
                img_pil = Image.open(io.BytesIO(image_input))
                img_np = np.array(img_pil)
            elif isinstance(image_input, Image.Image):
                img_np = np.array(image_input)
            elif isinstance(image_input, np.ndarray):
                img_np = image_input.copy()
            else:
                raise TypeError(f"Unsupported image type: {type(image_input)}")

            reader = self._get_reader()
            # detail=1 returns list of (bbox, text, confidence)
            raw_results = reader.readtext(
                img_np,
                detail=1,
                batch_size=4,
                canvas_size=1500,
                paragraph=False,
            )

            texts = []
            confidences = []
            boxes = []

            for bbox, text, conf in raw_results:
                clean_t = text.strip()
                if clean_t:
                    texts.append(clean_t)
                    confidences.append(float(conf))
                    boxes.append({
                        "text": clean_t,
                        "confidence": round(float(conf), 4),
                        "bbox": [[int(pt[0]), int(pt[1])] for pt in bbox] if hasattr(bbox, '__iter__') else None,
                    })

            full_text = "\n".join(texts)
            avg_conf = round((sum(confidences) / len(confidences)) * 100.0, 2) if confidences else 0.0
            status = "SUCCESS" if full_text.strip() else "BLANK"

            return OCRResult(
                text=full_text,
                confidence=avg_conf,
                engine_name=self.name,
                status=status,
                boxes=boxes,
            )

        except Exception as e:
            logger.error(f"EasyOCR extraction failed: {e}")
            return OCRResult(
                text="",
                confidence=0.0,
                engine_name=self.name,
                status="FAILED",
                error_message=str(e),
            )
