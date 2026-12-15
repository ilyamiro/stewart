import json
import os
import subprocess
import unittest
from unittest import mock

from tests.helpers import api, plugin
from utils.lang import en, ru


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

    def test_suspend_confirmed(self):
        self.power.suspend()
        self.timer.assert_not_called()
        self.power.power_confirm()
        self.timer.assert_called_once_with(2.5, self.power._run, ("serpantinum", "suspend"))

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
    def setUp(self):
        clock = plugin("clock.actions")
        with clock._timers_lock:
            clock._active_timers.clear()
        self.store = {}
        runtime = mock.Mock(
            read=lambda k, d=None: self.store.get(k, d),
            write=lambda k, v: self.store.__setitem__(k, v),
            delete=lambda k: self.store.pop(k, None),
        )
        patcher = mock.patch.object(api, "runtime", runtime)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("_in_shell", "serpantinum"):  # Serpantinum, the desktop shell, is not asked
            patcher = mock.patch.object(clock, name, return_value=None)
            setattr(self, name.strip("_"), patcher.start())
            self.addCleanup(patcher.stop)

    def test_shown_in_the_shell_and_the_app(self):
        from datetime import datetime
        clock = plugin("clock.actions")
        current = [datetime(2026, 12, 15, 10, 0, 0)]
        shown = mock.Mock()
        with mock.patch.object(clock, "_now", side_effect=lambda: current[0]), \
                mock.patch.object(clock, "_ensure_scheduler"), mock.patch.object(api, "say"), \
                mock.patch.object(api, "speech"), mock.patch.object(api, "shown", return_value=shown), \
                mock.patch.object(api, "show") as show:
            clock.timer("на пять минут")
            self.assertGreater(show.call_args.kwargs["until"], 0)  # the app counts down
            clock.timer("на две минуты")
            # The shell has one timer: the one that rings first
            self.assertEqual(self.in_shell.call_args_list, [mock.call(("timer", "start", "300s")),
                                                            mock.call(("timer", "start", "120s"))])
            current[0] = datetime(2026, 12, 15, 10, 2, 0)
            clock._tick()
            self.in_shell.assert_called_with(("timer", "start", "180s"))
            clock.timer_cancel()
        self.in_shell.assert_called_with(("timer", "reset"))
        shown.change.assert_called_with(until=None)  # the cancelled one stops counting


        clock = plugin("clock.actions")
        for text, seconds in (("на двадцать пять минут", 1500), ("на пять", 300), ("на тридцать секунд", 30),
                              ("один час двадцать минут", 4800), ("на полчаса", 1800), ("через полторы минуты", 90)):
            with self.subTest(text):
                self.assertEqual(clock._parse_duration(text), seconds)
        with mock.patch.object(api, "lang_utils", en):
            self.assertEqual(clock._parse_duration("for twenty five minutes"), 1500)
            self.assertEqual(clock._parse_duration("one hour twenty five minutes"), 5100)
            self.assertEqual(clock._parse_duration("for half an hour"), 1800)

    def test_zero_is_not_started(self):
        clock = plugin("clock.actions")
        with mock.patch.object(clock, "_ensure_scheduler") as sched, mock.patch.object(api, "say"):
            clock.timer("на ноль минут")
        sched.assert_not_called()

    def test_beeps_after_the_announcement_with_injected_clock(self):
        from datetime import datetime
        clock = plugin("clock.actions")
        current = [datetime(2026, 12, 15, 10, 0, 0)]
        with mock.patch.object(clock, "_now", side_effect=lambda: current[0]), \
                mock.patch.object(clock, "_ensure_scheduler"), \
                mock.patch.object(api, "say"), mock.patch.object(api, "speech") as speech:
            clock.timer("на пять минут")
            # Not due yet at 10:04
            current[0] = datetime(2026, 12, 15, 10, 4, 0)
            clock._tick()
            self.assertEqual(speech.method_calls, [])
            # Laptop slept and woke at 10:07: wall-clock comparison fires immediately
            current[0] = datetime(2026, 12, 15, 10, 7, 0)
            clock._tick()
        self.assertEqual([c[0] for c in speech.method_calls], ["say_sync"] + ["play_sound"] * 6)
        self.assertEqual(self.store.get(clock.SCHEDULE_KEY, []), [])

    def test_error_while_ringing(self):
        from datetime import datetime, timedelta
        clock = plugin("clock.actions")
        now = datetime(2026, 12, 15, 10, 0)
        with mock.patch.object(clock, "_ensure_scheduler"), mock.patch.object(api, "say_sync", side_effect=OSError), \
                mock.patch.object(api, "play_sound", side_effect=[OSError] + [None] * 6) as beep, self.assertLogs(clock.log):
            for seconds in (1, 2):
                clock._schedule_entry(now + timedelta(seconds=seconds), "Готово", "")
            self.assertEqual(len(clock._tick(now + timedelta(seconds=3))), 2)  # and does not raise
        self.assertEqual(beep.call_count, 7)  # the first timer failed at its first beep, the second rang

    def test_status_and_cancel(self):
        from datetime import datetime
        clock = plugin("clock.actions")
        current = [datetime(2026, 12, 15, 10, 0, 0)]
        with mock.patch.object(clock, "_now", side_effect=lambda: current[0]), \
                mock.patch.object(clock, "_ensure_scheduler"), mock.patch.object(api, "say") as say:
            clock.timer("на пять минут")
            say.reset_mock()
            clock.timer_status()
            self.assertIn("осталось", say.call_args.args[0].lower())
            say.reset_mock()
            clock.timer_cancel()
            self.assertIn("отменён", say.call_args.args[0].lower())
            # Cancelled timer must not ring even after its due time
            current[0] = datetime(2026, 12, 15, 10, 10, 0)
            with mock.patch.object(api, "speech") as speech:
                clock._tick()
            self.assertEqual(speech.method_calls, [])
            say.reset_mock()
            clock.timer_status()
            self.assertIn("нет", say.call_args.args[0].lower())

    def test_date_and_day_of_week(self):
        from datetime import date, datetime
        clock = plugin("clock.actions")
        fixed = datetime(2026, 12, 15, 10, 0)  # Tuesday
        with mock.patch.object(clock, "datetime") as dt_mock, mock.patch.object(api, "say") as say:
            dt_mock.now.return_value = fixed
            clock.tell_date()
            self.assertIn("пятнадцатое декабря", say.call_args.args[0])
        today = date(2026, 12, 15)
        self.assertEqual(clock._resolve_date(month=12, context="двадцать пятого", today=today),
                         date(2026, 12, 25))
        # Without a year, a date that already passed this year means the NEXT one (2027-01-01, not 2026-01-01)
        self.assertEqual(clock._resolve_date(month=1, context="первого", today=today),
                         date(2027, 1, 1))
        # Unless the request is about the past ("был", "was")
        self.assertEqual(clock._resolve_date(month=1, context="был первого", today=today),
                         date(2026, 1, 1))
        self.assertEqual(clock._resolve_date(month=12, context="был 25", today=date(2026, 3, 1)),
                         date(2025, 12, 25))
        with mock.patch.object(api, "lang_utils", en):
            self.assertEqual(clock._resolve_date(month=1, context="1st", today=today), date(2027, 1, 1))
            self.assertEqual(clock._resolve_date(month=1, context="was 1st", today=today), date(2026, 1, 1))
        self.assertEqual(clock._resolve_date(month=1, context="первое 2027", today=today), date(2027, 1, 1))
        self.assertEqual(clock._resolve_date(month=1, context="2027 года первое", today=today), date(2027, 1, 1))
        self.assertEqual(clock._resolve_date(month=1, context="1 2027", today=today), date(2027, 1, 1))
        for context, month, expected in (
            ("первого две тысячи двадцать седьмого года", 1, date(2027, 1, 1)),
            ("первое две тысячи двадцать седьмого", 1, date(2027, 1, 1)),
            ("двадцать пятого две тысячи двадцать пятого года", 12, date(2025, 12, 25)),
            ("девятого тысяча девятьсот сорок пятого года", 5, date(1945, 5, 9)),
            ("двадцать восьмого года первое", 1, date(2028, 1, 1)),
            ("десятого две тысячи десятого", 3, date(2010, 3, 10)),
            ("первого и пятого", 1, None),
        ):
            with self.subTest(context):
                self.assertEqual(clock._resolve_date(month=month, context=context, today=today), expected)
        with mock.patch.object(api, "lang_utils", en):
            for context, expected in (("first twenty twenty eight", date(2028, 1, 1)),
                                      ("twenty fifth two thousand twenty eight", date(2028, 1, 25))):
                with self.subTest(context):
                    self.assertEqual(clock._resolve_date(month=1, context=context, today=today), expected)
        self.assertEqual(clock._resolve_date(offset=1, today=today), date(2026, 12, 16))
        self.assertIsNone(clock._resolve_date(month=2, context="30", today=today))
        with mock.patch.object(api, "say") as say:
            clock.day_for_date(command(month=12), "25 2026")  # 2026-12-25 is Friday
            self.assertIn("пятница", say.call_args.args[0].lower())
        with mock.patch.object(api, "say") as say:
            clock.day_for_date(command(month=1), "первое 2027")  # 2027-01-01 is Friday
            self.assertIn("пятница", say.call_args.args[0].lower())

    def test_persistence_restore_and_missed_announcement(self):
        from datetime import datetime
        clock = plugin("clock.actions")
        t0 = datetime(2026, 12, 15, 10, 0, 0)
        with mock.patch.object(clock, "_now", return_value=t0), \
                mock.patch.object(clock, "_ensure_scheduler"), mock.patch.object(api, "say"):
            clock.timer("на один час")
            clock.timer("на четыре часа")
            clock.timer("на пять минут")
        self.assertEqual(len(self.store[clock.SCHEDULE_KEY]), 3)

        # Restarted at 12:00: the timers for 10:05 and 11:00 were missed, the one for 14:00 goes on
        with clock._timers_lock:
            clock._active_timers.clear()
        t_restart = datetime(2026, 12, 15, 12, 0, 0)
        with mock.patch.object(clock, "_now", return_value=t_restart), \
                mock.patch.object(clock, "_ensure_scheduler"), \
                mock.patch.object(api, "say") as say, \
                mock.patch.object(api, "play_sound") as beep:
            clock.restore_scheduled()
            # Missed entries announced as missed, without ringing
            self.assertEqual(say.call_count, 2)
            beep.assert_not_called()
            spoken = " ".join(c.args[0].lower() for c in say.call_args_list)
            self.assertIn("один час", spoken)
            # Only the one for 14:00 remains persisted
            self.assertEqual(len(self.store[clock.SCHEDULE_KEY]), 1)
            # A second restore does not announce the missed ones again
            say.reset_mock()
            clock.restore_scheduled()
            say.assert_not_called()


class StopwatchAndPomodoro(unittest.TestCase):
    def setUp(self):
        self.clock = plugin("clock.actions")
        self.clock._stopwatch_started_at = None
        self.clock._counting.clear()
        for target, name in ((self.clock, "_in_shell"), (self.clock, "serpantinum"), (api, "say"), (api, "show"),
                             (api, "shown")):
            patcher = mock.patch.object(target, name)
            setattr(self, name.strip("_"), patcher.start())
            self.addCleanup(patcher.stop)

    def test_commands(self):
        from tests.helpers import manager
        for lang, phrase, action, way in (
                ("ru", "запусти помодоро", "pomodoro", "on"), ("ru", "поставь помодоро на паузу", "pomodoro", "off"),
                ("ru", "пропусти перерыв", "pomodoro", "skip"), ("ru", "сколько осталось помодоро", "pomodoro", "status"),
                ("ru", "поставь на паузу помодоро", "pomodoro", "off"), ("en", "start the pomodoro", "pomodoro", "on"),
                ("en", "pause the pomodoro", "pomodoro", "off"), ("en", "skip the break", "pomodoro", "skip"),
                ("ru", "запусти секундомер", "stopwatch", "on")):
            with self.subTest(phrase):
                commands = manager(lang)
                tokens, matches = commands.match(phrase)
                self.assertTrue(commands.understood(tokens, matches, (ru if lang == "ru" else en).is_quantity))
                self.assertEqual([(m.command.action, m.command.parameters.get("way")) for m, _ in matches],
                                 [(action, way)])

    def test_stopwatch_of_the_shell(self):
        self.serpantinum.return_value = None  # without Serpantinum it counts itself
        self.clock.stopwatch(command(way="on"))
        self.in_shell.assert_called_once_with(("stopwatch", "reset"), ("stopwatch", "start"))
        self.assertIn("since", self.show.call_args.kwargs)
        self.clock.stopwatch(command(way="off"))
        self.assertIn("0:00:00", self.show.call_args.kwargs["detail"])
        self.shown.return_value.change.assert_called_with(since=None, until=None, detail="0:00:00")
        # Started in the shell, Stewart stops it and says its time
        self.serpantinum.return_value = json.dumps({"running": True, "elapsedMs": 754000})
        self.clock.stopwatch(command(way="off"))
        self.in_shell.assert_called_with(("stopwatch", "pause"))
        self.assertEqual(self.show.call_args.kwargs["detail"], "0:12:34")

    def test_pomodoro(self):
        self.serpantinum.return_value = None
        self.clock.pomodoro(command(way="on"))
        self.assertIn("Серпантинум", self.say.call_args.args[0])
        self.serpantinum.side_effect = ["", json.dumps({"running": True, "phase": "focus", "remainingMs": 1500000})]
        self.clock.pomodoro(command(way="on"))
        self.assertEqual(self.serpantinum.call_args_list[-2:], [mock.call("pomodoro", "start"),
                                                                mock.call("pomodoro", "status")])
        self.assertEqual(self.show.call_args.kwargs["detail"], "фокус")
        self.assertIn("двадцать пять минут", self.say.call_args.args[0])


class DesktopAndMediaTools(unittest.TestCase):
    def test_extract_workspace_ordinals(self):
        self.assertEqual(api.desktop.extract_workspace("переключи на третий рабочий стол"), "3")
        self.assertEqual(api.desktop.extract_workspace("move window to fourth workspace"), "4")
        self.assertEqual(api.desktop.extract_workspace("workspace 7"), "7")

    def test_move_window_to_workspace_compositors(self):
        for variable, expected in (
            ("HYPRLAND_INSTANCE_SIGNATURE", 'hl.dsp.window.move({ workspace = "3" })'),
            ("NIRI_SOCKET", "move-column-to-workspace 3"),
            ("SWAYSOCK", "move container to workspace number 3"),
            ("MANGO_INSTANCE_SIGNATURE", "tag,3"),
            ("UMBRIEL_SOCKET", "window-move-to-workspace --index 3"),
        ):
            with self.subTest(variable), mock.patch.dict(os.environ, {variable: "x"}, clear=True), \
                    mock.patch("api.services.desktop.sp.run", return_value=subprocess.CompletedProcess([], 0, "ok", "")) as run:
                plugin("desktop.actions").move_window_to_workspace(command(), "на третий рабочий стол")
                self.assertTrue(" ".join(run.call_args.args[0]).endswith(expected))

    def test_read_clipboard(self):
        desk = plugin("desktop.actions")
        # Direct wl-paste --list-types + wl-paste --no-newline flow
        with mock.patch("api.services.desktop.shutil.which", lambda name: "/bin/wl-paste" if name == "wl-paste" else None):
            # Normal text
            with mock.patch("api.services.desktop.sp.run", side_effect=[
                subprocess.CompletedProcess([], 0, "text/plain;charset=utf-8\n", ""),
                subprocess.CompletedProcess([], 0, "hello world", ""),
            ]), mock.patch.object(api, "say") as say:
                desk.read_clipboard()
                self.assertIn("hello world", say.call_args.args[0])

            # Password manager hint: never calls wl-paste --no-newline, never shows or speaks content
            with mock.patch("api.services.desktop.sp.run", side_effect=[
                subprocess.CompletedProcess([], 0, "text/plain\nx-kde-passwordManagerHint\n", ""),
            ]) as run, mock.patch.object(api, "say") as say, mock.patch.object(api, "show") as show:
                desk.read_clipboard()
                self.assertEqual(run.call_count, 1)
                self.assertIn("пароль", say.call_args.args[0].lower())
                show.assert_not_called()

            # Non-text (e.g. image/png) gets its own answer without reading bytes
            with mock.patch("api.services.desktop.sp.run", side_effect=[
                subprocess.CompletedProcess([], 0, "image/png\n", ""),
            ]) as run, mock.patch.object(api, "say") as say:
                desk.read_clipboard()
                self.assertEqual(run.call_count, 1)
                self.assertIn("не текст", say.call_args.args[0].lower())

            # Empty clipboard
            with mock.patch("api.services.desktop.sp.run", side_effect=[
                subprocess.CompletedProcess([], 1, "", "Nothing is copied\n"),
            ]), mock.patch.object(api, "say") as say:
                desk.read_clipboard()
                self.assertIn("пуст", say.call_args.args[0].lower())

            # Long text is truncated
            with mock.patch("api.services.desktop.sp.run", side_effect=[
                subprocess.CompletedProcess([], 0, "UTF8_STRING\n", ""),
                subprocess.CompletedProcess([], 0, "word " * 80, ""),
            ]), mock.patch.object(api, "say") as say:
                desk.read_clipboard()
                self.assertLess(len(say.call_args.args[0]), 320)

        # Missing wl-paste reports unavailable (never falls back to xclip/xsel)
        with mock.patch("api.services.desktop.shutil.which", return_value=None), \
                mock.patch.object(api, "say") as say:
            desk.read_clipboard()
            self.assertIn("не удалось", say.call_args.args[0].lower())

    def test_volume_extremes_clamping_and_readout(self):
        media = plugin("media.actions")
        with mock.patch.object(media.shutil, "which", lambda name: "/bin/wpctl" if name == "wpctl" else None), \
                mock.patch.object(media, "_run") as run:
            media.volume(command(command="set"), "на максимум")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "100%")
            media.volume(command(command="set"), "на половину")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "50%")
            media.volume(command(command="set"), "на минимум")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "0%")
            media.volume(command(command="set"), "150")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "100%")

        with mock.patch.object(media.shutil, "which", lambda name: "/bin/wpctl" if name == "wpctl" else None), \
                mock.patch.object(media.subprocess, "check_output", return_value="Volume: 0.45\n"), \
                mock.patch.object(api, "say") as say:
            media.volume_get()
            self.assertIn("сорок пять", say.call_args.args[0].lower())

        with mock.patch.object(media.shutil, "which", lambda name: "/bin/wpctl" if name == "wpctl" else None), \
                mock.patch.object(media.subprocess, "check_output", return_value="Volume: 0.45 [MUTED]\n"), \
                mock.patch.object(api, "say") as say:
            media.volume_get()
            self.assertIn("выключен", say.call_args.args[0].lower())

    def test_volume_and_brightness_to_vs_by_and_half(self):
        media = plugin("media.actions")
        hw = plugin("system.hardware")

        # Volume: "до N" / "to N" sets; "на N" / "by N" changes; "на половину" / "by half" changes; whole-word min check
        with mock.patch.object(media.shutil, "which", lambda name: "/bin/wpctl" if name == "wpctl" else None), \
                mock.patch.object(media, "_run", return_value=True) as run:
            media.volume(command(command="up"), "до пятидесяти")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "50%")
            media.volume(command(command="down"), "до 20")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "20%")
            media.volume(command(command="up"), "на двадцать")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "20%+")
            media.volume(command(command="down"), "на 15")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "15%-")
            media.volume(command(command="up"), "на половину")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "50%+")
            media.volume(command(command="down"), "на половину")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "50%-")
            media.volume(command(command="up"), "до половины")
            run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "50%")
            with mock.patch.object(api, "lang_utils", en):
                media.volume(command(command="up"), "to fifty")
                run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "50%")
                media.volume(command(command="down"), "to 30")
                run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "30%")
                media.volume(command(command="up"), "by twenty")
                run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "20%+")
                media.volume(command(command="down"), "by half")
                run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "50%-")
                # "min" must not match as substring of "minutes"
                media.volume(command(command="up"), "for 10 minutes")
                run.assert_called_with("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "10%+")

        # Brightness uses the same shared helper
        with mock.patch.object(api.desktop, "serp_output", return_value="60"), \
                mock.patch.object(api.desktop, "run_serp", return_value=True) as serp:
            hw.brightness(command(command="up"), "до пятидесяти")
            serp.assert_called_with("brightness", "set", "50")
            hw.brightness(command(command="down"), "до 20")
            serp.assert_called_with("brightness", "set", "20")
            hw.brightness(command(command="up"), "на двадцать")
            serp.assert_called_with("brightness", "set", "80")
            hw.brightness(command(command="down"), "на половину")
            serp.assert_called_with("brightness", "set", "10")
            with mock.patch.object(api, "lang_utils", en):
                hw.brightness(command(command="up"), "to forty")
                serp.assert_called_with("brightness", "set", "40")
                hw.brightness(command(command="down"), "by half")
                serp.assert_called_with("brightness", "set", "10")

    def test_bare_volume_brightness_and_workspace_never_confirm_noops(self):
        media = plugin("media.actions")
        hw = plugin("system.hardware")
        desk = plugin("desktop.actions")

        # Bare "громкость" says current volume instead of "Да, сэр"
        with mock.patch.object(media.shutil, "which", lambda name: "/bin/wpctl" if name == "wpctl" else None), \
                mock.patch.object(media.subprocess, "check_output", return_value="Volume: 0.70\n"), \
                mock.patch.object(media, "_run") as run, \
                mock.patch.object(api, "say") as say:
            vol_cmd = api.Command(["громкость"], "volume", parameters={"command": "set"}, responses=["Да, сэр"], tts=True)
            media.volume(vol_cmd, "громкость")
            run.assert_not_called()
            self.assertIn("семьдесят", say.call_args.args[0].lower())

        # Bare "яркость" says current brightness instead of "Да, сэр"
        with mock.patch.object(api.desktop, "serp_output", return_value="80"), \
                mock.patch.object(api.desktop, "run_serp") as serp, \
                mock.patch.object(api, "say") as say:
            br_cmd = api.Command(["яркость"], "brightness", parameters={"command": "set"}, responses=["Да, сэр"], tts=True)
            hw.brightness(br_cmd, "яркость")
            serp.assert_not_called()
            self.assertIn("восемьдесят", say.call_args.args[0].lower())

        # Failed brightness read must not confirm
        with mock.patch.object(api.desktop, "serp_output", return_value="-1"), \
                mock.patch.object(api.desktop, "run_serp") as serp, \
                mock.patch.object(api, "say") as say:
            br_up = api.Command(["ярче"], "brightness", parameters={"command": "up"}, responses=["Яркость увеличена, сэр"], tts=True)
            hw.brightness(br_up, "")
            serp.assert_not_called()
            self.assertNotIn("увеличена", say.call_args.args[0].lower())

        # Bare workspace does not default to "+1" and does not switch
        self.assertIsNone(api.desktop.extract_workspace("рабочий стол"))
        with mock.patch.object(api.desktop, "switch_workspace") as sw, mock.patch.object(api, "say") as say:
            ws_cmd = api.Command(["рабочий", "стол"], "switch_workspace", responses=["Переключил, сэр."], tts=True)
            desk.switch_workspace(ws_cmd, "рабочий стол")
            sw.assert_not_called()
            say.assert_not_called()

    def test_pause_resume_and_toggle_playback(self):
        from tests.helpers import manager
        from utils.lang import ru
        media = plugin("media.actions")

        # Matching: explicit pause -> pause_audio, explicit resume -> resume_audio, bare pause -> media_control toggle
        ru_mgr, en_mgr = manager("ru"), manager("en")
        for mgr, helpers, phrase, expected_action in (
            (ru_mgr, ru, "поставь на паузу", "pause_audio"),
            (ru_mgr, ru, "приостанови музыку", "pause_audio"),
            (ru_mgr, ru, "пауза видео", "pause_audio"),
            (ru_mgr, ru, "сними с паузы", "resume_audio"),
            (ru_mgr, ru, "продолжи", "resume_audio"),
            (ru_mgr, ru, "возобнови", "resume_audio"),
            (ru_mgr, ru, "возобнови видео", "resume_audio"),
            (ru_mgr, ru, "пауза", "media_control"),
            (en_mgr, en, "pause music", "pause_audio"),
            (en_mgr, en, "pause video", "pause_audio"),
            (en_mgr, en, "resume", "resume_audio"),
            (en_mgr, en, "unpause", "resume_audio"),
            (en_mgr, en, "resume music", "resume_audio"),
            (en_mgr, en, "pause", "media_control"),
        ):
            with self.subTest(phrase):
                tokens, matches = mgr.match(phrase)
                self.assertTrue(mgr.understood(tokens, matches, helpers.is_quantity))
                self.assertEqual([m.command.action for m, _ in matches], [expected_action])

        # Explicit pause: pauses Stewart mpv if playing AND calls playerctl pause (never play-pause)
        fake_player = mock.Mock(idle_active=False, pause=False)
        with mock.patch.object(api.audio, "_player", fake_player), \
                mock.patch.object(api.desktop, "media_control") as mc:
            media.pause_audio()
            self.assertTrue(fake_player.pause)
            mc.assert_called_once_with("pause")

        # Explicit pause when Stewart is idle: does not touch mpv, only calls playerctl pause
        with mock.patch.object(api.audio, "_player", None), \
                mock.patch.object(api.desktop, "media_control") as mc:
            media.pause_audio()
            mc.assert_called_once_with("pause")

        # Explicit resume: resumes Stewart mpv if paused (without starting external players)
        fake_paused = mock.Mock(idle_active=False, pause=True)
        with mock.patch.object(api.audio, "_player", fake_paused), \
                mock.patch.object(api.desktop, "media_control") as mc:
            media.resume_audio()
            self.assertFalse(fake_paused.pause)
            mc.assert_not_called()

        # Explicit resume when Stewart is not paused: calls playerctl play (never play-pause)
        with mock.patch.object(api.audio, "_player", None), \
                mock.patch.object(api.desktop, "media_control") as mc:
            media.resume_audio()
            mc.assert_called_once_with("play")

        # Bare toggle ("пауза"/"pause") works on Stewart's player when playing or paused, else playerctl play-pause
        fake_playing = mock.Mock(idle_active=False, pause=False)
        with mock.patch.object(api.audio, "_player", fake_playing), \
                mock.patch.object(api.desktop, "media_control") as mc:
            media.media_control(command(control="play-pause"))
            self.assertTrue(fake_playing.pause)
            mc.assert_not_called()
            media.media_control(command(control="play-pause"))
            self.assertFalse(fake_playing.pause)
            mc.assert_not_called()

        with mock.patch.object(api.audio, "_player", None), \
                mock.patch.object(api.desktop, "media_control") as mc:
            media.media_control(command(control="play-pause"))
            mc.assert_called_once_with("play-pause")


class SystemTools(unittest.TestCase):
    def test_disk_status_uses_serpantinum_sysinfo(self):
        status = plugin("system.status")
        sample = json.dumps({
            "temp": 53, "cpu": 8, "diskTotalGb": 468.4, "diskUsedGb": 353.5, "diskPercent": 75,
            "ramPercent": 23, "ramGb": 3.5, "netTx": 0.0, "netRx": 0.0,
        })
        with mock.patch.object(status.sp, "run", return_value=subprocess.CompletedProcess([], 0, sample, "")) as run, \
                mock.patch.object(api, "say") as say:
            status.disk_status()
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["serpantinum-core", "sysinfo"])
            spoken = say.call_args.args[0].lower()
            self.assertIn("триста пятьдесят четыре", spoken)
            self.assertIn("четыреста шестьдесят восемь", spoken)
            self.assertNotIn("свободно", spoken)

        # Missing or failing serpantinum-core reports unavailable (no shutil fallback)
        with mock.patch.object(status.sp, "run", side_effect=FileNotFoundError), \
                mock.patch.object(api, "say") as say:
            status.disk_status()
            self.assertIn("не смог", say.call_args.args[0].lower())

    def test_network_status_uses_serpantinum_watch_network(self):
        status = plugin("system.status")

        def run_with_line(line):
            proc = mock.Mock()
            proc.stdout.readline.return_value = line
            with mock.patch.object(status.sp, "Popen", return_value=proc) as popen, \
                    mock.patch.object(api, "say") as say:
                status.network_status()
                self.assertEqual(popen.call_args.args[0], ["serpantinum-core", "watch", "network"])
                proc.terminate.assert_called_once()
                return say.call_args.args[0].lower()

        # Full Wi-Fi (frequency present)
        spoken = run_with_line('{"connectivity":"full","interfaces":{"lo":{"ipv4":"127.0.0.1"},"wlan0":{"ipv4":"192.0.2.5","frequency":2412}}}\n')
        self.assertIn("вайфа", spoken)

        # Full Ethernet (no frequency)
        spoken = run_with_line('{"connectivity":"full","interfaces":{"lo":{"ipv4":"127.0.0.1"},"eth0":{"ipv4":"192.0.2.10"}}}\n')
        self.assertIn("проводу", spoken)

        # Limited (connected but no internet)
        spoken = run_with_line('{"connectivity":"limited","interfaces":{"lo":{"ipv4":"127.0.0.1"},"wlan0":{"ipv4":"192.0.2.5","frequency":2412}}}\n')
        self.assertIn("интернет", spoken)

        # Captive portal
        spoken = run_with_line('{"connectivity":"portal","interfaces":{"lo":{"ipv4":"127.0.0.1"},"wlan0":{"ipv4":"192.0.2.5","frequency":2412}}}\n')
        self.assertIn("авториз", spoken)

        # None (offline)
        spoken = run_with_line('{"connectivity":"none","interfaces":{"lo":{"ipv4":"127.0.0.1"}}}\n')
        self.assertIn("нет", spoken)

        # Unknown without NetworkManager: judges by non-lo IPv4 address
        spoken = run_with_line('{"connectivity":"unknown","interfaces":{"lo":{"ipv4":"127.0.0.1"},"wlan0":{"ipv4":"192.0.2.5","frequency":5180}}}\n')
        self.assertIn("вайфа", spoken)
        spoken = run_with_line('{"connectivity":"unknown","interfaces":{"lo":{"ipv4":"127.0.0.1"}}}\n')
        self.assertIn("нет", spoken)

        # Missing serpantinum-core -> unavailable (no nmcli/iwgetid/sysfs fallback)
        with mock.patch.object(status.sp, "Popen", side_effect=FileNotFoundError), \
                mock.patch.object(api, "say") as say:
            status.network_status()
            self.assertIn("не удалось", say.call_args.args[0].lower())

    def test_battery_full_state(self):
        import tempfile
        from pathlib import Path
        bat_mod = plugin("system.battery")
        with tempfile.TemporaryDirectory() as tmp:
            bat = Path(tmp) / "BAT0"
            bat.mkdir()
            (bat / "capacity").write_text("100\n")
            (bat / "status").write_text("Full\n")
            with mock.patch.object(bat_mod, "POWER_SUPPLY", Path(tmp)), mock.patch.object(api, "say") as say:
                bat_mod.battery()
                self.assertIn("полностью заряжена", say.call_args.args[0].lower())
