"""Plain-text rendering of archived invoices."""

from billing.invoice_totals import invoice_total, line_total


def render_invoice(number: str, customer: str, lines) -> str:
    rows = [f"INVOICE {number} - {customer}"]
    for line in lines:
        amount = line_total(line["quantity"], line["unit_price"], line.get("discount_pct", 0))
        rows.append(f"{line['sku']:<10} {line['quantity']:>3} x {line['unit_price']:>8} "
                    f"-{line.get('discount_pct', 0)}%  {amount:>9}")
    rows.append(f"{'TOTAL':<34}{invoice_total(lines):>9}")
    return "\n".join(rows)
