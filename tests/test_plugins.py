import json
import os
import subprocess
import unittest
from unittest import mock

from tests.helpers import api, plugin
from utils.lang import en


def command(**parameters):
    return api.Command(["x"], "x", parameters=parameters)


class PowerConfirmation(unittest.TestCase):
    def setUp(self):
        self.power = plugin("system.power")
        self.power._pending = None
        for target, name in ((self.power, "_run"), (self.power.threading, "Timer"), (api, "say")):
            patcher = mock.patch.object(target, name)
            setattr(self, name.strip("_").lower(), patcher.start())
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(self.power.shutil, "which", return_value="/bin/shutdown")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_nothing_happens_until_confirmed(self):
        self.power.power_off(command(way="off"), "через десять минут")
        self.power.power_reload(command(way="now"))
        self.run.assert_not_called()
        self.timer.assert_not_called()

    def test_confirmed(self):
        self.power.power_off(command(way="off"), "через десять минут")
        self.power.power_confirm()
        self.run.assert_called_once_with("shutdown", "-h", "+10")
        self.power.power_confirm()  # only once
        self.run.assert_called_once()

    def test_confirmed_hours_and_half_hour(self):
        self.power.power_off(command(way="off"), "через два часа")
        self.power.power_confirm()
        self.run.assert_called_with("shutdown", "-h", "+120")
        self.power.power_off(command(way="off"), "через полчаса")
        self.power.power_confirm()
        self.run.assert_called_with("shutdown", "-h", "+30")

    def test_confirmed_now(self):
        self.power.power_reload(command(way="now"))
        self.power.power_confirm()
        self.timer.assert_called_once_with(2.5, self.power._run, ("serpantinum", "reboot"))

    def test_expired(self):
        self.power.power_off(command(way="off"))
        with mock.patch.object(self.power.time, "monotonic", return_value=self.power._pending[3] + 31):
            self.power.power_confirm()
        self.run.assert_not_called()

    def test_cancelled(self):
        self.power.power_off(command(way="off"))
        self.power.power_off(command(way="cancel"))
        self.power.power_confirm()
        self.run.assert_called_once_with("shutdown", "-c")


class NightLight(unittest.TestCase):
    def switch(self, config):
        with mock.patch.object(api.desktop, "run_serp") as run, \
                mock.patch.object(api.desktop, "serp_output", lambda *a: config if a[0] == "config" else "eDP-1"):
            plugin("desktop.actions").night_light(command(way="on"))
        return run

    def test_unreadable_settings_are_not_overwritten(self):
        for config in ("", "error: no daemon", "null"):
            with self.subTest(config):
                self.switch(config).assert_not_called()

    def test_other_settings_are_kept(self):
        run = self.switch('{"scale": 2, "monitors": {}}')
        self.assertEqual(json.loads(run.call_args.args[3]),
                         {"scale": 2, "monitors": {"eDP-1": {"enabled": True}}})


class Compositor(unittest.TestCase):
    def run_action(self, environment, *results, action="close_window", **parameters):
        results = [subprocess.CompletedProcess([], code, output, "") for code, output in results]
        with mock.patch.dict(os.environ, environment, clear=True), \
                mock.patch("api.services.desktop.sp.run", side_effect=results) as run:
            try:
                getattr(plugin("desktop.actions"), action)(command=command(**parameters))
            finally:
                self.commands = [" ".join(call.args[0]) for call in run.call_args_list]

    def test_each_compositor(self):
        for variable, expected in (("NIRI_SOCKET", "niri msg action close-window"), ("SWAYSOCK", "swaymsg kill"),
                                   ("MANGO_INSTANCE_SIGNATURE", "mmsg dispatch killclient"),
                                   ("UMBRIEL_SOCKET", "umbriel msg window-close"),
                                   ("HYPRLAND_INSTANCE_SIGNATURE", "hyprctl dispatch hl.dsp.window.close()")):
            with self.subTest(variable):
                self.run_action({variable: "x"}, (0, "ok\n"))
                self.assertEqual(self.commands, [expected])

    def test_hyprland_without_lua(self):
        self.run_action({"XDG_CURRENT_DESKTOP": "Hyprland"}, (0, "Invalid dispatcher\n"), (0, "ok\n"))
        self.assertEqual(self.commands[1:], ["hyprctl dispatch killactive"])

    def test_workspaces(self):
        for variable, expected in (("NIRI_SOCKET", ["focus-workspace 3", "focus-workspace-down"]),
                                   ("SWAYSOCK", ["workspace number 3", "workspace next"]),
                                   ("MANGO_INSTANCE_SIGNATURE", ["view,3", "viewtoright,0"]),
                                   ("UMBRIEL_SOCKET", ["workspace-switch --index 3", "workspace-next"]),
                                   ("HYPRLAND_INSTANCE_SIGNATURE", ['hl.dsp.focus({ workspace = "3" })',
                                                                    'hl.dsp.focus({ workspace = "+1" })'])):
            for workspace, action in zip(("3", "+1"), expected):
                with self.subTest(variable, workspace=workspace):
                    self.run_action({variable: "x"}, (0, "ok"), action="switch_workspace", workspace=workspace)
                    self.assertTrue(self.commands[0].endswith(" " + action), self.commands)

    def test_failure_is_reported(self):
        with self.assertLogs("service: desktop", "WARNING"), self.assertRaises(RuntimeError):
            self.run_action({"SWAYSOCK": "x"}, (2, ""))


class FindVideo(unittest.TestCase):
    def opened(self, *videos):
        """The id of the video opened when YouTube finds `videos`, each (id, seconds, views)."""
        entries = [{"id": id, "duration": duration, "view_count": views} for id, duration, views in videos]
        with mock.patch("yt_dlp.YoutubeDL") as ydl, mock.patch("webbrowser.open") as browser:
            ydl.return_value.__enter__.return_value.extract_info.return_value = {"entries": entries}
            plugin("web.actions").find_video("про шекспира")
        return browser.call_args.args[0].rpartition("=")[2]

    def test_prefers_popular_and_long(self):
        self.assertEqual(self.opened(("unknown", 900, 200), ("good", 900, 200000)), "good")
        self.assertEqual(self.opened(("short", 20, 50000), ("long", 900, 20000)), "long")

    def test_short_one_far_more_popular(self):
        self.assertEqual(self.opened(("review", 900, 100000), ("trailer", 150, 50000000)), "trailer")

    def test_unknown_views_keep_the_order(self):
        self.assertEqual(self.opened(("first", 900, None), ("second", 900, None)), "first")

    def test_nothing_found(self):
        with mock.patch("yt_dlp.YoutubeDL") as ydl, mock.patch("webbrowser.open") as browser, \
                mock.patch.object(api, "say") as say:
            ydl.return_value.__enter__.return_value.extract_info.return_value = {"entries": []}
            plugin("web.actions").find_video("про шекспира")
        browser.assert_not_called()
        say.assert_called_once()


class Timer(unittest.TestCase):
    def test_duration(self):
        clock = plugin("clock.actions")
        for text, seconds in (("на двадцать пять минут", 1500), ("на пять", 300), ("на тридцать секунд", 30),
                              ("один час двадцать минут", 4800)):
            with self.subTest(text):
                self.assertEqual(clock._parse_duration(text), seconds)
        with mock.patch.object(api, "lang_utils", en):
            self.assertEqual(clock._parse_duration("for twenty five minutes"), 1500)
            self.assertEqual(clock._parse_duration("one hour twenty five minutes"), 5100)

    def test_zero_is_not_started(self):
        clock = plugin("clock.actions")
        with mock.patch.object(clock.threading, "Thread") as thread, mock.patch.object(api, "say"):
            clock.timer("на ноль минут")
        thread.assert_not_called()

    def test_beeps_after_the_announcement(self):
        clock = plugin("clock.actions")
        with mock.patch.object(clock.threading, "Thread") as thread, mock.patch.object(clock.time, "sleep"), \
                mock.patch.object(api, "say"), mock.patch.object(api, "speech") as speech:
            clock.timer("на пять минут")
            thread.call_args.kwargs["target"]()
        self.assertEqual([c[0] for c in speech.method_calls], ["say_sync"] + ["play_sound"] * 6)
