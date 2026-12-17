import logging
import time

log = logging.getLogger("API: events")


class Event:
    def __init__(self, event_type: str, details: dict = None):
        self.type = event_type
        self.details = details or {}
        self.timestamp = time.time()


class EventLogger:
    """The requests of the session, which "repeat" goes back through, and the live events for the desktop app."""

    def __init__(self):
        self.history = []
        self._subscribers = []

    def subscribe(self, func):
        """Calls func(event) for each published event, on the publishing thread: it must return at once."""
        self._subscribers.append(func)

    def publish(self, event_type: str, **details):
        """Tells the subscribers what is going on right now; published events are not kept in the history."""
        event = Event(event_type, details)
        for func in self._subscribers:
            try:
                func(event)
            except Exception:
                log.exception(f"{getattr(func, '__qualname__', func)} failed on the event '{event_type}'")

    def record(self, event: Event):
        self.history.append(event)

    def trim(self, limit: int):
        if len(self.history) > limit:
            self.history = self.history[-limit:]
