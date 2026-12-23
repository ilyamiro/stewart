"""
SoundCloud, see api/services/soundcloud.py: the latest likes and what is asked for, played in a player of its own that shows in
the system's media controls. Which of the likes to play is left to the agent, which is told how along with the requests
that speak of songs.
"""
import logging

from api import app
from api.services import soundcloud

log = logging.getLogger("plugin: soundcloud")

LIKES = 50
ABOUT = ("soundcloud", "саундклауд", "song", "music", "track", "liked", "likes", "playlist", "песн", "песен", "музык", "трек",
         "лайк", "плейлист", "жанр", "genre")
GENRES = ("рок", "рока", "рэп", "рэпа", "рэпчик", "джаз", "джаза", "метал", "металл", "фонк", "попса", "попсу", "техно",
          "хаус", "rock", "rap", "jazz", "metal", "phonk", "pop", "techno", "house", "edm")
HOW = r"""Songs from the user's SoundCloud (profile {profile}):
stewart --soundcloud likes [N]  their latest N liked tracks, newest first (10 if not given)
stewart --soundcloud search 'QUERY' [N]  tracks found on SoundCloud, by their names: the name of a genre finds no genre
stewart --soundcloud play URL... [--shuffle]  plays these tracks one after another, in place of what it played before
stewart --soundcloud play likes [N] [--shuffle]  plays their latest N likes (50 if not given)
stewart --soundcloud stop
likes and search print {{"tracks": [{{"title", "url", "by", "genre"}}]}}; by and genre may be missing.
"My songs", "my latest", "what I liked" mean their likes. Music of a genre or mood is picked from their likes too, by
what you know of the artists and songs, as few have a genre: read this list, never filter it by words, then play by number:
stewart --soundcloud likes 150 | jq -r '.tracks | to_entries[] | "\(.key) \(.value.title) | \(.value.by) | \(.value.genre // "")"'
stewart --soundcloud play $(stewart --soundcloud likes 150 | jq -r '.tracks[4,17,42].url')
It plays in a player of its own that shows in the system's
media controls with each track's artwork: pause, resume and skip it with playerctl. Then say briefly what is playing."""


def _quiet_stewart():
    """Stewart's own player stops for the music, so that two never play at once."""
    if app.audio.is_playing or app.audio.is_paused:
        app.audio.stop()


def _play(tracks: list, shuffle: bool = False):
    _quiet_stewart()
    soundcloud.play([track["url"] for track in tracks], shuffle)


def _failure(error: Exception) -> Exception:
    log.error(f"SoundCloud failed: {error}")
    return app.Failure(app.locales.translate("soundcloud", "failed"))


@app.action
def play_likes(command, **_):
    shuffle = bool(command.parameters.get("shuffle"))
    try:
        tracks = soundcloud.likes(LIKES)
        if not tracks:
            return app.Result(app.locales.translate("soundcloud", "not_found"))
        _play(tracks, shuffle)
    except (OSError, ValueError) as e:
        raise _failure(e) from e
    return app.Result(app.locales.translate("soundcloud", "playing"), **({} if shuffle else {"detail": tracks[0]["title"]}))


@app.action(accepts=lambda context="", **_: bool((context or "").strip()))
def play_soundcloud(context="", *, shown, **_):
    query = context.strip()
    shown.change(detail=query)
    try:
        tracks = soundcloud.search(query, 1)
        if not tracks:
            return app.Result(app.locales.translate("soundcloud", "not_found"))
        _play(tracks)
    except (OSError, ValueError) as e:
        raise _failure(e) from e
    return app.Result(app.locales.translate("soundcloud", "playing"), detail=tracks[0]["title"])


@app.agent_notes(about=ABOUT, whole=GENRES)
def notes(request: str) -> str:
    try:
        return HOW.format(profile=soundcloud.profile())
    except ValueError:
        return "The user's SoundCloud profile is not set: they set it in the settings of the SoundCloud plugin."
