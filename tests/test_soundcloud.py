"""The SoundCloud service and plugin."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from api.plugins import load_plugin
from tests.helpers import api, manager
from api.services import soundcloud
from utils.constants import DEFAULT_PLUGINS_DIR
from utils.lang import en, ru

with mock.patch.dict(api.config["plugins"], {"soundcloud": {"enabled": True}}), mock.patch.object(api, "add_commands"), \
        mock.patch.object(api, "note_sources", []), mock.patch.dict(api.actions):
    load_plugin(api, DEFAULT_PLUGINS_DIR / "soundcloud")
actions = sys.modules["plugins.soundcloud.actions"]

LIKED = [
    {"title": "One", "url": "https://soundcloud.com/a/one"},
    {"title": "A playlist", "url": "https://soundcloud.com/a/sets/mix"},
    {"title": "Two", "url": "https://soundcloud.com/b/two"},
    {"title": "Preview", "url": "https://soundcloud.com/c/preview", "duration": 30.0},
    {"title": "Three", "url": "https://api.soundcloud.com/tracks/3", "webpage_url": "https://soundcloud.com/c/three",
     "uploader": "C"},
]


def listed(entries):
    """yt_dlp.YoutubeDL listing `entries`, and the options and link it was given."""
    ydl = mock.MagicMock()
    ydl.return_value.__enter__.return_value.extract_info.return_value = {"entries": entries}
    return mock.patch("yt_dlp.YoutubeDL", ydl)


class Profile(unittest.TestCase):
    def test_the_name_or_the_link(self):
        for given in ("famous-good", "https://soundcloud.com/famous-good/", " famous-good "):
            with self.subTest(given), mock.patch("utils.config.load_config",
                                                 return_value={"plugins": {"soundcloud": {"profile": given}}}):
                self.assertEqual(soundcloud.profile(), "famous-good")

    def test_not_set(self):
        with mock.patch("utils.config.load_config", return_value={"plugins": {}}), self.assertRaises(ValueError):
            soundcloud.profile()


class Tracks(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(soundcloud, "profile", return_value="famous-good")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_likes_are_the_tracks_without_playlists_and_previews(self):
        with listed(LIKED) as ydl:
            self.assertEqual(soundcloud.likes(10), [
                {"title": "One", "url": "https://soundcloud.com/a/one"},
                {"title": "Two", "url": "https://soundcloud.com/b/two"},
                {"title": "Three", "url": "https://soundcloud.com/c/three", "by": "C"}])
        ydl.return_value.__enter__.return_value.extract_info.assert_called_once_with(
            "https://soundcloud.com/famous-good/likes", download=False)

    def test_likes_have_the_artist_and_genre_that_yt_dlp_leaves_out(self):
        def liked(name, artist=None, genre=None, duration=180000):
            return {"track": {"permalink_url": f"https://soundcloud.com/a/{name}", "user": {"username": "Fan"},
                              "publisher_metadata": {"artist": artist}, "genre": genre, "duration": duration}}

        page = {"collection": [liked("one", "Band", "Rock"), liked("two", genre=""), liked("three", duration=30000),
                               {"playlist": {}}]}
        with listed([]) as youtube_dl:
            ydl = youtube_dl.return_value.__enter__.return_value
            reader = ydl.get_info_extractor.return_value
            reader._call_api = mock.Mock(return_value=page)

            def read(url, download):
                reader._call_api("likes")
                return {"entries": [{"title": name, "url": f"https://soundcloud.com/a/{name}"}
                                    for name in ("one", "two", "three")]}
            ydl.extract_info.side_effect = read
            self.assertEqual(soundcloud.likes(10), [
                {"title": "one", "url": "https://soundcloud.com/a/one", "by": "Band", "genre": "Rock"},
                {"title": "two", "url": "https://soundcloud.com/a/two", "by": "Fan"}])

    def test_as_many_as_asked(self):
        with listed(LIKED):
            self.assertEqual([t["title"] for t in soundcloud.likes(2)], ["One", "Two"])

    def test_search(self):
        with listed(LIKED) as ydl:
            soundcloud.search("daft punk", 3)
        ydl.return_value.__enter__.return_value.extract_info.assert_called_once_with(
            f"scsearch{3 + soundcloud.SPARE}:daft punk", download=False)

    def test_unreachable(self):
        import yt_dlp
        with listed([]) as ydl:
            ydl.return_value.__enter__.return_value.extract_info.side_effect = yt_dlp.utils.DownloadError("offline")
            with self.assertRaises(OSError):
                soundcloud.likes()


class Art(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.object(soundcloud, "ART", Path(folder.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def pages(url, timeout):
        if "oembed" in url:
            return io.BytesIO(json.dumps({"thumbnail_url": "https://i1.sndcdn.com/a.jpg"}).encode())
        return io.BytesIO(b"jpeg")

    def test_kept_on_disk_and_fetched_once(self):
        with mock.patch.object(soundcloud, "urlopen", side_effect=self.pages) as fetched:
            first = soundcloud._art("https://soundcloud.com/a/one")
            again = soundcloud._art("https://soundcloud.com/a/one")
        self.assertEqual(first, again)
        self.assertEqual(Path(first).read_bytes(), b"jpeg")
        self.assertEqual(fetched.call_count, 2)
        self.assertEqual(list(soundcloud.ART.glob("*.tmp")), [])

    def test_none_without_it(self):
        with mock.patch.object(soundcloud, "urlopen", side_effect=OSError("offline")):
            self.assertIsNone(soundcloud._art("https://soundcloud.com/a/one"))

    def test_only_the_newest_are_kept(self):
        for n in range(5):
            (soundcloud.ART / f"{n}.jpg").write_bytes(b"")
        with mock.patch.object(soundcloud, "ART_KEPT", 2):
            soundcloud._forget_art()
        self.assertEqual(len(list(soundcloud.ART.glob("*.jpg"))), 2)


class Playing(unittest.TestCase):
    def play(self, urls, shuffle=False, art=lambda url: f"/art/{url[-3:]}.jpg"):
        with mock.patch.object(soundcloud, "_art", side_effect=art), mock.patch.object(soundcloud, "_forget_art"), \
                mock.patch.object(soundcloud, "stop") as stop, mock.patch("subprocess.Popen") as popen:
            soundcloud.play(urls, shuffle)
        stop.assert_called_once()
        return popen.call_args

    def test_each_track_with_its_artwork_in_mpv_of_its_own(self):
        call = self.play(["https://soundcloud.com/a/one", "https://soundcloud.com/b/two"])
        self.assertEqual(call.args[0], [
            "mpv", "--no-video", "--no-terminal", f"--input-ipc-server={soundcloud.SOCKET}",
            "--{", "--cover-art-files-append=/art/one.jpg", "https://soundcloud.com/a/one", "--}",
            "--{", "--cover-art-files-append=/art/two.jpg", "https://soundcloud.com/b/two", "--}"])
        self.assertTrue(call.kwargs["start_new_session"])

    def test_without_artwork_and_shuffled(self):
        call = self.play(["https://soundcloud.com/a/one"], shuffle=True, art=lambda url: None)
        self.assertEqual(call.args[0][-2:], ["--shuffle", "https://soundcloud.com/a/one"])

    def test_only_soundcloud(self):
        for urls in ([], ["/etc/passwd"], ["https://soundcloud.com/a/one", "https://example.com/x"]):
            with self.subTest(urls), self.assertRaises(ValueError):
                soundcloud.play(urls)

    def test_nothing_to_stop(self):
        nowhere = Path(tempfile.gettempdir()) / "no-such-stewart.sock"
        with mock.patch.object(soundcloud, "SOCKET", nowhere), mock.patch.object(soundcloud, "PLAYER_SOCKET", nowhere):
            self.assertFalse(soundcloud.stop())

    def test_stops_stewarts_own_player_too(self):
        asked = []

        def ask(player, *command):
            if player == soundcloud.SOCKET:
                raise OSError("not playing")
            asked.append(command)
            return False  # not idle

        with mock.patch.object(soundcloud, "_ask", side_effect=ask):
            self.assertTrue(soundcloud.stop())
        self.assertEqual(asked[-1], ("stop",))


class Command(unittest.TestCase):
    def test_lists(self):
        with mock.patch.object(soundcloud, "likes", return_value=["t"]) as likes:
            self.assertEqual(soundcloud.run(["likes"]), {"tracks": ["t"]})
            soundcloud.run(["likes", "5"])
        self.assertEqual(likes.call_args_list, [mock.call(10), mock.call(5)])
        with mock.patch.object(soundcloud, "search", return_value=[]) as search:
            soundcloud.run(["search", "daft punk"])
        search.assert_called_once_with("daft punk", 5)

    def test_plays_likes(self):
        tracks = [{"title": "One", "url": "https://soundcloud.com/a/one"}]
        with mock.patch.object(soundcloud, "likes", return_value=tracks) as likes, \
                mock.patch.object(soundcloud, "play") as play:
            self.assertEqual(soundcloud.run(["play", "likes"]), {"playing": 1, "first": "One"})
            self.assertEqual(soundcloud.run(["play", "likes", "5", "--shuffle"]), {"playing": 1, "first": None})
        self.assertEqual(likes.call_args_list, [mock.call(50), mock.call(5)])
        self.assertEqual(play.call_args_list, [mock.call(["https://soundcloud.com/a/one"], False),
                                               mock.call(["https://soundcloud.com/a/one"], True)])

    def test_plays_tracks(self):
        with mock.patch.object(soundcloud, "play") as play:
            self.assertEqual(soundcloud.run(["play", "https://soundcloud.com/a/one"]), {"playing": 1})
        play.assert_called_once_with(["https://soundcloud.com/a/one"], False)

    def test_usage(self):
        for arguments in ([], ["likes", "many"], ["likes", "0"], ["likes", "500"], ["search", " "], ["play"],
                          ["likes", "--shuffle"], ["stop", "now"]):
            with self.subTest(arguments), self.assertRaises(ValueError):
                soundcloud.run(arguments)


class Notes(unittest.TestCase):
    def test_sent_with_requests_for_a_genre(self):
        with mock.patch.object(soundcloud, "profile", return_value="famous-good"):
            for request in ("включи рок", "поставь какой нибудь джаз", "put on some rock", "какая это песня"):
                with self.subTest(request):
                    self.assertIn('{"tracks": [{"title"', actions.notes(request))
            self.assertEqual(actions.notes("открой рокетбанк"), "")


class Phrases(unittest.TestCase):
    def understood(self, lang, helpers, phrase):
        commands = manager(lang)
        tokens, matches = commands.match(phrase)
        if commands.understood(tokens, matches, helpers.is_quantity):
            return [(match.command.action, match.command.parameters.get("shuffle", False), context)
                    for match, context in matches]

    def test_likes(self):
        for lang, helpers, phrases in (
                ("ru", ru, ("включи мой саундклауд", "включи мои лайки", "поставь мои последние песни",
                            "включи мои последние лайки", "включи понравившиеся песни", "поставь мой soundcloud")),
                ("en", en, ("play my soundcloud", "play my likes", "put on my liked songs", "play my latest songs"))):
            for phrase in phrases:
                with self.subTest(phrase):
                    self.assertEqual(self.understood(lang, helpers, phrase), [("play_likes", False, "")])

    def test_shuffled(self):
        for lang, helpers, phrase in (("ru", ru, "перемешай мои лайки"), ("ru", ru, "включи мои лайки вперемешку"),
                                      ("en", en, "shuffle my soundcloud"), ("en", en, "shuffle my likes")):
            with self.subTest(phrase):
                self.assertEqual(self.understood(lang, helpers, phrase), [("play_likes", True, "")])

    def test_searched(self):
        for lang, helpers, phrase, query in (
                ("ru", ru, "включи на саундклауде дом периньон", "дом периньон"),
                ("ru", ru, "найди на саундклауде её парень", "её парень"),
                ("ru", ru, "включи металлику на саундклауде", "металлику"),
                ("ru", ru, "поставь мне дом периньон с саундклауда", "дом периньон"),
                ("en", en, "play daft punk on soundcloud", "daft punk"),
                ("en", en, "play on soundcloud daft punk get lucky", "daft punk get lucky")):
            with self.subTest(phrase):
                self.assertEqual(self.understood(lang, helpers, phrase), [("play_soundcloud", False, query)])

    def test_other_songs_are_still_found_as_before(self):
        self.assertEqual(self.understood("en", en, "play daft punk"), [("play_song", False, "daft punk")])

    def test_described_music_is_left_to_the_agent(self):
        plugins = api.config["plugins"]
        with mock.patch.dict(plugins, {"soundcloud": {**plugins.get("soundcloud", {}), "enabled": True}}):
            for lang, helpers, phrase in (
                    ("en", en, "can you play some rock music"), ("en", en, "play jazz"), ("en", en, "play something calm"),
                    ("en", en, "play music for studying"), ("ru", ru, "включи какую-нибудь спокойную музыку"),
                    ("ru", ru, "включи музыку рок")):
                with self.subTest(phrase):
                    self.assertIsNone(self.understood(lang, helpers, phrase))
            for phrase in ("play rock and roll all nite", "play someone like you", "play another love"):
                with self.subTest(phrase):
                    self.assertEqual(self.understood("en", en, phrase), [("play_song", False, phrase[5:])])
        with mock.patch.dict(plugins, {"soundcloud": {"enabled": False}}):
            self.assertEqual(self.understood("en", en, "play some rock"), [("play_song", False, "some rock")])

    def test_another_song_is_the_next_one(self):
        for lang, helpers, phrase in (("en", en, "can you play some other song"), ("en", en, "play another song"),
                                      ("ru", ru, "включи другую песню"), ("ru", ru, "следующая песня")):
            with self.subTest(phrase):
                self.assertEqual([a for a, *_ in self.understood(lang, helpers, phrase) or []], ["media_control"])

    def test_stopped_with_the_rest_of_the_music(self):
        for lang, helpers, phrase in (("ru", ru, "выключи музыку"), ("ru", ru, "выключи песню"),
                                      ("en", en, "stop the song"), ("en", en, "can you stop it"),
                                      ("en", en, "stop playing")):
            with self.subTest(phrase):
                self.assertEqual(self.understood(lang, helpers, phrase), [("kill_audio", False, "")])
        if "plugins.media.actions" not in sys.modules:
            with mock.patch.object(api, "add_commands"), mock.patch.dict(api.actions):
                load_plugin(api, DEFAULT_PLUGINS_DIR / "media")
        with mock.patch.object(api.audio, "stop"), mock.patch.object(soundcloud, "stop") as stop:
            sys.modules["plugins.media.actions"].kill_audio()
        stop.assert_called_once()


TRACKS = [{"title": "One", "url": "https://soundcloud.com/a/one"}]


class Actions(unittest.TestCase):
    def act(self, action, tracks=TRACKS, error=None, **kwargs):
        lister = "search" if action == "play_soundcloud" else "likes"
        with mock.patch.object(soundcloud, lister, return_value=tracks, side_effect=error), \
                mock.patch.object(soundcloud, "play") as play, mock.patch.object(api.audio, "stop"):
            try:
                result = getattr(actions, action)(**kwargs)
            except api.Failure as failure:
                return str(failure), {}, play
        return result.say, result.view, play

    def test_likes_played(self):
        said, view, play = self.act("play_likes", command=SimpleNamespace(parameters={}))
        play.assert_called_once_with(["https://soundcloud.com/a/one"], False)
        self.assertEqual(view, {"detail": "One"})
        self.assertEqual(said, api.locales.translate("soundcloud", "playing"))

    def test_shuffled(self):
        _, view, play = self.act("play_likes", command=SimpleNamespace(parameters={"shuffle": True}))
        play.assert_called_once_with(["https://soundcloud.com/a/one"], True)
        self.assertEqual(view, {})

    def test_searched(self):
        said, _, play = self.act("play_soundcloud", context="daft punk", shown=mock.Mock())
        play.assert_called_once_with(["https://soundcloud.com/a/one"], False)
        self.assertEqual(said, api.locales.translate("soundcloud", "playing"))

    def test_nothing_found(self):
        said, _, play = self.act("play_soundcloud", tracks=[], context="zzz", shown=mock.Mock())
        play.assert_not_called()
        self.assertEqual(said, api.locales.translate("soundcloud", "not_found"))

    def test_unreachable(self):
        with self.assertLogs("plugin: soundcloud", "ERROR"):
            said, _, _ = self.act("play_likes", error=OSError("offline"), command=SimpleNamespace(parameters={}))
        self.assertEqual(said, api.locales.translate("soundcloud", "failed"))

    def test_the_query_must_be_something(self):
        validator = api.manager.validators["soundcloud.play_soundcloud"]
        self.assertFalse(validator(context="  "))
        self.assertTrue(validator(context="daft punk"))


class Agent(unittest.TestCase):
    def test_told_how_when_songs_are_spoken_of(self):
        with mock.patch.object(soundcloud, "profile", return_value="famous-good"):
            for request in ("поставь одну из пяти последних песен", "play one of my latest liked tracks",
                            "что у меня в лайках на саундклауде"):
                with self.subTest(request):
                    note = actions.notes(request)
                    self.assertIn("stewart --soundcloud play", note)
                    self.assertIn("famous-good", note)

    def test_not_otherwise(self):
        self.assertEqual(actions.notes("какая сегодня погода"), "")

    def test_told_when_the_profile_is_not_set(self):
        with mock.patch.object(soundcloud, "profile", side_effect=ValueError):
            self.assertIn("not set", actions.notes("play a song"))


if __name__ == "__main__":
    unittest.main()
