"""
SoundCloud, see utils/soundcloud.py: the latest likes and what is asked for, played in a player of its own that shows in
the system's media controls. Which of the likes to play is left to the agent, which is told how along with the requests
that speak of songs.
"""
import logging
import re

from api import app
from utils import soundcloud

log = logging.getLogger("plugin: soundcloud")

LIKES = 50
ABOUT = ("soundcloud", "саундклауд", "song", "music", "track", "liked", "likes", "playlist", "песн", "песен", "музык", "трек",
         "лайк", "плейлист")
HOW = """Songs from the user's SoundCloud (profile {profile}):
stewart --soundcloud likes [N]  their latest N liked tracks, newest first (10 if not given)
stewart --soundcloud search 'QUERY' [N]  tracks found on SoundCloud
stewart --soundcloud play URL... [--shuffle]  plays these tracks one after another, in place of what it played before
stewart --soundcloud play likes [N] [--shuffle]  plays their latest N likes (50 if not given)
stewart --soundcloud stop
"My songs", "my latest", "what I liked" mean their likes. It plays in a player of its own that shows in the system's
media controls with each track's artwork: pause, resume and skip it with playerctl. Then say briefly what is playing."""


def _quiet_stewart():
    """Stewart's own player stops for the music, so that two never play at once."""
    if app.audio.is_playing or app.audio.is_paused:
        app.audio.stop()


def _play(tracks: list, shuffle: bool = False):
    _quiet_stewart()
    soundcloud.play([track["url"] for track in tracks], shuffle)


@app.action
def play_likes(command, **_):
    shuffle = bool(command.parameters.get("shuffle"))
    try:
        tracks = soundcloud.likes(LIKES)
        if not tracks:
            return app.say(app.locales.translate("soundcloud", "not_found"))
        _play(tracks, shuffle)
    except (OSError, ValueError) as e:
        log.error(f"SoundCloud failed: {e}")
        return app.say(app.locales.translate("soundcloud", "failed"))
    if not shuffle:
        app.show(detail=tracks[0]["title"])
    app.say(app.locales.translate("soundcloud", "playing"))


@app.action(accepts=lambda context="", **_: bool((context or "").strip()))
def play_soundcloud(context="", **_):
    query = context.strip()
    app.show(detail=query)
    try:
        tracks = soundcloud.search(query, 1)
        if not tracks:
            return app.say(app.locales.translate("soundcloud", "not_found"))
        _play(tracks)
    except (OSError, ValueError) as e:
        log.error(f"SoundCloud failed: {e}")
        return app.say(app.locales.translate("soundcloud", "failed"))
    app.show(detail=tracks[0]["title"])
    app.say(app.locales.translate("soundcloud", "playing"))


@app.agent_notes
def notes(request: str) -> str:
    if not any(word.startswith(ABOUT) for word in re.findall(r"\w+", request.lower())):
        return ""
    try:
        return HOW.format(profile=soundcloud.profile())
    except ValueError:
        return "The user's SoundCloud profile is not set: they set it in the settings of the SoundCloud plugin."
