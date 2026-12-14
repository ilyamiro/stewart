import unittest
from unittest import mock

from tests.helpers import api, assistant, manager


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

    def test_early_command_is_not_repeated(self):
        request = "сделай громче и поставь таймер на двадцать минут"
        early = [tuple(api.manager.find(request)[0])]
        self.assertEqual(self.run_request(request, early), [("timer", "на двадцать минут")])

    def test_early_execution_gets_only_its_own_words(self):
        with mock.patch.object(assistant, "do") as do, \
                mock.patch.object(assistant, "trigger_timed_needed", False):
            assistant.early.update("сделай громче и поставь таймер")
            assistant.early.update("сделай громче и поставь таймер на двадцать")
            assistant.early.finish()
        do.assert_called_once()
        self.assertEqual(do.call_args.kwargs["request"], "сделай громче и")

    def test_reboot_answers_once(self):
        self.run_request("перезагрузи компьютер")
        self.say.assert_not_called()  # the action speaks itself

    def test_backlight_synonym(self):
        self.assertEqual([n for n, _ in self.run_request("отключи подсветку")], ["backlight"])


class FakeStream:
    def __init__(self, chunks):
        self.chunks = iter(chunks)

    def read(self, *_, **__):
        return next(self.chunks)


class FakeSTT:
    """Each chunk is what listen() recognizes in it; silence is b""."""

    def __init__(self, chunks):
        self.stream = FakeStream(chunks)
        self.flush = mock.Mock()

    def listen(self, data):
        return [data] if data else []

    def vad(self, data):
        return bool(data)

    def check_speaker(self, _):
        return True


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

    def test_any_speech_when_the_wake_word_is_disabled(self):
        self.assertEqual(self.wake("disabled", [b"x" * 7000, b""]), "")

    def test_does_not_hear_itself(self):
        with mock.patch.object(type(api), "is_speaking", new_callable=mock.PropertyMock) as speaking:
            speaking.side_effect = [True, False, False]
            self.assertEqual(self.wake("enabled", ["стюарт время вышло", "", "стюарт"]), "")
