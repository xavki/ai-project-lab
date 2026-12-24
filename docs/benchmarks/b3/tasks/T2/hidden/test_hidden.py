from aggregator import EventAggregator


def test_out_of_order_events() -> None:
    agg = EventAggregator()
    agg.add_event(20.0, 300.0)  # max timestamp added first
    agg.add_event(10.0, 100.0)  # arrived out of order
    agg.add_event(15.0, 200.0)  # arrived out of order
    agg.add_event(5.0, 50.0)    # outside window

    # Max timestamp is 20.0, window 10.0 => timestamps in [10.0, 20.0]
    # Values: 300.0 + 100.0 + 200.0 = 600.0
    assert agg.get_window_sum(10.0) == 600.0


def test_empty_and_exact_boundary() -> None:
    agg = EventAggregator()
    assert agg.get_window_sum(10.0) == 0.0

    agg.add_event(100.0, 50.0)
    agg.add_event(90.0, 25.0)  # exact boundary (100 - 10 = 90)
    assert agg.get_window_sum(10.0) == 75.0
