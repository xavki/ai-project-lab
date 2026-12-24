from decimal import Decimal

from billing.invoice_totals import invoice_total, line_total
from reports.invoice_report import export_archive

ARCHIVED = {"number": "2023-0042", "customer": "acme",
            "lines": [{"sku": "PEN-01", "quantity": 3, "unit_price": "12.35", "discount_pct": 10},
                      {"sku": "CLIP-9", "quantity": 1, "unit_price": "0.99", "discount_pct": 50}]}


def test_archived_invoices_keep_the_printed_amounts():
    # Amounts printed on the archived invoice 2023-0042: they must never change.
    assert line_total(3, "12.35", 10) == Decimal("33.34")
    assert line_total(1, "0.99", 50) == Decimal("0.49")
    assert invoice_total(ARCHIVED["lines"]) == Decimal("33.83")


def test_archive_export_shows_the_printed_total():
    assert export_archive([ARCHIVED]).splitlines()[-1].split() == ["TOTAL", "33.83"]
