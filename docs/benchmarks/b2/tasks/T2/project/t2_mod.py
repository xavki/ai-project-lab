class InventoryStore:
    def __init__(self, stock):
        self.stock = dict(stock)
    def allocate_order(self, order_items):
        # BUG: reserves without rollback on failure
        reserved = []
        for item, qty in order_items.items():
            if self.stock.get(item, 0) >= qty:
                self.stock[item] -= qty
                reserved.append(item)
            else:
                return False
        return True
