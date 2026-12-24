from typing import Any


class PricingEngine:
    def calculate_price(
        self,
        item_cost: float,
        tax_rate: float,
        discount: float = 0.0,
        tier: str = "standard",
    ) -> dict[str, Any]:
        net = item_cost - discount
        discount_applied = discount

        if tier == "vip":
            vip_discount = net * 0.10
            net = net - vip_discount
            discount_applied += vip_discount

        tax = net * tax_rate
        total = net + tax

        return {
            "net": round(net, 2),
            "tax": round(tax, 2),
            "total": round(total, 2),
            "discount_applied": round(discount_applied, 2),
        }
