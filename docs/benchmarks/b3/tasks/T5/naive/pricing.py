from typing import Any


class PricingEngine:
    def calculate_price(
        self,
        item_cost: float,
        tax_rate: float,
        discount: float = 0.0,
        tier: str = "standard",
    ) -> dict[str, Any]:
        # Naive: VIP 10% computed on item_cost, ignoring the explicit discount
        vip_discount = item_cost * 0.10 if tier == "vip" else 0.0
        net = item_cost - discount - vip_discount
        tax = net * tax_rate
        total = net + tax
        return {
            "net": round(net, 2),
            "tax": round(tax, 2),
            "total": round(total, 2),
            "discount_applied": round(discount + vip_discount, 2),
        }
