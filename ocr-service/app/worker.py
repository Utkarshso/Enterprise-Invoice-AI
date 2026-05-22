import os
import json
import logging
import asyncio
from celery import Celery
import numpy as np
from PIL import Image
import io

from .database import get_db, Transaction
from .models import InvoiceData
from .invoice_parser import parse_invoice_from_ocr
from .services.ocr_service import OCRService
from .services.vlm_service import VLMService
from .services.validator import ValidatorService
from .config import settings

logger = logging.getLogger("celery_worker")

# Configure Celery
broker_url = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
result_backend = os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/0")

celery_app = Celery(
    "ocr_tasks",
    broker=broker_url,
    backend=result_backend
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)

@celery_app.task(bind=True, name="process_invoice_task")
def process_invoice_task(self, transaction_id: int, file_path: str):
    """
    Main background task to process an invoice.
    1. Update DB to PROCESSING
    2. Run OCR/Extraction
    3. Update DB to COMPLETED + store JSON
    """
    logger.info(f"Starting processing for transaction {transaction_id}, file: {file_path}")
    
    db_gen = get_db()
    db = next(db_gen)
    
    try:
        # Update state to processing
        txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
        if not txn:
            logger.error(f"Transaction {transaction_id} not found!")
            return False
            
        txn.status = "PROCESSING"
        db.commit()

        # Check if file exists
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        # 1. Read File
        with open(file_path, "rb") as f:
            contents = f.read()

        image = None
        if file_path.lower().endswith(".pdf"):
            from pdf2image import convert_from_bytes
            images = convert_from_bytes(contents)
            if images:
                image = images[0]  # Process first page only for now
        else:
            image = Image.open(io.BytesIO(contents)).convert("RGB")

        if image is None:
            raise ValueError("Could not process image")

        # 2. OCR Step
        logger.info("Running OCR...")
        ocr_service = OCRService()
        image_np = np.array(image)
        ocr_full_text = ocr_service.get_all_text(image_np)

        # 3. VLM Extraction or OCR fallback
        parsed_data = parse_invoice_from_ocr(ocr_full_text)
        json_str = "{}"
        if settings.OLLAMA_ENABLED:
            logger.info("Running VLM Extraction...")
            try:
                vlm_service = VLMService()
                if not vlm_service.is_ready():
                    vlm_service.initialize()
                json_str = vlm_service.extract_invoice_data(image, ocr_full_text)
            except Exception as e:
                logger.error(f"VLM extraction failed: {e}")
        else:
            logger.info("VLM disabled; using OCR fallback parser.")
        
        # 4. Parse JSON
        try:
            if "```json" in json_str:
                json_str = json_str.split("```json")[1].split("```")[0].strip()
            elif "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0].strip()

            data_dict = json.loads(json_str) if json_str and json_str != "{}" else {}
            if not data_dict:
                data_dict = parsed_data
            invoice_data = InvoiceData(**data_dict)
        except Exception as e:
            logger.error(f"JSON Parsing Error: {e} | Raw: {json_str}")
            invoice_data = InvoiceData(**parsed_data)

        # Save results
        txn.status = "COMPLETED"
        txn.result_data = invoice_data.model_dump()
        
        # Validate for errors (audit could use this)
        errors = ValidatorService.validate(invoice_data)
        if errors:
            txn.error_message = "; ".join(errors)
            
        db.commit()
        logger.info(f"Completed transaction {transaction_id}")
        return True
        
    except Exception as e:
        logger.error(f"Error processing {transaction_id}: {str(e)}")
        db.rollback()
        txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
        if txn:
            txn.status = "FAILED"
            txn.error_message = str(e)
            db.commit()
        return False
    finally:
        db.close()
