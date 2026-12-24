"""A tiny in-memory bank (amounts in integer cents)."""


class InsufficientFunds(Exception):
    """The source account does not have enough money."""


class Bank:
    def __init__(self):
        self.balances: dict[str, int] = {}
        self.history: list[tuple[str, str, int]] = []

    def open(self, account: str, initial: int = 0) -> None:
        if account in self.balances:
            raise ValueError(f"account exists: {account}")
        self.balances[account] = initial

    def transfer(self, src: str, dst: str, amount: int) -> None:
        """Move `amount` cents from `src` to `dst`. See SPEC.md."""
        self.history.append((src, dst, amount))
        self.balances[src] -= amount
        if self.balances[src] < 0:
            raise InsufficientFunds(src)
        self.balances[dst] = self.balances.get(dst, 0) + amount
