from app.models import InvoiceData
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class ValidatorService:
    @staticmethod
    def validate(invoice: InvoiceData) -> list[str]:
        errors = []

        # 1. Validate line items consistency: quantity x unit_price ~= total
        for idx, item in enumerate(invoice.line_items or []):
            if item.quantity is None or item.unit_price is None or item.total is None:
                continue
            expected_total = item.quantity * item.unit_price
            tolerance = max(0.5, 0.02 * abs(expected_total))
            if abs(expected_total - item.total) > tolerance:
                errors.append(
                    f"Line item {idx + 1} total mismatch (qty x unit_price != total)"
                )

        # 2. Validate overall total ~= sum(line_items.total)
        line_totals = [
            item.total for item in (invoice.line_items or []) if item.total is not None
        ]
        if line_totals and invoice.total_amount is not None:
            calculated_total = sum(line_totals)
            total_tolerance = max(1.0, 0.03 * abs(invoice.total_amount))
            if abs(calculated_total - invoice.total_amount) > total_tolerance:
                errors.append("Sum of line item totals does not match total_amount")

        # 3. Validate tax logic: total ~= subtotal + tax
        if (
            line_totals
            and invoice.tax_amount is not None
            and invoice.total_amount is not None
        ):
            subtotal = sum(line_totals)
            expected_with_tax = subtotal + invoice.tax_amount
            tax_tolerance = max(1.0, 0.03 * abs(invoice.total_amount))
            if abs(expected_with_tax - invoice.total_amount) > tax_tolerance:
                errors.append(
                    "Tax consistency check failed (total_amount != subtotal + tax_amount)"
                )

        # 4. Validate Date Format
        if invoice.invoice_date:
            try:
                datetime.fromisoformat(invoice.invoice_date.replace("Z", "+00:00"))
            except Exception:
                # Keep this as warning style in validation output
                errors.append("Invoice date is not in a normalized ISO-like format")

        # 5. Currency consistency / presence
        if not invoice.currency:
            errors.append("Missing currency")

        # 6. Mandatory Fields
        if not invoice.invoice_number:
            errors.append("Missing Invoice Number")
        if not invoice.vendor_name:
            errors.append("Missing Vendor Name")
        if not invoice.total_amount:
            errors.append("Missing Total Amount")

        return errors
