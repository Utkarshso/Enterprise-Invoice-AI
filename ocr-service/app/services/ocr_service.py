from paddleocr import PaddleOCR
from app.config import settings
import logging
import numpy as np

logger = logging.getLogger(__name__)


class OCRService:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(OCRService, cls).__new__(cls)
            cls._instance.initialize()
        return cls._instance

    def initialize(self):
        logger.info("Loading PaddleOCR model...")
        # Force CPU for OCR to save VRAM for VLM
        self.ocr = PaddleOCR(
            use_angle_cls=True,
            lang=settings.PADDLE_LANG,
            use_gpu=False,  # settings.USE_GPU,
            # gpu_id=settings.GPU_ID,
            show_log=False,
        )
        logger.info("PaddleOCR model loaded (CPU Mode).")

    def extract_text(self, image_array: np.ndarray):
        """
        Extract text from an image numpy array.
        Returns a list of tuples: (box, text, confidence)
        """
        try:
            result = self.ocr.ocr(image_array, cls=True)
            # PaddleOCR returns a list of lists (one per page/image). We usually pass one image.
            if not result or result[0] is None:
                return []

            # Use the first result since we process one image at a time
            # result structure: [[[[x1,y1],[x2,y2],[x3,y3],[x4,y4]], (text, confidence)], ...]
            return result[0]
        except Exception as e:
            logger.error(f"Error during OCR extraction: {str(e)}")
            raise e

    def get_all_text(self, image_array: np.ndarray) -> str:
        results = self.extract_text(image_array)
        full_text = " ".join([line[1][0] for line in results])
        return full_text
