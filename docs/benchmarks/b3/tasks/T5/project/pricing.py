from typing import Any


class PricingEngine:
    def calculate_price(
        self,
        item_cost: float,
        tax_rate: float,
        discount: float = 0.0,
        tier: str = "standard",
    ) -> dict[str, Any]:
        # BUG: naive tier implementation applies vip discount on total after tax or incorrectly
        net = item_cost - discount
        tax = net * tax_rate
        total = net + tax
        if tier == "vip":
            total = total * 0.90  # BUG: applying 10% off after tax instead of pre-tax net cost
        return {
            "net": round(net, 2),
            "tax": round(tax, 2),
            "total": round(total, 2),
            "discount_applied": round(discount, 2),
        }
