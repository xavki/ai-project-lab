from aggregator import EventAggregator


def test_in_order_aggregation() -> None:
    agg = EventAggregator()
    agg.add_event(10.0, 100.0)
    agg.add_event(15.0, 200.0)
    agg.add_event(20.0, 300.0)
    assert agg.get_window_sum(10.0) == 600.0


def test_window_is_anchored_on_the_latest_timestamp() -> None:
    agg = EventAggregator()
    agg.add_event(8.0, 50.0)
    agg.add_event(20.0, 300.0)
    agg.add_event(17.0, 100.0)  # arrives last, but 20.0 is the latest timestamp
    assert agg.get_window_sum(10.0) == 400.0
