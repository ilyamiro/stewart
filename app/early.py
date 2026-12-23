"""
Early execution of voice commands from Vosk's partial transcript (the utterance so far).

In "turn the volume up and open files" nothing said later can change the volume command once "open files"
has begun, so it runs then instead of after the whole utterance has ended. A command runs early when what
follows it can only be another command:
  - the next command is already complete in the transcript, or
  - the two words after it begin a command. One word is not enough: "на" begins commands too, and
    "сделай громче на двадцать" must wait for "двадцать".
Its context then ends where the next command begins, as in the final transcript. The last command always
waits for the end of the utterance, and commands run in the order they were said: each action waits for the one
before it to end. None runs early unless commands account for all said until then. Commands taking free text
(`continues`, e.g. a search query) never run early: Vosk keeps revising such text until the very end, even inserting
words no partial transcript had.

Vosk revises the newest words of a partial transcript (a spurious last word often appears and vanishes),
so a decision is acted on only once a newer, different partial transcript repeats it. What actions say is
held until the utterance ends, because speaking stops the listening.
"""
import logging
from collections import namedtuple

from api.shown import Shown

log = logging.getLogger("app: early")

# A command run early: its context, how the desktop app shows it, and the future of its action (None if it has none)
Ran = namedtuple("Ran", "command context shown future", defaults=(None, None))


class EarlyCommands:
    """Decides from the partial transcripts which commands run early, and runs them."""

    def __init__(self, app):
        self.app = app
        self.executed = []  # [Ran] run early during the current utterance, in order
        self._pending = None  # (Command, context, said, evidence) decided on the previous partial transcript
        self._last_partial = ""

    def update(self, partial):
        """Feeds Vosk's current partial transcript ("" once the utterance is over)."""
        if not partial:
            if self._last_partial:
                self.finish()
            return
        if partial == self._last_partial:
            return
        self._last_partial = partial

        decision = self._decide(partial)
        pending, self._pending = self._pending, decision
        if decision is not None and pending is not None and decision[0] is pending[0] and decision[1:] == pending[1:]:
            self._pending = None
            self._run(*decision[:3])

    def take(self):
        """The commands run early in the utterance that just ended; the final transcript skips them."""
        executed, self.executed = self.executed, []
        return executed

    def finish(self):
        """Ends the utterance: says what was held and resets."""
        self.executed = []
        self._pending = None
        self._last_partial = ""
        self.app.api.speech.release()

    def _decide(self, partial):
        """(command, context, said, evidence) for the next command to run early, or None while it must wait."""
        request = self.app.wake.request(partial)
        if not request:
            return None
        manager = self.app.api.manager
        tokens, matches = manager.match(request)
        done = len(self.executed)
        if len(matches) <= done:
            return None
        # The commands already run must still lead the transcript; if Vosk revised it, the rest is left
        # to the final transcript.
        for ran, (match, _) in zip(self.executed, matches):
            if match.command is not ran.command:
                return None

        match, context = matches[done]
        if match.command.continues:
            return None
        if done + 1 < len(matches):
            start = matches[done + 1][0].start
            evidence_end = matches[done + 1][0].end
        else:
            start = manager.command_start_after(tokens, match.end)
            if start is None:
                return None
            context = manager.context(match.command, tokens, match.end, start, True)
            evidence_end = start + 1
        # In "I think something is wrong with the volume" words of commands are no orders: like the whole request at its
        # end, what was said up to here must be commands only.
        if not self.app._understood(request[:tokens[start - 1].end_char]):
            return None
        # The last item, the request up to the words that justified running the command, only serves to
        # compare decisions: those words too must be repeated.
        said = manager.said(request, tokens, match.start if done else 0, start)
        return match.command, context, said, request[:tokens[evidence_end].end_char]

    def _run(self, command, context, request):
        self.app.api.speech.hold()
        log.info(f"Running '{command.action}' before the utterance ended (context: '{context}')")
        shown = Shown(self.app.api.conversations, command, request)
        before = next((ran.future for ran in reversed(self.executed) if ran.future), None)
        self.executed.append(Ran(command, context, shown,
                                 self.app.do([command, context], request=request, shown=shown, after=before)))
