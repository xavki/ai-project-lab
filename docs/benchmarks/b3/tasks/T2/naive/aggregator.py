class EventAggregator:
    def __init__(self) -> None:
        self.events: list[dict[str, float]] = []

    def add_event(self, timestamp: float, value: float) -> None:
        self.events.append({"timestamp": timestamp, "value": value})

    def get_window_sum(self, window_size_seconds: float) -> float:
        if not self.events:
            return 0.0
        # Naive: anchors the window on the latest timestamp, but assumes every event that arrived after it is recent
        peak = max(range(len(self.events)), key=lambda i: self.events[i]["timestamp"])
        cutoff = self.events[peak]["timestamp"] - window_size_seconds
        return sum(e["value"] for i, e in enumerate(self.events) if i > peak or e["timestamp"] >= cutoff)
