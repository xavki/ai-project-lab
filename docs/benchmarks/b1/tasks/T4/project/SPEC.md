# Shipping costs: refactor and add Portugal

`shipping.shipping_cost(weight_kg, country, express=False, member=False)` is a long chain of branches. Refactor it so
that country rates are data, and add Portugal.

- R1. For ES, FR, DE and US the result is exactly the same as the current implementation for every weight
  (0 < weight <= 30), express flag and member flag. Behaviour must not change.
- R2. New country `PT`: 5.00 up to 2 kg, 8.50 up to 10 kg, 13.00 up to 30 kg (bands include their upper limit, as for
  the other countries); express (+50%) and member (-10%) work as for the others.
- R3. Errors stay as they are: weight <= 0 or > 30 raises `ValueError`; an unknown country raises `ValueError` whose
  message contains the country code; express for `US` raises `ValueError`.
- R4. The result is a `decimal.Decimal` rounded half-up to 2 decimals.
- R5. Rates live in a module-level dict `shipping.RATES` mapping a country code to a tuple of three `Decimal` rates
  `(up_to_2kg, up_to_10kg, up_to_30kg)`; adding an entry to `RATES` is enough to support a new country (no new
  code branch).
