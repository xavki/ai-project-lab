class EventAggregator:
    def __init__(self) -> None:
        self.events: list[dict[str, float]] = []

    def add_event(self, timestamp: float, value: float) -> None:
        self.events.append({"timestamp": timestamp, "value": value})

    def get_window_sum(self, window_size_seconds: float) -> float:
        if not self.events:
            return 0.0
        # BUG: assumes events are added in order and doesn't sort or filter correctly
        cutoff = self.events[-1]["timestamp"] - window_size_seconds
        return sum(e["value"] for e in self.events if e["timestamp"] >= cutoff)
