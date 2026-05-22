import re
from typing import Dict


def parse_invoice_from_ocr(ocr_text: str) -> Dict[str, object]:
    result: Dict[str, object] = {}

    if not ocr_text:
        return result

    invoice_patterns = [
        r'invoice\s*no\.?\s*:?\s*([A-Z]{2}[-\/]?N\d{1,2}\/?\d{2}[-\/]?\d{2}\/?\d{3})',
        r'invoice\s*no\.?\s*:?\s*([A-Za-z0-9\/\-]+)',
        r'invoice\s*#?\s*[:#]?\s*([A-Za-z0-9\-\/]+)',
        r'inv\s*#?\s*[:#]?\s*([A-Za-z0-9\-\/]+)',
        r'number\s*[:#]?\s*([A-Za-z0-9\-\/]+)',
    ]
    for pattern in invoice_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            invoice_num = match.group(1).strip()
            if invoice_num.lower() not in {"no", "number", "dated", "date"}:
                result["invoice_number"] = invoice_num
                break

    date_patterns = [
        r'invoice\s*date\s*:?\s*(\d{1,2}[-/.][A-Za-z]{3}[-/.]\d{2})',
        r'date\s*[:#]?\s*(\d{1,2}[\-/\.]\d{1,2}[\-/\.]\d{2,4})',
        r'\b(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})\b',
    ]
    for pattern in date_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            result["invoice_date"] = match.group(1).strip()
            break

    amount_patterns = [
        r'total\s*invoice\s*amount\s*[:#]?\s*[\$₹]?\s*([0-9,]+\.\d{2})',
        r'grand\s*total\s*[:#]?\s*[\$₹]?\s*([0-9,]+\.\d{2})',
        r'amount\s*due\s*[:#]?\s*[\$₹]?\s*([0-9,]+\.\d{2})',
        r'\btotal\s*[:#]?\s*[\$₹]?\s*([0-9,]+\.\d{2})',
    ]
    for pattern in amount_patterns:
        match = re.search(pattern, ocr_text, re.IGNORECASE)
        if match:
            try:
                result["total_amount"] = float(match.group(1).replace(",", ""))
                break
            except ValueError:
                continue

    tax_match = re.search(r'(igst|cgst|sgst|tax\s*amount)\D*([0-9,]+\.\d{2})', ocr_text, re.IGNORECASE)
    if tax_match:
        try:
            result["tax_amount"] = float(tax_match.group(2).replace(",", ""))
        except ValueError:
            pass

    gst_match = re.search(r'([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z0-9]{3})', ocr_text, re.IGNORECASE)
    if gst_match:
        result["gst_number"] = gst_match.group(1).strip()

    po_match = re.search(r'\b(?:po|purchase\s*order)\s*[:#]?\s*([A-Za-z0-9\-\/]+)', ocr_text, re.IGNORECASE)
    if po_match:
        result["po_number"] = po_match.group(1).strip()

    currency_match = re.search(r'([$€£₹])|\b(INR|USD|EUR|GBP|JPY)\b', ocr_text, re.IGNORECASE)
    if currency_match:
        symbol = currency_match.group(0).upper()
        if symbol in {"$", "USD"}:
            result["currency"] = "USD"
        elif symbol in {"€", "EUR"}:
            result["currency"] = "EUR"
        elif symbol in {"£", "GBP"}:
            result["currency"] = "GBP"
        elif symbol in {"₹", "INR"}:
            result["currency"] = "INR"
        elif symbol == "JPY":
            result["currency"] = "JPY"

    for line in ocr_text.splitlines():
        line = line.strip()
        if line and len(line) > 2:
            result["vendor_name"] = line[:100]
            break

    return result