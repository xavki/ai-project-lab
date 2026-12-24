# Bank transfers

`bank.Bank` keeps balances in integer cents. Implement `Bank.transfer(src, dst, amount)` and `Bank.history`.

- R1. `transfer` moves `amount` cents from account `src` to account `dst`; both must already exist.
- R2. `amount` must be a positive `int` (not `bool`, not `float`, not zero or negative); otherwise `ValueError`.
- R3. If `src` has less than `amount`, raise `InsufficientFunds` (defined in `bank.py`) and change nothing.
- R4. An unknown `src` or `dst` raises `KeyError` and changes nothing (no account is created).
- R5. `src == dst` raises `ValueError`.
- R6. `Bank.history` is a list of `(src, dst, amount)` tuples, one per **successful** transfer, in order; failed
  transfers are not recorded.
- R7. The total amount of money across all accounts never changes because of `transfer` (successful or not).

When several rules apply, they are checked in this order: amount (R2), same account (R5), unknown account (R4),
funds (R3).
