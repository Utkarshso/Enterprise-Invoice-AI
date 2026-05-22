from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Any
import re


def clean_currency(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (float, int)):
        return float(v)
    if isinstance(v, str):
        clean_str = re.sub(r"[^\d.]", "", v)
        if not clean_str:
            return None
        try:
            return float(clean_str)
        except ValueError:
            return None
    return v


class BoundingBox(BaseModel):
    x_min: int
    y_min: int
    x_max: int
    y_max: int


class LineItem(BaseModel):
    description: Optional[str] = Field(None, description="Description of the item")
    quantity: Optional[float] = Field(None, description="Quantity of items")
    unit_price: Optional[float] = Field(None, description="Price per unit")
    total: Optional[float] = Field(None, description="Total line amount")

    @field_validator("unit_price", "total", "quantity", mode="before")
    @classmethod
    def parse_currency(cls, v):
        return clean_currency(v)


def normalize_currency(v: Any) -> Optional[str]:
    if v is None:
        return None

    raw = str(v).strip().upper()
    if not raw:
        return None

    symbol_map = {
        "₹": "INR",
        "$": "USD",
        "€": "EUR",
        "£": "GBP",
    }

    if raw in symbol_map:
        return symbol_map[raw]

    if "₹" in raw:
        return "INR"
    if "$" in raw:
        return "USD"
    if "€" in raw:
        return "EUR"
    if "£" in raw:
        return "GBP"

    iso_aliases = {
        "INR": "INR",
        "USD": "USD",
        "EUR": "EUR",
        "GBP": "GBP",
        "RS": "INR",
        "RUPEE": "INR",
        "RUPEES": "INR",
        "DOLLAR": "USD",
        "DOLLARS": "USD",
    }
    return iso_aliases.get(raw, raw)


class InvoiceData(BaseModel):
    invoice_number: Optional[str] = Field(None, description="Unique invoice identifier")
    invoice_date: Optional[str] = Field(None, description="Date of the invoice")
    vendor_name: Optional[str] = Field(None, description="Name of the vendor")
    gst_number: Optional[str] = Field(None, description="GST/VAT registration number")
    po_number: Optional[str] = Field(None, description="Purchase order number")
    tax_amount: Optional[float] = Field(None, description="Total tax amount")
    total_amount: Optional[float] = Field(None, description="Total invoice amount")
    currency: Optional[str] = Field("USD", description="ISO currency code")
    line_items: List[LineItem] = Field(default_factory=list)

    @field_validator("total_amount", "tax_amount", mode="before")
    @classmethod
    def parse_currency(cls, v):
        return clean_currency(v)

    @field_validator("currency", mode="before")
    @classmethod
    def parse_currency_code(cls, v):
        return normalize_currency(v) or "USD"


class ProcessingResponse(BaseModel):
    file_id: str
    status: str
    extraction_result: InvoiceData
    validation_errors: List[str] = []
    processing_time: float
