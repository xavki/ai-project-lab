# Task T2: Event Stream Sliding Window Aggregation

Implement out-of-order timestamp handling in `aggregator.py`.
`EventAggregator.get_window_sum(window_size_seconds)` must calculate the sum of values for all events whose timestamps fall within `[max_timestamp - window_size_seconds, max_timestamp]` (inclusive of bounds), correctly handling events that arrived out of order.
