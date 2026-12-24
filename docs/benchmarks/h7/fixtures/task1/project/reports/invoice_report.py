"""Export of archived invoices (before 2024) for the auditors."""

from billing.legacy_invoice import render_invoice


def export_archive(invoices) -> str:
    return "\n\n".join(render_invoice(inv["number"], inv["customer"], inv["lines"]) for inv in invoices)
