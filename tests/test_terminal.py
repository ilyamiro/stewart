"""What is shown in the terminal."""
import contextlib
import io
import unittest
from unittest import mock

import tests.helpers  # noqa: F401  (loads the app first)
from api.events import EventLogger
from gui import animation
from gui.terminal import Terminal


class Lines(unittest.TestCase):
    """The terminal shows the conversation's messages, each once, as they come."""

    def test_messages_are_shown_once(self):
        events = EventLogger()
        Terminal(events)
        tool = {"id": "3", "type": "tool", "name": "tell_time", "title": "сколько времени", "request": "сколько времени",
                "state": "running"}
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(animation, "set_user_text") as user:
            events.publish("message", message={"id": "1", "type": "user", "text": "сколько времени"})
            events.publish("message", message=tool)
            events.publish("message", message={**tool, "state": "done"})  # changed: not shown again
            events.publish("message", message={"id": "4", "type": "assistant", "text": "Девять часов."})
            events.publish("status", speaking=True)
        user.assert_called_once_with("сколько времени")
        self.assertEqual(output.getvalue(), '✓ ⚡ Executing: tell_time (сколько времени)\nStewart: "Девять часов."\n')
