from transformers import LayoutLMv3Processor, LayoutLMv3ForTokenClassification
import torch
from app.config import settings
import logging

logger = logging.getLogger(__name__)

class LayoutService:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(LayoutService, cls).__new__(cls)
            cls._instance.initialize()
        return cls._instance

    def initialize(self):
        logger.info("Initializing LayoutLMv3 Service...")
        # In a real scenario, this would be a fine-tuned model path
        model_id = "microsoft/layoutlmv3-base" 
        
        self.processor = LayoutLMv3Processor.from_pretrained(model_id)
        self.model = LayoutLMv3ForTokenClassification.from_pretrained(model_id)
        logger.info("LayoutLMv3 running on CPU.")
            
    def normalize_box(self, box, width, height):
        return [
            int(1000 * (box[0] / width)),
            int(1000 * (box[1] / height)),
            int(1000 * (box[2] / width)),
            int(1000 * (box[3] / height)),
        ]

    def analyze(self, image, ocr_results):
        """
        Analyze layout using OCR results and image.
        ocr_results expected format from PaddleOCR: [ [[x1,y1],[x2,y2],[x3,y3],[x4,y4]], (text, conf) ]
        """
        width, height = image.size
        
        words = []
        boxes = []
        
        for item in ocr_results:
            # PaddleOCR box is 4 points, we need xmin, ymin, xmax, ymax
            poly = item[0]
            text = item[1][0]
            
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            
            xmin = min(xs)
            ymin = min(ys)
            xmax = max(xs)
            ymax = max(ys)
            
            words.append(text)
            boxes.append(self.normalize_box([xmin, ymin, xmax, ymax], width, height))

        encoding = self.processor(
            image,
            words,
            boxes=boxes,
            return_tensors="pt",
            truncation=True,
            padding="max_length"
        )

        with torch.no_grad():
            outputs = self.model(**encoding)
            
        predictions = outputs.logits.argmax(-1).squeeze().tolist()
        
        # Here we would map predictions to labels if we had a fine-tuned model header/labels
        # For base model, this just returns embeddings/logits essentially useful for downstream
        
        return {"predictions": predictions, "words": words, "boxes": boxes}
