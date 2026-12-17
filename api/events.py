"""The events of the assistant: those published to the desktop app, and the requests of the session."""
import logging
import time

log = logging.getLogger("API: events")


class Event:
    """Something that happened: its `type`, its `details` and when."""

    def __init__(self, event_type: str, details: dict = None):
        self.type = event_type
        self.details = details or {}
        self.timestamp = time.time()


class EventLogger:
    """The requests of the session, which "repeat" goes back through, and the live events for the desktop app."""

    def __init__(self):
        self.history = []
        self._subscribers = []

    def subscribe(self, subscriber):
        """Calls subscriber(event) for each published event, on the publishing thread: it must return at once."""
        self._subscribers.append(subscriber)

    def publish(self, event_type: str, **details):
        """Tells the subscribers what is going on right now; published events are not kept in the history."""
        event = Event(event_type, details)
        for subscriber in self._subscribers:
            try:
                subscriber(event)
            except Exception:
                log.exception(f"{getattr(subscriber, '__qualname__', subscriber)} failed on the event '{event_type}'")

    def record(self, event: Event):
        """Adds `event` to the history of the session."""
        self.history.append(event)

    def trim(self, limit: int):
        """Keeps the latest `limit` events of the history."""
        if len(self.history) > limit:
            self.history = self.history[-limit:]
