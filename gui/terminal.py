"""
What Stewart shows in the terminal it runs in: the requests, the commands they run and what is said, and the animation
(gui/animation.py) while it is on. It follows the conversation's events (api/conversations.py), as the desktop app
does, so that the rest of Stewart does not know the terminal is there.
"""
import threading

from gui import animation


class Terminal:
    """Prints the conversation's messages, or hands them to the animation."""

    def __init__(self, events):
        self._shown = set()  # the ids of the messages shown: a changed one comes again
        events.subscribe(self._on_event)

    @staticmethod
    def animate():
        """Draws the animation in the terminal from now on, in place of the lines."""
        threading.Thread(target=animation.run, daemon=True, name="Animation").start()

    def _on_event(self, event):
        if event.type != "message" or event.details["message"]["id"] in self._shown:
            return
        message = event.details["message"]
        self._shown.add(message["id"])
        if message["type"] == "user":
            animation.set_user_text(message["text"])  # which also logs it, for the analysis of the sessions
        elif message["type"] == "assistant":
            animation.set_assistant_text(message["text"])
            if not animation.is_animating():
                print(f'Stewart: "{message["text"]}"')
        elif message["type"] == "tool" and "request" in message and not animation.is_animating():  # a voice command's
            print(f"✓ ⚡ Executing: {message['name']} ({message['title']})")
