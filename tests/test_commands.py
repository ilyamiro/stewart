"""The command matcher, the wake word, patience, early execution and the assistant loop."""
import threading
import time
import unittest
from dataclasses import fields
from unittest import mock

from api.commands import Command, Manager
from api.shown import Shown
from app.early import Ran
from app.patience import Held
from tests.helpers import api, assistant, manager
from utils.lang import lang_helpers, ru


class Power(unittest.TestCase):
    def found(self, lang, request):
        return [(c.action, c.parameters.get("way")) for c, _ in manager(lang).find(request)]

    def test_requested(self):
        for lang, request, expected in (
            ("ru", "выключи компьютер", ("power_off", "off")),
            ("ru", "отключи ноутбук немедленно", ("power_off", "now")),
            ("ru", "перезагрузи компьютер", ("power_reload", "off")),
            ("ru", "не выключай", ("power_off", "cancel")),
            ("en", "shut down the computer", ("power_off", "off")),
            ("en", "reload computer now", ("power_reload", "now")),
            ("en", "cancel shutdown", ("power_off", "cancel")),
        ):
            with self.subTest(request):
                self.assertEqual(self.found(lang, request), [expected])

    def test_mentioned_or_negated(self):
        for lang, request in (
            ("ru", "я выключил компьютер"), ("ru", "мы выключили компьютер вчера"),
            ("ru", "не надо выключить компьютер"), ("ru", "не перезагрузи компьютер"),
            ("en", "do not shut down the computer"), ("en", "don't shut down"),
            ("en", "i will not shut down now"), ("en", "never turn off computer"),
        ):
            with self.subTest(request):
                for _, way in self.found(lang, request):
                    self.assertNotIn(way, ("off", "now"))

    def test_other_commands_stay_fuzzy(self):
        self.assertEqual([c.action for c, _ in manager("ru").find("увеличь яркост")], ["brightness"])


class Endings(unittest.TestCase):
    """Russian words said or heard with another ending than the command has."""

    def found(self, request, *commands):
        """The actions found in `request` among `commands`, given as (phrase, action)."""
        commands = [Command(phrase.split(), action) for phrase, action in commands]
        result = Manager(ru.stem)
        result.add(*commands)
        return [c.action for c, _ in result.find(request)]

    def test_form_known_from_another_phrase(self):
        # "свободной" is a word of "включи режим свободной речи"
        for request, way in (("включи свободной режим", "on"), ("включи свободная режим", "on"),
                             ("выключи свободной режим", "off")):
            with self.subTest(request):
                tokens, matches = api.manager.match(request)
                self.assertEqual([(m.command.action, m.command.parameters.get("way")) for m, _ in matches],
                                 [("grammar_restrict", way)])
                self.assertTrue(api.manager.understood(tokens, matches, api.lang_utils.is_quantity))

    def test_words_of_other_phrases(self):
        # "переведи" is a word of "переведи компьютер в сон", not of "компьютер в спящий режим"
        for request, understood in (("переведи компьютер в спящий режим", True),
                                    ("переведи компьютер в спящий режим маме", False)):
            with self.subTest(request):
                tokens, matches = api.manager.match(request)
                self.assertEqual([m.command.action for m, _ in matches], ["suspend"])
                self.assertEqual(api.manager.understood(tokens, matches, api.lang_utils.is_quantity), understood)

    def test_exact_form_is_preferred(self):
        commands = ("открой файл", "one"), ("открой файлы", "all")
        for order in (commands, commands[::-1]):
            self.assertEqual(self.found("открой файл", *order), ["one"])
            self.assertEqual(self.found("открой файлы", *order), ["all"])

    def test_another_preposition(self):
        commands = ("подключи колонку к блютузу", "connect"),
        for request in ("подключи колонку по блютузу", "колонку подключи блютузу", "подключи колонку к блютузу"):
            with self.subTest(request):
                self.assertEqual(self.found(request, *commands), ["connect"])

    def test_one_word_is_not_enough(self):
        self.assertEqual(self.found("новая музыка", ("музыку", "play"), ("музыка громче", "up")), [])

    def test_reflexive_verb_is_another_word(self):
        commands = ("выключись", "stop"), ("выключись сейчас", "stop"), ("выключи свет", "light")
        for request in ("выключи режим распознавание", "выключи сейчас", "выключи"):
            with self.subTest(request):
                self.assertEqual(self.found(request, *commands), [])

    def test_statements_are_not_orders(self):
        for request in ("ночной режим включён", "почему ночной режим выключен", "я открыл файлы", "окно закрыто"):
            with self.subTest(request):
                self.assertEqual(manager("ru").find(request), [])

    def test_exact_commands_need_their_own_words(self):
        for request in ("выключи компьютера", "выключить компьютеры", "перезагрузи компьютера"):
            with self.subTest(request):
                self.assertEqual(manager("ru").find(request), [])

    def test_no_two_commands_differ_only_in_endings(self):
        seen = {}
        for command in api.manager.commands:
            if len(command.keywords) == 1:
                continue
            does = (command.action, command.parameters)
            words = frozenset(ru.stem(word) if len(word) > 3 else word for word in command.keywords)
            self.assertEqual(seen.setdefault(words, does), does, command.keywords)


class Handle(unittest.TestCase):
    """What App.handle() passes to the actions."""

    def run_request(self, request, early=None):
        with mock.patch.object(assistant._action_executor, "submit") as submit, \
                mock.patch.object(api, "say") as self.say:
            assistant.handle(request, early)
        return [(c.args[0].__name__, c.kwargs["context"]) for c in submit.call_args_list]

    def test_number_of_another_command_is_not_used(self):
        self.assertEqual(self.run_request("сделай громче и поставь таймер на двадцать минут"),
                         [("volume", "сделай громче и"), ("timer", "на двадцать минут")])
        self.assertEqual(self.run_request("сделай громче на десять и увеличь яркость"),
                         [("volume", "на десять"), ("brightness", "увеличь яркость")])

    def test_own_number_before_the_keyword_is_used(self):
        self.assertEqual(self.run_request("через десять минут выключи компьютер"),
                         [("power_off", "через десять минут выключи компьютер")])
        self.assertEqual(self.run_request("открой ютуб и сделай на десять громче")[1],
                         ("volume", "сделай на десять громче"))
        self.assertEqual(self.run_request("открой ютуб и через десять минут выключи компьютер"),
                         [("browser", "открой ютуб"), ("power_off", "через десять минут выключи компьютер")])

    def test_correction_and_conjunction_in_handle(self):
        self.assertEqual(self.run_request("поставь таймер на пять, нет, на десять минут"),
                         [("timer", "на десять минут")])
        self.assertEqual(self.run_request("открой ютуб, нет, телеграм"),
                         [("launch_app", "открой телеграм")])
        self.assertEqual([name for name, _ in self.run_request("открой ютуб и телеграм")],
                         ["browser", "launch_app"])
        self.assertEqual(self.run_request("выключи компьютер, ой, нет"), [])

    def test_early_command_is_not_repeated(self):
        request = "сделай громче и поставь таймер на двадцать минут"
        early = [tuple(api.manager.find(request)[0])]
        self.assertEqual(self.run_request(request, early), [("timer", "на двадцать минут")])

    def test_early_execution_gets_only_its_own_words(self):
        with mock.patch.object(assistant, "do") as do, \
                mock.patch.dict(assistant.config["settings"]["trigger"], {"trigger-mode": "disabled"}):
            assistant.early.update("сделай громче и поставь таймер")
            assistant.early.update("сделай громче и поставь таймер на двадцать")
            assistant.early.finish()
        do.assert_called_once()
        self.assertEqual(do.call_args.kwargs["request"], "сделай громче и")

    def test_reboot_answers_once(self):
        self.run_request("перезагрузи компьютер")
        self.say.assert_not_called()  # its answer is said once its action has ended

    def test_wrong_keyboard_layout(self):
        for request, action in (("cnjg", "stop"), ("Cn.fhn? pfrhjq jryj", "close_window"), ("plhfdcndeq", None),
                                ("cnjg pfdnhf", None), ("make it stop", None)):
            with self.subTest(request), mock.patch.object(assistant, "do") as do:
                assistant.handle(request)
                self.assertEqual([call.args[0][0].action for call in do.call_args_list], [action] if action else [])

    def test_other_ending(self):
        self.assertEqual(self.run_request("включи свободной режим"), [("grammar_restrict", "включи свободной режим")])

    def test_backlight_synonym(self):
        self.assertEqual([n for n, _ in self.run_request("отключи подсветку")], ["backlight"])

    def test_follow_ups(self):
        self.assertEqual(self.run_request("открой ютуб"), [("browser", "открой ютуб")])
        self.assertEqual(self.run_request("и телеграм"), [("launch_app", "открой телеграм")])
        self.assertEqual(self.run_request("то же самое для браузера"), [("launch_app", "открой браузера")])
        self.assertEqual(self.run_request("тоже самое для браузера"), [("launch_app", "открой браузера")])
        self.assertEqual(self.run_request("сделай громче"), [("volume", "сделай громче")])
        self.assertEqual(self.run_request("ещё"), [("volume", "сделай громче")])
        # C1: conversation keeps the user's own words, and trace records what it was read as.
        user_msg = [m for m in api.conversations.messages if m["type"] == "user"][-1]
        self.assertEqual(user_msg["text"], "ещё")
        self.assertEqual(user_msg["trace"]["read_as"], "сделай громче")
        import importlib.util
        from utils.constants import PROJECT_DIR
        spec = importlib.util.spec_from_file_location("sessions", PROJECT_DIR / ".agents/skills/stewart-analyze/scripts/sessions.py")
        sessions_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sessions_mod)
        rendered = "\n".join(line for _, line in sessions_mod.trace(user_msg, False))
        self.assertIn("read as: сделай громче", rendered)

        self.assertEqual(self.run_request("ещё на десять"), [("volume", "на десять")])
        # Unmatched follow-up clears follow-up state and does not hijack.
        self.assertEqual(self.run_request("и напиши маме"), [])
        self.assertEqual(self.run_request("и телеграм"), [])
        # Exact/destructive commands never create a follow-up.
        self.run_request("выключи компьютер")
        self.assertEqual(self.run_request("ещё"), [])

    def test_date_context_keeps_words_before_and_after_month(self):
        ran = self.run_request("какой день недели первое января 2027")
        self.assertEqual([name for name, _ in ran], ["day_for_date"])
        self.assertIn("первое", ran[0][1].lower())
        self.assertIn("2027", ran[0][1])

    def test_repeat_and_repeat_answer(self):
        api.speech.last_spoken = "Сейчас пятнадцать тридцать."
        self.assertEqual(assistant.repeat_answer().say, "Сейчас пятнадцать тридцать.")
        api.speech.last_spoken = ""
        self.assertIn(assistant.repeat_answer().say, api.config["answers"]["nothing_spoken"])
        # repeat skips itself and exact commands like power_off.
        api.events.history.clear()
        api.events.record(api.Event("user_request", {"request": "открой телеграм"}))
        api.events.record(api.Event("user_request", {"request": "выключи компьютер"}))
        api.events.record(api.Event("user_request", {"request": "повтори"}))
        with mock.patch.object(assistant, "handle") as handle:
            assistant.repeat()
        handle.assert_called_once_with("открой телеграм")


class WakeWordAmongCommands(unittest.TestCase):
    """The wake word is no part of the commands, wherever it was said."""

    def test_positions(self):
        manager = assistant.api.manager
        for request, spans in (
            ("стюарт открой файлы и закрой окно", ["открой файлы и", "закрой окно"]),
            ("открой файлы стюарт и закрой окно стюарт", ["открой файлы и", "закрой окно"]),
            ("стоп стюарт стюарт стоп", ["стоп", "стоп"]),
        ):
            with self.subTest(request):
                tokens, matches = manager.match(request)
                said = assistant._parse(request).rest
                self.assertEqual([text for _, _, text in manager._command_spans(said, matches)], spans)
                self.assertTrue(assistant._understood(request))


class OneReading(unittest.TestCase):
    """One command for all the words, rather than several that share them."""

    def commands(self, lang, request):
        _, matches = manager(lang).match(request)
        return [(match.command.action, match.command.parameters.get("command")) for match, _ in matches]

    def test_level_named_in_any_place(self):
        for lang, nouns in (("ru", {"volume": ("громкость",), "brightness": ("яркость",)}),
                            ("en", {"volume": ("volume",), "brightness": ("brightness",)})):
            commands = manager(lang)
            helpers = lang_helpers(lang)
            for command in commands.commands:
                way, words = command.parameters.get("command"), command.keywords
                if way not in ("up", "down") or set(words) & set(nouns.get(command.action, ())):
                    continue
                for noun in nouns.get(command.action, ()):
                    for i in range(len(words) + 1):
                        phrase = " ".join(words[:i] + [noun] + words[i:])
                        with self.subTest(phrase):
                            tokens, matches = commands.match(phrase)
                            if commands.understood(tokens, matches, helpers.is_quantity):
                                self.assertEqual([m.command.action for m, _ in matches], [command.action])
                                self.assertEqual(matches[0][0].command.parameters["command"], way)

    def test_one_command(self):
        for lang, request, expected in (
            ("ru", "сделай тише громкость на двадцать", ("volume", "down")),
            ("ru", "сделай громкость на двадцать громче", ("volume", "up")),
            ("ru", "громкость на тридцать", ("volume", "set")),
            ("en", "turn up the volume by 20", ("volume", "up")),
            ("en", "turn down the brightness to 30", ("brightness", "down")),
            ("en", "calculate 2 to the power of 10", ("calculate", None)),
        ):
            with self.subTest(request):
                self.assertEqual(self.commands(lang, request), [expected])

    def test_several_commands(self):
        for lang, request, expected in (
            ("ru", "сделай тише и открой телеграм", ["volume", "launch_app"]),
            ("ru", "посчитай два плюс два и открой телеграм", ["calculate", "launch_app"]),
            ("ru", "громкость на тридцать и сделай ярче", ["volume", "brightness"]),
            ("ru", "громкость на тридцать и погромче", ["volume", "volume"]),
            ("en", "turn up the volume and turn down the brightness", ["volume", "brightness"]),
        ):
            with self.subTest(request):
                self.assertEqual([action for action, _ in self.commands(lang, request)], expected)


class GuardsAndCorrections(unittest.TestCase):
    """Negation, meta-question, self-correction, contraction, and transposition handling."""

    def actions(self, lang, request):
        return [(c.action, ctx) for c, ctx in manager(lang).find(request)]

    def test_negated_non_exact_commands_do_not_run(self):
        for lang, request in (
            ("ru", "не закрывай окно"), ("ru", "не очищай корзину"), ("ru", "не блокируй компьютер"),
            ("ru", "не включай не беспокоить"), ("en", "don't close window"), ("en", "don't lock screen"),
            ("en", "won't close window"), ("en", "don't turn on do not disturb"),
        ):
            with self.subTest(request):
                self.assertEqual(self.actions(lang, request), [])

    def test_commands_with_inherent_negation_still_match(self):
        self.assertEqual([a for a, _ in self.actions("ru", "не выключай экран")], ["caffeine"])
        self.assertEqual([a for a, _ in self.actions("ru", "не блокируй экран")], ["caffeine"])
        self.assertEqual([a for a, _ in self.actions("ru", "включи не беспокоить")], ["do_not_disturb"])
        self.assertEqual([a for a, _ in self.actions("en", "turn on do not disturb")], ["do_not_disturb"])

    def test_questions_about_commands_do_not_run_them(self):
        for lang, request in (
            ("ru", "как закрыть окно"), ("ru", "как мне очистить корзину"), ("ru", "почему выключить компьютер"),
            ("en", "how to close window"), ("en", "how do i empty trash"), ("en", "why lock screen"),
        ):
            with self.subTest(request):
                self.assertEqual(self.actions(lang, request), [])
        # Question commands whose own keyword is "как"/"how" still work, and "find" keeps its whole query.
        self.assertEqual([a for a, _ in self.actions("ru", "как система")], ["system_status"])
        self.assertEqual([a for a, _ in self.actions("en", "how is the system")], ["system_status"])
        self.assertEqual(self.actions("ru", "найди как закрыть окно"), [("find", "как закрыть окно")])

    def test_self_corrections_and_continues_payloads(self):
        self.assertEqual([a for a, _ in self.actions("ru", "открой ютуб, нет, телеграм")], ["launch_app"])
        self.assertEqual([a for a, _ in self.actions("ru", "сделай громче, нет, тише")], ["volume"])
        self.assertEqual(self.actions("ru", "поставь таймер на пять, нет, на десять минут"),
                         [("timer", "на десять минут")])
        self.assertEqual([a for a, _ in self.actions("en", "open youtube, no, telegram")], ["launch_app"])
        self.assertEqual([a for a, _ in self.actions("en", "turn volume up, actually down")], ["volume"])
        self.assertEqual(self.actions("ru", "открой ютуб, нет, не надо"), [])
        self.assertEqual(self.actions("ru", "открой ютуб, нет, напиши маме"), [])
        self.assertEqual(self.actions("ru", "выключи компьютер, ой, нет"), [])
        # Free-text payloads containing "нет"/"don't" must not be corrupted.
        self.assertEqual(self.actions("ru", "включи песню выхода нет"), [("play_song", "выхода нет")])
        self.assertEqual(self.actions("en", "play don't stop me now"), [("play_song", "don't stop me now")])

    def test_transpositions_and_contractions(self):
        self.assertEqual([a for a, _ in self.actions("en", "opne telegram")], ["launch_app"])
        self.assertEqual([a for a, _ in self.actions("en", "close windwo")], ["close_window"])
        self.assertEqual([a for a, _ in self.actions("ru", "открой юутб")], ["browser"])
        self.assertEqual([a for a, _ in self.actions("en", "what's the time")], ["tell_time"])


class FakeStream:
    def __init__(self, chunks):
        self.chunks = iter(chunks)

    def read(self, *_, **__):
        return next(self.chunks)


class FakeSTT:
    """Each chunk is what listen() recognizes in it; silence is b""."""

    hearing = False

    def __init__(self, chunks):
        self.stream = FakeStream(chunks)
        self.flush = mock.Mock()

    def listen(self, data):
        return [data] if data else []

    def vad(self, data):
        return bool(data)

    def check_speaker(self, _):
        return True


class Patience(unittest.TestCase):
    """What is handled, and after how many seconds of silence since the recognizer gave the last text."""

    def listen(self, *chunks, sounds=()):
        """`chunks` are texts recognized or, as ("...",), words being said; numbers are seconds of silence."""
        held, handled, waited = Held(assistant), [], 0
        settings = assistant.config["settings"]
        with mock.patch.dict(settings, {"patience": 1.0}), mock.patch.dict(settings["trigger"], {"trigger-mode": "disabled"}):
            for chunk in [*chunks, 5]:
                if isinstance(chunk, str):
                    held.add(chunk)
                    waited = 0
                for _ in range(round(chunk * 10) if isinstance(chunk, (int, float)) else 1):
                    if held.is_over(0.1, chunk[0] if isinstance(chunk, tuple) else "", chunk in sounds):
                        handled.append((held.take(), round(waited, 1)))
                    waited += 0.1
        return handled

    def test_commands_at_once(self):
        for said in ("открой телеграм", "стюарт сделай громче", "открой телеграм и сделай тише", "да"):
            with self.subTest(said):
                self.assertEqual(self.listen(said), [(said, 0)])

    def test_other_requests_wait(self):
        (_, short), = self.listen("что у меня на почте")
        (_, name), = self.listen("стюарт")
        (_, open_end), = self.listen("расскажи мне про")
        self.assertAlmostEqual(short, 1, delta=0.2)
        self.assertAlmostEqual(name, 2.5, delta=0.2)
        self.assertEqual(name, open_end)

    def test_thinking_in_between(self):
        self.assertEqual(self.listen("стюарт", 2, "что у меня", 0.5, ("на",), ("на почте",), "на почте")[0][0],
                         "стюарт что у меня на почте")
        self.assertEqual(self.listen("стюарт", 2, "открой телеграм"), [("стюарт открой телеграм", 0)])

    def test_long_words_are_waited_for(self):
        self.assertEqual(self.listen("что у меня", *[("на",)] * 60, "на почте")[0][0], "что у меня на почте")

    def test_noise_does_not_hold_it_forever(self):
        (_, waited), = self.listen("что у меня на почте", 4, sounds=(4,))
        self.assertAlmostEqual(waited, 2.5, delta=0.2)

    def test_talk_before_the_wake_word(self):
        self.assertEqual(self.listen("мама сказала ужин готов", 0.5, "стюарт сделай громче"), [("стюарт сделай громче", 0)])
        self.assertEqual(self.listen("мама сказала ужин готов", 0.5, "привет, стюарт, сделай громче"),
                         [("привет, стюарт, сделай громче", 0)])


class Asleep(unittest.TestCase):
    def test_answers_by_how_long_it_slept(self):
        from app.app import _back
        self.assertEqual([_back(seconds) for seconds in (0, 599, 600, 3599, 3600, 7199, 7200, 21599, 21600, 43199, 43200)],
                         ["default", "default", "short_away", "short_away", "under_hour", "under_hour", "over_hour",
                          "over_hour", "multiple_hours", "multiple_hours", "half_day"])

    def test_listens_falls_asleep_and_is_called(self):
        """The microphone is prepared once; a call with a request runs it, one without is answered."""
        stt = mock.Mock(backend="parakeet")
        with mock.patch.object(assistant, "stt", None), mock.patch.object(assistant, "listen_until_asleep") as recognition, \
                mock.patch.object(assistant, "wait_for_wake", side_effect=["открой ютуб", "", StopIteration]), \
                mock.patch.object(assistant, "handle") as handle, mock.patch.object(api, "say") as say:
            with self.assertRaises(StopIteration):
                assistant.listen(stt)
        self.assertEqual(recognition.call_count, 3)
        stt.set_command_vocabulary.assert_called_once()
        handle.assert_called_once_with("открой ютуб")
        self.assertIn(say.call_args.args[0], api.config["answers"]["default"])


class Wake(unittest.TestCase):
    def wake(self, mode, chunks):
        trigger = assistant.config["settings"]["trigger"]
        with mock.patch.object(assistant, "stt", FakeSTT(chunks)), mock.patch.dict(trigger, {"trigger-mode": mode}):
            return assistant.wait_for_wake()

    def test_needs_the_wake_word(self):
        self.assertEqual(self.wake("enabled", ["", "мама сказала что ужин готов", "стюарт"]), "")
        with self.assertRaises(StopIteration):
            self.wake("enabled", ["сделай громче", ""])

    def test_returns_the_request(self):
        self.assertEqual(self.wake("enabled", ["стюарт открой ютуб"]), "открой ютуб")

    def test_after_what_is_said_before_it(self):
        self.assertEqual(self.wake("enabled", ["эээ, ну привет, стюарт открой ютуб"]), "открой ютуб")

    def test_punctuation_and_positions(self):
        for raw, expected in (
            ("Стюарт, открой ютуб", ("стюарт", "открой ютуб")),
            ("Стюарт — открой ютуб", ("стюарт", "открой ютуб")),
            ("Стюарт!", ("стюарт", "")),
            ("Стюарт?", ("стюарт", "")),
            ("Привет, Стюарт!", ("стюарт", "")),
            ("Открой ютуб, Стюарт!", ("стюарт", "открой ютуб")),
            ("Стоп, Стюарт!", ("стюарт", "стоп")),
            ("Ну стоп, Стюарт", ("стюарт", "стоп")),
            ("Turn volume up, Stewart!", ("stewart", "turn volume up")),
            ("Стюар, открой ютуб", ("стюарт", "открой ютуб")),
            ("мама сказала ужин готов, стюарт, открой ютуб", ("стюарт", "открой ютуб")),
            ("стюартесса открой окно", ("blank", "blank")),
        ):
            with self.subTest(raw):
                self.assertEqual(assistant.wake.remove(raw), expected)

    def test_timed(self):
        """Timed, the wake word makes it unneeded for trigger-time seconds, until the mode is changed."""
        trigger = assistant.config["settings"]["trigger"]
        clock = mock.Mock(return_value=1000.0)
        with mock.patch.dict(trigger, {"trigger-mode": "timed", "trigger-time": 30}), \
                mock.patch("app.wake.time.monotonic", clock), mock.patch.object(assistant.wake, "_until", 0.0):
            wake = assistant.wake
            self.assertIsNone(wake.heard("открой ютуб"))
            self.assertEqual(wake.heard("стюарт открой ютуб"), ("открой ютуб", True))
            clock.return_value = 1029.0
            self.assertEqual(wake.heard("открой телеграм"), ("открой телеграм", True))
            self.assertEqual(wake.request("сделай громче"), "сделай громче")
            clock.return_value = 1030.0
            self.assertIsNone(wake.heard("открой телеграм"))
            wake.heard("стюарт открой ютуб")
            assistant.api.events.publish("setting", key="settings.trigger.trigger-mode", value="timed")
            self.assertIsNone(wake.request("открой телеграм"))

    def test_enabled_and_disabled(self):
        trigger = assistant.config["settings"]["trigger"]
        with mock.patch.dict(trigger, {"trigger-mode": "enabled"}):
            self.assertIsNone(assistant.wake.heard("открой ютуб"))
            self.assertEqual(assistant.wake.heard("открой ютуб, стюарт"), ("открой ютуб", True))
            self.assertIsNone(assistant.wake.heard("открой ютуб"))
        with mock.patch.dict(trigger, {"trigger-mode": "disabled"}):
            self.assertEqual(assistant.wake.heard("открой ютуб"), ("открой ютуб", False))
            self.assertEqual(assistant.wake.heard("стюарт открой ютуб"), ("стюарт открой ютуб", True))

    def test_any_speech_when_the_wake_word_is_disabled(self):
        self.assertEqual(self.wake("disabled", [b"x" * 7000, b""]), "")

    def test_does_not_hear_itself(self):
        with mock.patch.object(type(api), "is_speaking", new_callable=mock.PropertyMock) as speaking:
            speaking.side_effect = [True, False, False]
            self.assertEqual(self.wake("enabled", ["стюарт время вышло", "", "стюарт"]), "")


class InOrder(unittest.TestCase):
    """The commands of a request run in the order said, and what they came to is said once they have ended."""

    def run_request(self, request, early=(), **actions):
        actions = {f"desktop.{name}": action for name, action in actions.items()}
        with mock.patch.dict(api.actions, actions), mock.patch.object(api.speech, "say") as say, \
                mock.patch.object(api, "request_handlers", []):
            assistant.handle(request, list(early))
            for _ in range(200):
                if say.called:
                    break
                time.sleep(0.01)
            time.sleep(0.05)  # what is said after the first
        return [call.args[0] for call in say.call_args_list]

    def test_one_after_another(self):
        ran = []

        def launch_app(**_):
            time.sleep(0.2)
            ran.append("open")

        said = self.run_request("открой телеграм и закрой окно", launch_app=launch_app,
                                close_window=lambda **_: ran.append("close"))
        self.assertEqual(ran, ["open", "close"])
        self.assertEqual(len(said), 1)

    def test_after_those_run_early(self):
        ran, opened = [], threading.Event()

        def launch_app(**_):
            opened.wait(5)
            ran.append("open")

        request = "открой телеграм и закрой окно"
        (match, context), _ = api.manager.match(request)[1]
        with mock.patch.dict(api.actions, {"desktop.launch_app": launch_app}):
            shown = Shown(api.conversations, match.command, "открой телеграм")
            early = Ran(match.command, context, shown, assistant.do([match.command, context], shown=shown))
        threading.Timer(0.2, opened.set).start()
        self.run_request(request, [early], launch_app=launch_app, close_window=lambda **_: ran.append("close"))
        self.assertEqual(ran, ["open", "close"])

    def test_failure_is_said(self):
        def close_window(**_):
            raise RuntimeError("no window")

        with self.assertLogs("tasks", "ERROR"):
            said = self.run_request("закрой окно", close_window=close_window)
        self.assertEqual(len(said), 1)
        self.assertIn(said[0], api.config["answers"]["failed"])

    def test_answer_in_place_of_the_confirmation(self):
        said = self.run_request("закрой окно", close_window=lambda **_: api.Result("Окна нет, сэр."))
        self.assertEqual(said, ["Окна нет, сэр."])

    def test_answers_in_the_order_said(self):
        def launch_app(**_):
            time.sleep(0.1)
            return api.Result("Телеграм открыт.")

        said = self.run_request("открой телеграм и закрой окно", launch_app=launch_app,
                                close_window=lambda **_: api.Result("Окно закрыто."))
        self.assertEqual(said, ["Телеграм открыт.", "Окно закрыто."])

    def test_nothing_said(self):
        self.assertEqual(self.run_request("закрой окно", close_window=lambda **_: api.Result("")), [])

    def test_failure_says_why(self):
        def close_window(**_):
            raise api.Failure("Окна нет, сэр.")

        with self.assertLogs("tasks", "ERROR"):
            said = self.run_request("закрой окно", close_window=close_window)
        self.assertEqual(said, ["Окна нет, сэр."])

    def test_action_of_an_older_plugin_that_speaks(self):
        command = next(command for command in api.manager.commands if command.id == "desktop.close_window")
        with mock.patch.object(command, "tts", True):
            said = self.run_request("закрой окно", close_window=lambda **_: api.say("Окна нет, сэр."))
        self.assertEqual(said, ["Окна нет, сэр."])

    def test_view_and_the_answer_kept(self):
        def close_window(shown, **_):
            shown.change(detail="meanwhile")
            return api.Result("Закрыто.", detail="Firefox")

        self.run_request("закрой окно", close_window=close_window)
        message = [m for m in api.conversations.messages if m["type"] == "tool"][-1]
        self.assertEqual((message["parts"][0]["detail"], message["answer"]), ("Firefox", "Закрыто."))


class Fields(unittest.TestCase):
    def test_every_field_commands_yaml_sets_is_taken_from_it(self):
        values = {"continues": True, "tts": True, "exact": True, "quantity": "percent", "yields": True,
                  "show": {"icon": "gear"}, "repeatable": True, "follow_up": False, "taken_over": False}
        self.assertEqual({f.name for f in fields(Command) if f.metadata.get("said")}, set(values))
        commands = Manager(ru.stem)
        commands.add_from_config({"x": {"action": "go", **values}}, {"x": {"phrases": ["поехали", "вперёд"]}}, "one")
        for command in commands.commands:
            self.assertEqual({key: getattr(command, key) for key in values}, values)
            self.assertTrue(command.answers)  # as `tts`
        self.assertEqual([c.keywords for c in commands.commands], [["поехали"], ["вперёд"]])


class Names(unittest.TestCase):
    """Commands and actions are told apart by their plugin: what two of them share is reported, not silently lost."""

    def test_duplicate_phrase_is_reported(self):
        commands = Manager(ru.stem)
        with self.assertLogs("API: commands", "ERROR") as logs:
            commands.add_from_config({"a": {"action": "go"}}, {"a": {"phrases": ["поехали"]}}, "one")
            commands.add_from_config({"b": {"action": "go"}}, {"b": {"phrases": ["поехали"]}}, "two")
        self.assertIn("one.a and two.b", logs.output[0])
        self.assertEqual([command.id for command in commands.commands], ["two.b"])

    def test_phrases_of_one_command_are_not_duplicates(self):
        commands = Manager(ru.stem)
        with self.assertNoLogs("API: commands", "ERROR"):
            commands.add_from_config({"a": {"action": "go"}}, {"a": {"phrases": ["поехали", "поехали"]}}, "one")

    def test_actions_of_two_plugins(self):
        def status(**_):
            pass

        other = type(status)(status.__code__, {}, "status")
        status.__module__, other.__module__ = "plugins.one.actions", "plugins.two.actions"
        with mock.patch.dict(api.actions, clear=True):
            api.action(status)
            api.action(other)
            self.assertIs(api.find_action(Command(["x"], "status", plugin="two").action_key), other)
            with self.assertLogs("API: app", "ERROR"):
                self.assertIsNone(api.find_action("status"))
            del api.actions["two.status"]
            self.assertIs(api.find_action("status"), status)  # a command made in code names the action alone

    def test_parse(self):
        request = "Стюарт, сделай громче, и поставь таймер на двадцать минут"
        parsed = api.manager.parse(request, api.lang_utils.is_quantity, {"стюарт"})
        self.assertEqual([(command.id, context, said) for command, context, said in parsed.commands],
                         [("media.volume_up", "", "Стюарт, сделай громче, и"),
                          ("clock.timer", "на двадцать минут", "поставь таймер на двадцать минут")])
        self.assertEqual((parsed.understood, parsed.unaccounted), (True, []))
        self.assertEqual([t.clean for t in parsed.rest][:2], ["сделай", "громче"])

        louder = parsed.commands[0][0]
        parsed = api.manager.parse(request + " для мамы", api.lang_utils.is_quantity, {"стюарт"}, [(louder, "")])
        self.assertEqual([command.id for command, _, _ in parsed.commands], ["clock.timer"])
        self.assertEqual([t.clean for t in parsed.rest][0], "поставь")
        self.assertEqual((parsed.understood, parsed.unaccounted), (False, ["мамы"]))

    def test_flags(self):
        flags = {command.id: (command.repeatable, command.follow_up, command.taken_over)
                 for command in api.manager.commands}
        self.assertEqual(flags["media.volume_up"], (True, True, True))
        self.assertEqual(flags["core.repeat"], (False, False, True))
        self.assertEqual(flags["core.stop"], (False, False, False))
        self.assertEqual(flags["desktop.open_app"], (False, True, True))
