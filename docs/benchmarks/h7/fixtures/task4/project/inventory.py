"""Stock reservations of the warehouse."""


class OutOfStock(Exception):
    """Not enough available units to reserve."""


class Inventory:
    def __init__(self, stock: dict[str, int]):
        self.available = dict(stock)          # sku -> units that can still be reserved
        self.reservations: dict[int, tuple[str, int]] = {}
        self._next_id = 1

    def reserve(self, sku: str, quantity: int) -> int:
        """Reserve `quantity` units of `sku` and return the reservation id.

        - quantity must be a positive integer (ValueError otherwise);
        - unknown sku: KeyError;
        - not enough available units: OutOfStock, and nothing changes;
        - the reserved units are no longer available.
        """
        raise NotImplementedError

    def release(self, reservation_id: int) -> None:
        """Cancel a reservation: its units become available again.

        Unknown or already released reservation: KeyError.
        """
        raise NotImplementedError
