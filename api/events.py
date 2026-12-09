import time


class Event:
    def __init__(self, event_type: str, details: dict = None):
        self.type = event_type
        self.details = details or {}
        self.timestamp = time.time()


class EventLogger:
    """In-memory history of what happened during the session (requests, detected commands)."""

    def __init__(self):
        self.history = []

    def record(self, event: Event):
        self.history.append(event)

    def trim(self, limit: int):
        if len(self.history) > limit:
            self.history = self.history[-limit:]
