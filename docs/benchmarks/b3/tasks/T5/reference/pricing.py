from typing import Any


class PricingEngine:
    def calculate_price(
        self,
        item_cost: float,
        tax_rate: float,
        discount: float = 0.0,
        tier: str = "standard",
    ) -> dict[str, Any]:
        base_net = item_cost - discount
        vip_discount = base_net * 0.10 if tier == "vip" else 0.0
        net = base_net - vip_discount
        tax = net * tax_rate
        total = net + tax
        total_discount = discount + vip_discount
        return {
            "net": round(net, 2),
            "tax": round(tax, 2),
            "total": round(total, 2),
            "discount_applied": round(total_discount, 2),
        }
