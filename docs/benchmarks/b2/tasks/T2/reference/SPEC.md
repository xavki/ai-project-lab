# SPEC: T2 - Inventory Transaction Rollback
Requirements:
- R1: Reserve items for multi-item order.
- R2: If any item in order cannot be allocated, rollback all reserved items in that order atomically.
