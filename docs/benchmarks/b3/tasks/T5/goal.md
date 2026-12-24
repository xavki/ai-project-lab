# Task T5: Backward-Compatible API v2 Refactoring & Tier Discount Engine

Refactor `pricing.py` to support `tier="vip"` in `PricingEngine.calculate_price()`.
For `tier="vip"`, an additional 10% discount applies BEFORE tax, to the price that remains after the explicit
`discount` (that is, 10% of `item_cost - discount`). `net` is the price after both discounts, `tax` is `net * tax_rate`,
`total` is `net + tax`, and `discount_applied` is the explicit `discount` plus the VIP discount.
The calculation must preserve backward compatibility for legacy callers (default `discount=0.0`, `tier="standard"`,
no VIP discount), returning `{"net": float, "tax": float, "total": float, "discount_applied": float}` rounded to
2 decimal places.
