import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from api import shown
from app.early import Ran
from tests.helpers import api, assistant
from tests.test_antigravity import load_antigravity
from tests.test_life import client
from utils.constants import DEFAULT_CONFIG_DIR, DEFAULT_PLUGINS_DIR
from utils.system import load_yaml

load_antigravity()
agent = sys.modules["plugins.antigravity.shown"]

ENTRIES = {
    "org.telegram.desktop": "[Desktop Entry]\nName=Telegram\nIcon=org.telegram.desktop\nExec=Telegram -- %U\n"
                            "[Desktop Action quit]\nName=Quit\nExec=Telegram -quit",
    "writer": "# A comment\n[Desktop Entry]\nName=LibreOffice Writer\nIcon=writer\nExec=libreoffice --writer %U",
    "calc": "[Desktop Entry]\nName=LibreOffice Calc\nIcon=calc\nExec=libreoffice --calc %U",
    "com.discordapp.Discord": "[Desktop Entry]\nName=Discord\nIcon=discord\nExec=flatpak run com.discordapp.Discord",
    "nvim": "[Desktop Entry]\nName=Neovim wrapper\nIcon=nvim\nExec=nvim %F",
}


def said(view):
    return view["done"], view.get("detail"), view.get("app")


class WithPrograms(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        (Path(directory.name) / "applications").mkdir()
        for name, entry in ENTRIES.items():
            (Path(directory.name) / "applications" / f"{name}.desktop").write_text(entry)
        patcher = mock.patch.dict(os.environ, {"XDG_DATA_HOME": directory.name, "XDG_DATA_DIRS": "/nowhere"})
        patcher.start()
        self.addCleanup(patcher.stop)


class Described(unittest.TestCase):
    def test_every_command_has_a_view(self):
        files = [DEFAULT_CONFIG_DIR / "commands.yaml", *DEFAULT_PLUGINS_DIR.glob("*/commands.yaml")]
        for file in files:
            for name, command in load_yaml(str(file)).items():
                with self.subTest(file=file, command=name):
                    self.assertLessEqual({"icon", "doing", "done"}, command["show"].keys())
                    self.assertIn(command["show"]["icon"], shown.ICONS)

    def test_colours(self):
        self.assertEqual(shown.view("telegram", "", "")["color"], "#2aabee")
        self.assertEqual(shown.view("telegram", "", "", color="#ffffff")["color"], "#ffffff")
        self.assertNotIn("color", shown.view("T", "", ""))  # a character of its own
        for name, icon in shown.ICONS.items():
            self.assertRegex(icon["color"], "^#[0-9a-f]{6}$", name)

    def test_icons_of_the_agents_commands(self):
        for words, about in agent._known.items():
            with self.subTest(words):
                self.assertEqual(len(about["show"]), 3)
                self.assertIn(about["show"][0], shown.ICONS)


class Opened(WithPrograms):
    def test_programs(self):
        for command, expected in (
                (["Telegram"], ("Opened app", "Telegram", "org.telegram.desktop")),
                (["libreoffice", "--writer"], ("Opened app", "LibreOffice Writer", "writer")),
                (["flatpak", "run", "com.discordapp.Discord"], ("Opened app", "Discord", "discord")),
                (["kitty", "-e", "nvim"], ("Opened app", "Neovim", "nvim")),
                (["killall", "Telegram"], ("Closed app", "Telegram", "org.telegram.desktop")),
                (["serpantinum", "msg", "toggle", "calendar"], ("Opened panel", "Calendar", None)),
                (["xdg-open", "/tmp"], ("Opened folder", "tmp", None)),
                (["xdg-open", "https://lichess.org"], ("Opened site", "Lichess", None))):
            with self.subTest(command):
                self.assertEqual(said(shown.opened(command)), expected)
        self.assertIsNone(shown.opened(["bluetoothctl", "power", "on"]))

    def test_addresses(self):
        for url, expected in (
                ("https://www.youtube.com/watch?v=jNQXAC9IVRw", ("Opened YouTube video", None, None)),
                ("https://youtu.be/jNQXAC9IVRw?t=3", ("Opened YouTube video", None, None)),
                ("https://www.youtube.com", ("Opened site", "YouTube", None)),
                ("https://www.youtube.com/results?search_query=lofi+beats", ("Searched YouTube", "lofi beats", None)),
                ("https://mail.google.com/mail", ("Opened site", "Gmail", None)),
                ("https://www.google.com/search?q=nix", ("Searched the web", "nix", None)),
                ("https://notgoogle.com", ("Opened site", "notgoogle.com", None))):
            with self.subTest(url):
                self.assertEqual(said(shown.page(url)), expected)

    def test_video_is_looked_up(self):
        about = {"title": "Me at the zoo", "author_name": "jawed"}
        with mock.patch("requests.get", return_value=mock.Mock(json=lambda: about)):
            found = shown.look_up("https://youtu.be/jNQXAC9IVRw")
        self.assertEqual((found["detail"], found["preview"]["subtitle"]), ("Me at the zoo", "jawed"))
        self.assertIn("jNQXAC9IVRw", found["preview"]["image"])
        self.assertEqual(shown.look_up("https://lichess.org"), {})


class Commands(WithPrograms):
    def run_command(self, phrase, early=None):
        api.conversations.messages.clear()
        with mock.patch.object(api, "say"):
            assistant.handle(phrase, early)
            for _ in range(200):
                message = next(m for m in api.conversations.messages if m["type"] == "tool")
                if message["state"] != "running":
                    break
                time.sleep(0.01)
        return message

    def test_program(self):
        with mock.patch.object(api.desktop, "launch_app", return_value=True):
            message = self.run_command("открой телеграм")
        self.assertEqual((message["state"], said(message["parts"][0])),
                         ("done", ("Opened app", "Telegram", "org.telegram.desktop")))

    def test_program_that_is_missing(self):
        with mock.patch.object(api.desktop, "launch_app", return_value=False):
            self.assertEqual(self.run_command("открой телеграм")["state"], "error")

    def test_run_early(self):
        """What the action says is kept until the command is in the conversation."""
        match, _ = api.manager.match("сколько времени")[1][0]
        with mock.patch.object(api, "say"):
            ran = shown.Shown(api.conversations, match.command, "сколько времени")
            future = assistant.do([match.command, ""], shown=ran)
            future.result()
            message = self.run_command("сколько времени", [Ran(match.command, "", ran, future)])
        self.assertRegex(message["parts"][0]["detail"], r"^\d\d:\d\d$")

    def test_outside_of_a_command(self):
        api.show(detail="nothing")


class Agent(WithPrograms):
    def test_commands(self):
        for command, *expected in (
                ("setsid -f Telegram >/dev/null 2>&1", ("Opened app", "Telegram", "org.telegram.desktop")),
                ("life gmail search-emails --limit 5 --query 'an invoice' | jq .", ("Looked for emails", "an invoice", None)),
                ("setsid -f xdg-open 'https://youtu.be/jNQXAC9IVRw' >/dev/null 2>&1 &", ("Opened YouTube video", None, None)),
                ("mkdir -p ~/Notes && echo milk >> ~/Notes/list.md",
                 ("Created folder", "Notes", None), ("Wrote file", "list.md", None)),
                ("playerctl pause; sleep 1\nwpctl set-volume @DEFAULT_AUDIO_SINK@ 40%",
                 ("Paused playback", None, None), ("Set the volume", "40%", None)),
                ("A=1 setsid -f unknown", ("Started", "unknown", None))):
            with self.subTest(command):
                self.assertEqual([said(view) for view in agent.views(command)], expected)

    def test_nothing_is_hidden(self):
        views = agent.views("rm -r 'my files'; playerctl next")
        self.assertEqual((views[0]["done"], views[0]["detail"], views[0]["code"]), ("Ran", "rm -r 'my files'", True))
        for script in ("for f in *; do rm $f; done", "cat <<X\na\nX", "echo 'open", "playerctl next $(rm x)",
                       "playerctl next `rm x`", "(rm x)", "a; b; c; d; e", "echo hi", ""):
            with self.subTest(script):
                self.assertEqual([view["detail"] for view in agent.views(script)], [script])

    def complete(self, command, output):
        message = {"input": command, "output": output, "parts": agent.views(command)}
        with mock.patch.object(api.conversations, "update", lambda message, **fields: message.update(fields)), \
                mock.patch.object(shown, "look_up", return_value={}) as self.look_up:
            agent.complete(message)
        return message["parts"][0].get("detail")

    def test_program_started_by_a_script(self):
        script = 'for app in emacs nvim; do command -v $app && setsid -f $app && echo "Started $app" && exit; done'
        self.assertEqual(self.complete(script, "Started nvim\n"), "Neovim")
        self.assertEqual(self.complete(script, "nothing found\n"), script)

    def test_results(self):
        mails = json.dumps([{"id": 1}, {"id": 2}])
        self.assertEqual(self.complete("life gmail search-emails --query invoice", mails), "invoice, 2 found")
        self.assertEqual(self.complete("life calendar list-events", '{"count": 0, "events": []}'), "none found")
        self.assertEqual(self.complete("life gmail search-emails --query invoice", "no JSON"), "invoice")
        film = json.dumps({"title": "Some Film", "url": "https://example.com/movie/tt1234567"})
        self.assertEqual(self.complete("life streaming open --query 'some film'", film), "Some Film")
        self.look_up.assert_called_once_with("https://example.com/movie/tt1234567")


class Overviews(unittest.TestCase):
    def test_lookups_are_shown(self):
        api.conversations.messages.clear()
        with mock.patch.dict(client.OVERVIEWS, {"mail": lambda: "One mail", "tasks": mock.Mock(side_effect=OSError("off"))}):
            self.assertEqual(client.overviews(["mail", "tasks", "bus"], False), ["One mail"])
        self.assertEqual([(m["name"], m["state"], m["output"]) for m in api.conversations.messages],
                         [("mail", "done", "One mail"), ("tasks", "error", "off")])
