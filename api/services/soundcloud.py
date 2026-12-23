"""
SoundCloud: the user's likes and SoundCloud's search, read with yt-dlp without logging in, and played by an mpv of its
own, apart from Stewart, so that it shows in the system's media controls (MPRIS) and is paused and skipped there or with
playerctl. Starting another stops the one playing, and Stewart's own player, so that two never play at once.
"""
import hashlib
import json
import os
import socket
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

from api.services.audio import PLAYER_SOCKET
from utils.constants import USER_CACHE_DIR

SOCKET = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "stewart-soundcloud.sock"
PREVIEW = 30.0  # all SoundCloud plays of a track only its subscribers hear
SPARE = 10  # more asked for than wanted, for what is left out
ART = USER_CACHE_DIR / "soundcloud"
ART_KEPT = 300
TRACK = ("https://soundcloud.com/", "https://api.soundcloud.com/tracks/")
# As they are said, for the requests that name no song
GENRES = {"рок", "рока", "рэп", "рэпа", "рэпчик", "джаз", "джаза", "метал", "металл", "фонк", "попса", "попсу", "техно",
          "хаус", "rock", "rap", "jazz", "metal", "phonk", "pop", "techno", "house", "edm"}
USAGE = """usage: stewart --soundcloud likes [N]
       stewart --soundcloud search 'QUERY' [N]
       stewart --soundcloud play likes [N] [--shuffle]
       stewart --soundcloud play URL... [--shuffle]
       stewart --soundcloud stop"""


def profile() -> str:
    """The user's profile, from plugins.soundcloud.profile in config.yaml: its name or its link."""
    from utils.config import load_config
    name = str((load_config("en").get("plugins", {}).get("soundcloud") or {}).get("profile") or "")
    name = name.strip().rstrip("/").rsplit("/", 1)[-1]
    if not name:
        raise ValueError("no SoundCloud profile is set: plugins.soundcloud.profile in config.yaml")
    return name


def _keep_details(ydl) -> dict:
    """
    By a liked track's link, what SoundCloud says of it, filled while the likes are read: yt-dlp passes on only their
    titles, although the artist and the genre came with them.
    """
    details = {}
    likes_reader = ydl.get_info_extractor("SoundcloudUser")
    call = likes_reader._call_api

    def call_and_keep(*args, **kwargs):
        page = call(*args, **kwargs)
        for item in page.get("collection") or []:
            track = item.get("track") or {}
            details[track.get("permalink_url")] = {
                "uploader": (track.get("user") or {}).get("username"),
                "artists": [(track.get("publisher_metadata") or {}).get("artist")],
                "genres": [track.get("genre")],
                "duration": (track.get("duration") or 0) / 1000}
        return page
    likes_reader._call_api = call_and_keep
    return details


def _track(entry: dict, url: str) -> dict:
    by = next(filter(None, entry.get("artists") or []), None) or entry.get("uploader")
    genre = next(filter(None, entry.get("genres") or []), None)
    return {"title": entry.get("title") or "", "url": url} | ({"by": by} if by else {}) | ({"genre": genre} if genre else {})


def _tracks(url: str, count: int) -> list:
    import yt_dlp
    options = {"extract_flat": True, "playlistend": count + SPARE, "quiet": True, "no_warnings": True}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            details = _keep_details(ydl)
            entries = ydl.extract_info(url, download=False).get("entries") or []
    except yt_dlp.utils.DownloadError as e:
        raise OSError(f"SoundCloud could not be read: {e}") from e
    tracks = [_track(e, url)
              for e in entries if e
              for url in [e.get("webpage_url") or e.get("url") or ""]
              for e in [e | details.get(url, {})]
              if url.startswith(TRACK) and "/sets/" not in url and e.get("duration") != PREVIEW]
    return tracks[:count]


def likes(count: int = 10) -> list:
    """The latest liked tracks, newest first; liked playlists are left out."""
    return _tracks(f"https://soundcloud.com/{profile()}/likes", count)


def search(query: str, count: int = 5) -> list:
    """Tracks SoundCloud finds, without those only its subscribers can hear in full."""
    return _tracks(f"scsearch{count + SPARE}:{query}", count)


def _ask(player, *command):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(2)
        s.connect(str(player))
        s.sendall(json.dumps({"command": list(command)}).encode() + b"\n")
        for line in s.makefile():
            reply = json.loads(line)
            if "error" in reply:  # what is not a reply is an event
                return reply.get("data")


def _stop_stewart() -> bool:
    """Stops the player of the running Stewart, which may be another process. Whether it was playing."""
    try:
        if _ask(PLAYER_SOCKET, "get_property", "idle-active") is not False:
            return False
        _ask(PLAYER_SOCKET, "stop")
    except (OSError, ValueError):
        return False
    return True


def stop() -> bool:
    """
    Stops the one playing, waiting for it to be gone so that the next has the socket, and what Stewart's own player
    plays. Whether one was playing.
    """
    stopped = _stop_stewart()
    try:
        pid = _ask(SOCKET, "get_property", "pid")
        _ask(SOCKET, "quit")
    except (OSError, ValueError):
        return stopped
    for _ in range(30):
        if not pid or not Path(f"/proc/{pid}").exists():
            break
        time.sleep(0.1)
    return True


def _art(url: str) -> str | None:
    """The track's artwork, kept on disk: mpv-mpris shows art only from a file, never from a link."""
    file = ART / f"{hashlib.sha1(url.encode()).hexdigest()}.jpg"
    if file.exists():
        file.touch()  # the newest are the ones kept
    else:
        try:
            with urlopen(f"https://soundcloud.com/oembed?format=json&url={quote(url, safe='')}", timeout=5) as page:
                image = json.load(page).get("thumbnail_url")
            if not image:
                return None
            with urlopen(image, timeout=5) as picture:
                data = picture.read()
        except (OSError, ValueError):
            return None
        ART.mkdir(parents=True, exist_ok=True)
        temporary = file.with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(file)
    return str(file)


def _forget_art():
    files = sorted(ART.glob("*.jpg"), key=lambda f: f.stat().st_mtime, reverse=True) if ART.exists() else []
    for file in files[ART_KEPT:]:
        file.unlink(missing_ok=True)


def play(urls: list, shuffle: bool = False):
    """Plays the tracks in their order, one after another, each with its artwork."""
    if not urls or not all(str(url).startswith(TRACK) for url in urls):
        raise ValueError("only SoundCloud tracks are played")
    with ThreadPoolExecutor(16) as pool:
        arts = list(pool.map(_art, urls))
    _forget_art()
    files = []
    for url, art in zip(urls, arts):
        files += ["--{", f"--cover-art-files-append={art}", url, "--}"] if art else [url]
    stop()
    subprocess.Popen(["mpv", "--no-video", "--no-terminal", f"--input-ipc-server={SOCKET}",
                      *(["--shuffle"] if shuffle else []), *files],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def _count(rest: list, default: int) -> int:
    if not rest:
        return default
    if len(rest) == 1 and rest[0].isdigit() and 0 < int(rest[0]) <= 200:
        return int(rest[0])
    raise ValueError(USAGE)


def run(arguments: list) -> dict:
    """`stewart --soundcloud ...`, see USAGE."""
    shuffle = "--shuffle" in arguments
    match [a for a in arguments if a != "--shuffle"]:
        case ["likes", *rest] if not shuffle:
            return {"tracks": likes(_count(rest, 10))}
        case ["search", query, *rest] if query.strip() and not shuffle:
            return {"tracks": search(query, _count(rest, 5))}
        case ["play", "likes", *rest]:
            tracks = likes(_count(rest, 50))
            if not tracks:
                raise ValueError("there are no liked tracks")
            play([t["url"] for t in tracks], shuffle)
            return {"playing": len(tracks), "first": None if shuffle else tracks[0]["title"]}
        case ["play", *urls] if urls:
            play(urls, shuffle)
            return {"playing": len(urls)}
        case ["stop"] if not shuffle:
            return {"stopped": stop()}
    raise ValueError(USAGE)
