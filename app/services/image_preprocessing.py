"""Image Preprocessing Service for Document Intelligence and OCR.
Enhances scanned deeds, revenue sketches, and receipts for high-accuracy OCR.
Operates strictly on temporary working copies and preserves original files unmodified.
"""

from typing import Union, Tuple
import cv2
import numpy as np
from PIL import Image
from app.config import logger


class ImagePreprocessingService:
    """Provides OpenCV & Pillow image enhancement and deskewing operations for OCR."""

    @staticmethod
    def to_cv2_image(image_input: Union[Image.Image, np.ndarray, bytes]) -> np.ndarray:
        """Convert various image representations into an OpenCV BGR numpy array."""
        if isinstance(image_input, bytes):
            nparr = np.frombuffer(image_input, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if img is None:
                raise ValueError("Failed to decode image bytes with OpenCV.")
            return img

        if isinstance(image_input, Image.Image):
            # Convert RGB to BGR for OpenCV
            rgb_arr = np.array(image_input)
            if len(rgb_arr.shape) == 2:
                # Grayscale to BGR
                return cv2.cvtColor(rgb_arr, cv2.COLOR_GRAY2BGR)
            elif rgb_arr.shape[2] == 4:
                # RGBA to BGR
                return cv2.cvtColor(rgb_arr, cv2.COLOR_RGBA2BGR)
            else:
                return cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2BGR)

        if isinstance(image_input, np.ndarray):
            if len(image_input.shape) == 2:
                return cv2.cvtColor(image_input, cv2.COLOR_GRAY2BGR)
            return image_input.copy()

        raise TypeError(f"Unsupported image input type: {type(image_input)}")

    @classmethod
    def convert_to_grayscale(cls, img: np.ndarray) -> np.ndarray:
        """Convert image to single-channel 8-bit grayscale."""
        if len(img.shape) == 2:
            return img.copy()
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    @classmethod
    def reduce_noise(cls, gray: np.ndarray) -> np.ndarray:
        """Apply selective median filtering to remove scanner salt-and-pepper noise.
        Maintains Tamil vowel loops and dot accents (pulli).
        """
        return cv2.medianBlur(gray, 3)

    @classmethod
    def enhance_contrast(cls, gray: np.ndarray) -> np.ndarray:
        """Apply CLAHE (Contrast Limited Adaptive Histogram Equalization) to balance
        scanner gradients, dark stamps, and faint legal text.
        """
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        return clahe.apply(gray)

    @classmethod
    def apply_adaptive_threshold(cls, gray: np.ndarray) -> np.ndarray:
        """Apply adaptive Gaussian thresholding for clean binarization."""
        return cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            blockSize=15,
            C=8,
        )

    @classmethod
    def apply_otsu_threshold(cls, gray: np.ndarray) -> np.ndarray:
        """Apply Otsu global thresholding."""
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        return thresh

    @classmethod
    def deskew_image(cls, gray: np.ndarray) -> Tuple[np.ndarray, float]:
        """Detect and correct document skew angle up to +/- 45 degrees."""
        try:
            # Invert colors: text becomes white, background black
            inv = cv2.bitwise_not(gray)
            coords = np.column_stack(np.where(inv > 0))
            if len(coords) < 50:
                return gray, 0.0

            angle = cv2.minAreaRect(coords)[-1]
            # OpenCV angle correction logic
            if angle < -45:
                angle = -(90 + angle)
            elif angle > 45:
                angle = 90 - angle
            else:
                angle = -angle

            # Only correct if skew is significant (greater than 0.5 degrees)
            if abs(angle) > 0.5 and abs(angle) < 45.0:
                (h, w) = gray.shape[:2]
                center = (w // 2, h // 2)
                M = cv2.getRotationMatrix2D(center, angle, 1.0)
                rotated = cv2.warpAffine(
                    gray,
                    M,
                    (w, h),
                    flags=cv2.INTER_CUBIC,
                    borderMode=cv2.BORDER_REPLICATE,
                )
                return rotated, angle
            return gray, 0.0
        except Exception as e:
            logger.warning(f"Deskew failed, returning original: {e}")
            return gray, 0.0

    @classmethod
    def optimize_resolution(cls, img: np.ndarray, min_dimension: int = 1200) -> np.ndarray:
        """Upscale low-resolution scanned pages to guarantee sufficient pixel density for OCR."""
        h, w = img.shape[:2]
        if min(h, w) < min_dimension:
            scale_factor = min_dimension / float(min(h, w))
            new_w = int(w * scale_factor)
            new_h = int(h * scale_factor)
            return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
        return img

    @classmethod
    def preprocess_for_ocr(
        cls,
        image_input: Union[Image.Image, np.ndarray, bytes],
        apply_threshold: bool = False,
    ) -> np.ndarray:
        """Standard high-accuracy preprocessing pipeline for Tamil Nadu property deeds.
        Pipelines:
        1. Convert to OpenCV BGR array.
        2. Optimize resolution if low DPI.
        3. Convert to Grayscale.
        4. CLAHE contrast enhancement.
        5. Light noise filtering.
        6. Deskew orientation correction.
        7. Optional adaptive thresholding.
        """
        # 1. Standardize format
        bgr = cls.to_cv2_image(image_input)

        # 2. Optimize resolution
        scaled = cls.optimize_resolution(bgr)

        # 3. Grayscale
        gray = cls.convert_to_grayscale(scaled)

        # 4. Contrast enhancement
        enhanced = cls.enhance_contrast(gray)

        # 5. Noise reduction
        denoised = cls.reduce_noise(enhanced)

        # 6. Deskew
        deskewed, angle = cls.deskew_image(denoised)

        # 7. Optional thresholding
        if apply_threshold:
            return cls.apply_adaptive_threshold(deskewed)

        return deskewed
