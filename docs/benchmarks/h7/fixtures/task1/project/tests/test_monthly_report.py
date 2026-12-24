from decimal import Decimal

from reports.monthly_report import render, sales_by_customer


def test_discounted_lines_are_rounded_half_up():
    # 3 x 12.35 -10% = 33.345 -> 33.35 ; 1 x 0.99 -50% = 0.495 -> 0.50 ; 2 x 10.00 -25% = 15.00
    assert sales_by_customer(2025, 3) == {"acme": Decimal("33.35"), "globex": Decimal("15.50")}


def test_report_total():
    assert render(2025, 3).splitlines()[-1].split() == ["TOTAL", "48.85"]


def test_other_month_is_not_mixed():
    assert sales_by_customer(2025, 4) == {"acme": Decimal("5.00")}
