from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import uvicorn
import logging
import json
from PIL import Image
import io
import numpy as np
import time

from app.models import InvoiceData, ProcessingResponse
from app.services.ocr_service import OCRService
from app.services.layout_service import LayoutService
from app.services.vlm_service import VLMService
from app.services.validator import ValidatorService
from app.config import settings
from app.invoice_parser import parse_invoice_from_ocr

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("invoice-ocr")

import asyncio
import re

try:
    import pillow_avif
except ImportError:
    pass

# Comprehensive regex-based invoice parser for OCR-only mode
def parse_invoice_from_ocr(ocr_text: str) -> dict:
    """Extract basic invoice fields from OCR text using regex patterns."""
    result = {}
    
    # Debug: Log OCR text for analysis
    logger.info(f"OCR Text length: {len(ocr_text)}")
    logger.info(f"OCR Text preview: {ocr_text[:500]}")
    logger.info(f"OCR Text lines: {len(ocr_text.split(chr(10)))}")
    for i, line in enumerate(ocr_text.split('\n')[:20]):
        logger.info(f"Line {i}: {line}")
    
    # Extract invoice number (comprehensive patterns for all formats)
    invoice_patterns = [
        r'invoice\s*no\.?\s*:?\s*([A-Z]{2}[-\/]?N\d{1,2}\/\d{2}[-\/]?\d{2}\/\d{3})',  # UP-N2/24-25/066
        r'invoice\s*no\.?\s*:?\s*([A-Za-z0-9\/\-]+)',
        r'invoice\s*#?\s*[:#]?\s*([A-Za-z0-9\-\/]+)',
        r'inv\s*#?\s*[:#]?\s*([A-Za-z0-9\-\/]+)',
        r'invoice\s*no\s*[:#]?\s*([A-Za-z0-9\-\/]+)',
        r'number\s*[:#]?\s*([A-Za-z0-9\-\/]+)',
        r'([A-Z]{2,4}-\d{4}-\d{4})',  # Pattern like INV-2026-0001
        r'(INV\d+)',  # Pattern like INV12345
        r'(KT\d+)',  # Pattern like KT1200014310
        r'(KT[-\/]?\d+)',  # Pattern like KT-12345
        r'(\d{6,10})',  # Plain number pattern (longer numbers)
    ]
    for pattern in invoice_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            invoice_num = match.group(1).strip()
            # Filter out common false positives
            if invoice_num not in ['No', 'Number', 'NO', 'Dated', 'Date']:
                result["invoice_number"] = invoice_num
                break
    
    # Extract invoice date and normalize to ISO format
    date_patterns = [
        r'invoice\s*date\s*:?\s*(\d{1,2}-[A-Za-z]{3}-\d{2})',  # 11-Jun-24 format
        r'date\s*[:#]?\s*(\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4})',
        r'invoice\s*date\s*[:#]?\s*(\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4})',
        r'(\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4})',
        r'(\d{1,2}-[A-Za-z]{3}-\d{2})',  # 11-Jun-24 format
    ]
    for pattern in date_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            date_str = match.group(1).strip()
            # Handle DD-Mon-YY format (11-Jun-24)
            if re.match(r'\d{1,2}-[A-Za-z]{3}-\d{2}', date_str):
                try:
                    import datetime
                    date_obj = datetime.datetime.strptime(date_str, '%d-%b-%y')
                    result["invoice_date"] = date_obj.strftime('%Y-%m-%d')
                    break
                except ValueError:
                    pass
            # Normalize to ISO format (DD.MM.YYYY -> YYYY-MM-DD)
            parts = re.split(r'[\/\-\.]', date_str)
            if len(parts) == 3:
                try:
                    day, month, year = parts
                    # Handle 2-digit years
                    if len(year) == 2:
                        year = '20' + year
                    # Normalize to ISO format
                    result["invoice_date"] = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
                    break
                except ValueError:
                    pass
    
    # Extract total amount - prioritize "Total Invoice Amount" pattern
    # Handle "Total Invoice Amount525000.00" (no space)
    ocr_text_no_newlines = ocr_text.replace('\n', ' ')
    amount_patterns = [
        (r'total\s*invoice\s*amount\s*[:#]?\s*[\$₹]?([0-9,]+\.\d{2})', 'final'),  # With space
        (r'total\s*invoice\s*amount([0-9,]+\.\d{2})', 'final'),  # No space version: "Total Invoice Amount525000.00"
        (r'grand\s*total\s*[:#]?\s*[\$₹]?\s*([0-9,]+\.\d{2})', 'final'),
        (r'total\s*[:#]?\s*[\$₹]?\s*([0-9,]+\.\d{2})', 'total'),
        (r'amount\s*due\s*[:#]?\s*[\$₹]?\s*([0-9,]+\.\d{2})', 'final'),
        (r'net\s*amount\s*[:#]?\s*[\$₹]?\s*([0-9,]+\.\d{2})', 'total'),
    ]
    found_final = False
    found_total = None
    for pattern, priority in amount_patterns:
        match = re.search(pattern, ocr_text_no_newlines, re.IGNORECASE)
        if match:
            try:
                amount = float(match.group(1).replace(',', ''))
                if priority == 'final':
                    result["total_amount"] = amount
                    found_final = True
                    logger.info(f"Total amount matched: {amount}")
                    break
                elif not found_final and found_total is None:
                    found_total = amount
            except ValueError:
                pass
    if not found_final and found_total is not None:
        result["total_amount"] = found_total
    
    # Extract tax amount - aggressive pattern to match IGST followed by amount
    tax_patterns = [
        r'igst\s*@?\s*\d+\.?\d*%\s*([0-9,]+\.\d{2})',  # IGST @5.00% 25000.00
        r'igst\s*@?\s*\d+\.?\d*%\n\s*([0-9,]+\.\d{2})',  # IGST @5.00%\n25000.00
        r'cgst\s*@?\s*\d+\.?\d*%\s*([0-9,]+\.\d{2})',
        r'sgst\s*@?\s*\d+\.?\d*%\s*([0-9,]+\.\d{2})',
        r'tax\s*amount\s*[:#]?\s*([0-9,]+\.\d{2})',
    ]
    for pattern in tax_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            try:
                tax_val = float(match.group(1).replace(',', ''))
                # Ensure tax is reasonable (< total if total exists)
                if 'total_amount' not in result or tax_val < result.get('total_amount', 9999999):
                    result["tax_amount"] = tax_val
                    logger.info(f"Tax matched: {tax_val}")
                    break
            except ValueError:
                pass
    
    # Extract GST number - aggressive pattern to match any 15-char alphanumeric GSTIN
    gst_patterns = [
        r'([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[A-Z0-9]{1}[Z]{1}[A-Z0-9]{1})',  # Standard GSTIN format
        r'([A-Za-z0-9]{15})',  # Any 15-char alphanumeric
    ]
    for pattern in gst_patterns:
        match = re.search(pattern, ocr_text)
        if match:
            gst_val = match.group(1).strip()
            # Ensure it looks like a GSTIN (2 digits + 13 alphanum)
            if re.match(r'^[0-9]{2}[A-Z0-9]{13}$', gst_val):
                result["gst_number"] = gst_val
                logger.info(f"GST matched: {gst_val}")
                break
    
    # Extract PO number - aggressive pattern to match any PUR/ followed by digits
    po_patterns = [
        r'([A-Z]{2,4}\/\d{6,})',  # PUR/820801065
        r'([A-Z]{2,4}\/\d+)',  # PUR/123
        r'po\s*[:#]?\s*([A-Za-z0-9\-\/]+)',  # PO: XXX
    ]
    for pattern in po_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            po_num = match.group(1).strip()
            # Filter out common false positives
            if po_num not in ['Ref', '/Ref', 'No', 'Number', 'Date'] and len(po_num) > 3:
                result["po_number"] = po_num
                logger.info(f"PO matched: {po_num}")
                break
    
    # Extract currency symbol or text
    currency_patterns = [
        r'[$€£¥₹]',
        r'(INR|USD|EUR|GBP|JPY)',
    ]
    for pattern in currency_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            symbol = match.group(0)
            if symbol == '$' or symbol.upper() == 'USD': result["currency"] = "USD"
            elif symbol == '€' or symbol.upper() == 'EUR': result["currency"] = "EUR"
            elif symbol == '£' or symbol.upper() == 'GBP': result["currency"] = "GBP"
            elif symbol == '₹' or symbol.upper() == 'INR': result["currency"] = "INR"
            elif symbol == '¥' or symbol.upper() == 'JPY': result["currency"] = "JPY"
            break
    
    # Default to INR for Indian invoices (has GSTIN, State Code)
    if 'currency' not in result and ('GSTIN' in ocr_text or 'State Code' in ocr_text):
        result["currency"] = "INR"
    
    # Extract vendor name - first non-empty line is the seller's company name
    lines = ocr_text.split('\n')
    
    # Take first non-empty line as vendor name, but truncate at address indicators
    for i, line in enumerate(lines[:10]):
        line = line.strip()
        if line:
            # Skip only if it's purely numeric or single character
            if not re.match(r'^[\d\-\$\/]+$', line) and len(line) > 1:
                # Truncate at address indicators
                address_patterns = [r'\bfloor\b', r'\bopp\b', r'\broad\b', r'\bstreet\b', r'\bsector\b', 
                                    r'\bplot\b', r'\bbengaluru\b', r'\bgurgaon\b', r'\bmumbai\b', r'\bdelhi\b',
                                    r'\bchennai\b', r'\bhyderabad\b', r'\bpune\b', r'\bbangalore\b',
                                    r'\d+,\s*\d+', r'\d{6}']  # Pincode pattern
                for pattern in address_patterns:
                    match = re.search(pattern, line, re.IGNORECASE)
                    if match:
                        line = line[:match.start()].strip()
                # Also truncate at common invoice headers
                header_patterns = [r'\btax invoice\b', r'\bgstin\b', r'\bbill to\b', r'\binvoice no\b']
                for pattern in header_patterns:
                    match = re.search(pattern, line, re.IGNORECASE)
                    if match:
                        line = line[:match.start()].strip()
                result["vendor_name"] = line[:100]
                logger.info(f"Vendor matched (truncated): {line[:100]}")
                break
    
    # Extract line items (description, quantity, rate, amount)
    line_items = []
    lines = ocr_text.split('\n')
    for i, line in enumerate(lines):
        line = line.strip()
        # Skip if line is empty or too short
        if not line or len(line) < 10:
            continue
        # Skip header lines
        if any(word in line.lower() for word in ['description', 'item', 'qty', 'quantity', 'price', 'amount', 'total', 'rate', 'hsn', 'sac']):
            continue
        # Look for lines with amounts (potential line items)
        amount_matches = re.findall(r'([0-9,]+\.\d{2})', line)
        if len(amount_matches) >= 2:  # At least 2 amounts (rate and total)
            try:
                # Extract description (text before first number)
                parts = re.split(r'\d', line, 1)
                description = parts[0].strip() if parts else ""
                # Clean up description
                description = re.sub(r'^[\d\.\-\s]+', '', description)
                description = re.sub(r'^\s*\d+\s*', '', description)
                if not description or len(description) < 3:
                    description = "Item"
                
                # Extract quantities (look for patterns like "55.00 Nos" or "110.00")
                qty_match = re.search(r'(\d+\.?\d*)\s*(nos|pc|ea|each|unit|qty|pcs)', line, re.IGNORECASE)
                quantity = float(qty_match.group(1)) if qty_match else 1
                
                # Extract unit price (first amount)
                unit_price = float(amount_matches[0].replace(',', ''))
                
                # Extract total amount (last amount)
                total_amount = float(amount_matches[-1].replace(',', ''))
                
                line_items.append({
                    "description": description[:100],
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "total": total_amount
                })
            except (ValueError, IndexError):
                pass
    
    if line_items:
        result["line_items"] = line_items
    
    return result

# Lifespan to load models on startup


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load light models immediately
    logger.info("Loading OCR model...")
    OCRService()

    # Load Heavy VLM in background (only if enabled)
    if settings.OLLAMA_ENABLED:
        logger.info("Scheduling VLM model load in background...")
        asyncio.create_task(load_vlm_background())
    else:
        logger.info("VLM disabled - skipping background load")

    yield

    logger.info("Shutting down...")


async def load_vlm_background():
    logger.info("Starting background VLM load...")
    try:
        # Run blocks of blocking code in a thread
        await asyncio.to_thread(VLMService)
        logger.info("VLM Model loaded successfully in background.")
    except Exception as e:
        logger.error(f"Failed to load VLM model in background: {e}")


app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {"status": "ok", "vlm_ready": VLMService.is_ready()}


@app.post("/process-invoice", response_model=ProcessingResponse)
async def process_invoice(file: UploadFile = File(...)):
    start_time = time.time()

    if file.content_type not in ["application/pdf", "image/jpeg", "image/png"]:
        raise HTTPException(status_code=400, detail="Invalid file type")

    try:
        # 1. Read File
        contents = await file.read()
        image = None

        if file.content_type == "application/pdf":
            from pdf2image import convert_from_bytes

            images = convert_from_bytes(contents)
            if images:
                image = images[0]  # Process first page only for now
        else:
            image = Image.open(io.BytesIO(contents)).convert("RGB")

        if image is None:
            raise HTTPException(status_code=400, detail="Could not process image")

        # 2. OCR Step
        logger.info("Running OCR (on CPU)...")
        ocr_service = OCRService()
        image_np = np.array(image)
        ocr_full_text = ocr_service.get_all_text(image_np)
        logger.info(f"OCR Complete. Extracted {len(ocr_full_text)} chars.")

        # 3. VLM Extraction
        if settings.OLLAMA_ENABLED:
            logger.info(
                f"Running VLM Extraction (on CPU)... OCR text length: {len(ocr_full_text)}"
            )
            # Attempt VLM extraction (may fail if Ollama is unreachable or times out).
            json_str = "{}"
            vlm_error = None
            try:
                vlm_service = VLMService()
                json_str = vlm_service.extract_invoice_data(image, ocr_full_text)
                logger.info("VLM Extraction Complete.")
            except Exception as e:
                vlm_error = str(e)
                logger.error(f"VLM extraction failed: {vlm_error}")
                # Fall back to empty JSON so downstream parsing does not crash.
                json_str = "{}"
        else:
            logger.info("VLM Extraction disabled - using OCR-only mode with regex parser")
            # Use regex-based parser to extract fields from OCR text
            parsed_data = parse_invoice_from_ocr(ocr_full_text)
            # Include OCR text in response for debugging
            parsed_data["ocr_text_preview"] = ocr_full_text[:1000]
            json_str = json.dumps(parsed_data)
            vlm_error = None

        # 4. Parse JSON
        try:
            # Clean possible markdown code blocks
            if "```json" in json_str:
                json_str = json_str.split("```json")[1].split("```")[0].strip()
            elif "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0].strip()

            data_dict = json.loads(json_str)
            invoice_data = InvoiceData(**data_dict)
        except Exception as e:
            logger.error(f"JSON Parsing Error: {e} | Raw: {json_str}")
            invoice_data = InvoiceData()

        # 6. Validation
        errors = ValidatorService.validate(invoice_data)
        # If VLM extraction failed, include a non-fatal warning so callers see the problem
        if vlm_error:
            errors = errors or []
            errors.insert(0, f"VLM extraction failed: {vlm_error}")

        process_time = time.time() - start_time

        return ProcessingResponse(
            file_id=file.filename,
            status="completed" if not errors else "completed_with_errors",
            extraction_result=invoice_data,
            validation_errors=errors,
            processing_time=process_time,
        )

    except Exception as e:
        logger.error(f"Processing failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=5000, reload=True)
