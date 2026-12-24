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
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise ValueError(f"invalid amount: {amount!r}")
        if src == dst:
            raise ValueError("source and destination are the same account")
        for account in (src, dst):
            if account not in self.balances:
                raise KeyError(account)
        if self.balances[src] < amount:
            raise InsufficientFunds(f"{src} has {self.balances[src]}, needs {amount}")
        self.balances[src] -= amount
        self.balances[dst] += amount
        self.history.append((src, dst, amount))
