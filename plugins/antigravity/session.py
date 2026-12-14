"""
A conversation with Antigravity through one long-lived headless `agy` process.

agy takes about two seconds to start and then answers any number of messages, so the process is kept running:
messages go to its stdin and events come from its stdout, one JSON object per line
(https://antigravity.google/docs/cli/headless.md).
"""
import json
import logging
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("plugin: antigravity")


class SessionError(Exception):
    pass


class Stopped(Exception):
    """The user stopped the request."""


class Session:
    def __init__(self, command: list, cwd: Path, conversation: str | None = None):
        self.command = command
        self.cwd = cwd
        self.conversation = conversation  # its id; resumed when the process has to be started again
        self._process = None
        self._lock = threading.Lock()  # guards _process
        self._joined = False  # whether the process has joined its conversation
        self._stopped = False

    def start(self) -> subprocess.Popen:
        """The running process, started if there is none."""
        with self._lock:
            if self._process is None or self._process.poll() is not None:
                self._joined = False
                resume = ["--conversation", self.conversation] if self.conversation else []
                self._process = subprocess.Popen(
                    [*self.command, "--input-format", "stream-json", "--output-format", "stream-json", *resume],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                    cwd=self.cwd, start_new_session=True)
            return self._process

    def stop(self):
        """Ends the process along with the command it is running, if any; ask() then raises Stopped."""
        self._stopped = True
        process = self._process
        if process is not None:
            self._kill(process)

    def _kill(self, process):
        with self._lock:
            if self._process is process:  # not already replaced
                self._process = None
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()

    def ask(self, text: str, timeout: float, on_step=None) -> str:
        """
        Sends `text` and returns the answer; on_step(step) is called with each `step_update`. If agy fails before
        it has run any command, it is started again and asked once more.
        """
        self._stopped = False
        for _ in range(2):
            process = self.start()
            timer = threading.Timer(timeout, self._kill, (process,))
            timer.start()
            started = time.monotonic()
            acted = False
            error = "agy exited"
            try:
                process.stdin.write(json.dumps({"event": "user", "message": {"content": text}}) + "\n")
                process.stdin.flush()
                for line in process.stdout:
                    event = json.loads(line)
                    if event["event"] == "init":
                        self.conversation = event["conversation_id"]
                        self._joined = True
                    elif event["event"] == "step_update":
                        step = event["step_update"]
                        if on_step:
                            on_step(step)
                        if step["step_type"] == "tool" and step["state"] == "ACTIVE":
                            acted = True
                            print(f"✓ ⚡ Antigravity: {step['tool_info']['parameters'].get('CommandLine')}")
                    elif event["event"] == "result":
                        if event["result"]["status"] == "SUCCESS":
                            return event["result"]["response"].strip()
                        error = event["result"].get("error")
                        break
            except (OSError, ValueError) as e:
                error = e
            finally:
                timer.cancel()

            self._kill(process)
            process.stdout.close()
            if self._stopped:
                raise Stopped
            if not self._joined:
                self.conversation = None  # it could not be resumed
            if time.monotonic() - started >= timeout:
                raise SessionError(f"no answer in {timeout} s")
            log.warning(f"agy failed on '{text}': {error}")
            if acted:
                break
        raise SessionError(error)
