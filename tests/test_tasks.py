"""Background tasks whose failures are logged."""
import unittest
from concurrent.futures import ThreadPoolExecutor

from api.events import EventLogger
from utils.log import submit_logged


class Failures(unittest.TestCase):
    """Errors on threads nobody waits for are logged, and do not stop the others."""

    def test_task_is_logged(self):
        def broken():
            raise ValueError("broken")

        with ThreadPoolExecutor(1) as pool, self.assertLogs("tasks", "ERROR") as logged:
            submit_logged(pool, broken).exception()
            pool.shutdown()
        self.assertIn("broken failed", logged.output[0])

    def test_subscriber(self):
        events, got = EventLogger(), []
        events.subscribe(lambda event: 1 / 0)
        events.subscribe(got.append)
        with self.assertLogs("API: events", "ERROR"):
            events.publish("chat", id="a")
        self.assertEqual([event.type for event in got], ["chat"])
