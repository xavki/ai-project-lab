class InventoryStore:
    def __init__(self, stock):
        self.stock = dict(stock)
    def allocate_order(self, order_items):
        for item, qty in order_items.items():
            if self.stock.get(item, 0) < qty:
                return False
        for item, qty in order_items.items():
            self.stock[item] -= qty
        return True
