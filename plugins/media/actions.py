"""Audio playback, music, volume and media keys."""
import logging
import os
import re
import shutil
import subprocess

from api import app
from api import shown as views
from api.commands import filler
from api.services import soundcloud
from utils.levels import parse_level_change
from utils.system import notify, sanitize_filename

log = logging.getLogger("plugin: media")

BASS_BOOST_GAIN = 0.5
BASS_FREQUENCIES = (30, 40, 50, 60, 70, 80)
MAX_SONG_SIZE = 20 * 1024 * 1024

# What is asked for instead of a song's name: "some rock", "something calm", "music for studying", "какую-нибудь спокойную"
DESCRIBED = re.compile(r"(some|any|something|anything)\b.*|.*\b(music|songs|tracks)\b.*"
                       r"|(another|other|different|new|random)( (one|song|track))?"
                       r"|(как(ую|ой|ие)|что)[- ]?(нибудь|то)\b.*|(другую|другое|любую|любое|новую|случайную)")

_ytmusic = None


def _run(*args) -> bool:
    return subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


@app.action
def kill_audio(**_):
    app.audio.stop()
    soundcloud.stop()


@app.action
def pause_audio(**_):
    if app.audio.is_playing:
        app.audio.pause()
    app.desktop.media_control("pause")


@app.action
def resume_audio(**_):
    if app.audio.is_paused:
        app.audio.resume()
    else:
        app.desktop.media_control("play")


@app.action
def media_control(command, **_):
    control = command.parameters.get("control", "play-pause")
    if control == "play-pause":
        if app.audio.is_playing:
            app.audio.pause()
            return
        if app.audio.is_paused:
            app.audio.resume()
            return
    elif control == "pause":
        pause_audio()
        return
    elif control == "play":
        resume_audio()
        return
    app.desktop.media_control(control)


@app.action
def stream(command, **_):
    soundcloud.stop()  # two never play at once
    app.audio.stream(command.parameters["link"])
    return app.Result("")  # the music answers


@app.action
def mute_volume(command, **_):
    mode = command.parameters.get("command", "toggle")
    value = "1" if mode == "mute" else ("0" if mode == "unmute" else "toggle")
    if shutil.which("wpctl"):
        _run("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", value)
    elif shutil.which("pactl"):
        _run("pactl", "set-sink-mute", "@DEFAULT_SINK@", value)
    elif shutil.which("amixer"):
        _run("amixer", "set", "Master", mode)


@app.action
def volume(command, context="", **_):
    mode, num = parse_level_change(command.parameters.get("command", "set"), context, app.lang_utils)
    if mode == "set" and num is None:
        return volume_get()

    step = num

    ran = False
    if shutil.which("wpctl"):
        target = {"up": f"{step}%+", "down": f"{step}%-"}.get(mode, f"{num}%")
        ran = bool(_run("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", target))  # capped at 100%, like Serpantinum
    elif shutil.which("pactl"):
        target = {"up": f"+{step}%", "down": f"-{step}%"}.get(mode, f"{num}%")
        ran = bool(_run("pactl", "set-sink-volume", "@DEFAULT_SINK@", target))
    elif shutil.which("amixer"):
        target = f"{num}%" if mode == "set" else f"{step}%{'+' if mode == 'up' else '-'}"
        ran = bool(_run("amixer", "set", "Master", target))

    detail = {"up": f"+{step}%", "down": f"−{step}%"}.get(mode, f"{num}%")
    return app.Result(None if ran else app.locales.translate("media", "volume.unavailable"), detail=detail)


def _read_volume():
    """Returns (percent, muted) from wpctl, pactl, or amixer, or None if unavailable."""
    try:
        if shutil.which("wpctl"):
            out = subprocess.check_output(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], text=True, timeout=3)
            m = re.search(r"([\d.]+)", out)
            if m:
                return round(float(m.group(1)) * 100), "MUTED" in out.upper()
        if shutil.which("pactl"):
            out = subprocess.check_output(["pactl", "get-sink-volume", "@DEFAULT_SINK@"], text=True, timeout=3)
            m = re.search(r"(\d+)%", out)
            if m:
                mute_out = subprocess.check_output(["pactl", "get-sink-mute", "@DEFAULT_SINK@"], text=True, timeout=3)
                return int(m.group(1)), "yes" in mute_out.lower()
        if shutil.which("amixer"):
            out = subprocess.check_output(["amixer", "get", "Master"], text=True, timeout=3)
            m = re.search(r"\[(\d+)%\]", out)
            if m:
                return int(m.group(1)), "[off]" in out.lower()
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return None


@app.action
def volume_get(**_):
    reading = _read_volume()
    if reading is None:
        return app.Result(app.locales.translate("media", "volume.unavailable"))
    percent, muted = reading
    if muted:
        return app.Result(app.locales.translate("media", "volume.muted"), detail="muted")
    return app.Result(app.locales.translate("media", "volume.level", percent=app.lang_utils.count(percent, "percent")),
                      detail=f"{percent}%")


@app.action
def boost_bass(**_):
    bands = [dict(band) for band in app.audio.equalizer_values]
    for band in bands:
        if band["frequency"] in BASS_FREQUENCIES:
            band["gain"] += BASS_BOOST_GAIN
    app.audio.update_equalizer(bands)


@app.action
def normalize_sound(**_):
    app.audio.update_equalizer()


@app.agent_knows
def own_player() -> str:
    return ("Songs and radio started by voice commands play inside Stewart, where playerctl does not see them and which "
            "is not to be killed. This stops them: stewart --soundcloud stop")


def _get_ytmusic():
    global _ytmusic
    if _ytmusic is None:
        from ytmusicapi import YTMusic
        _ytmusic = YTMusic()
    return _ytmusic


def _fetch_song(href: str, title: str):
    """Returns a playable file path (when downloading is enabled) or a stream URL, or None."""
    import yt_dlp

    music_folder = app.runtime.mkdir_cache("music")
    app.runtime.cleanup(music_folder, max_files=25)
    download = app.config.get("plugins", {}).get("media", {}).get("music-download", False)
    filename = os.path.join(music_folder, sanitize_filename(title))

    if os.path.exists(filename + ".mp3"):
        return filename + ".mp3"

    options = {
        "format": "bestaudio/best",
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}],
        "outtmpl": filename,
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(href, download=False)
        if download:
            size = info.get("filesize") or max((f.get("filesize") or 0 for f in info.get("formats", [])), default=0)
            if size > MAX_SONG_SIZE:
                log.info(f"Skipping {title}: larger than 20 MB")
                return None
            ydl.download([href])
            return filename + ".mp3"
        audio = [f for f in info["formats"] if f.get("acodec") != "none" and f.get("vcodec") == "none" and f.get("abr")]
        return max(audio, key=lambda f: f["abr"])["url"] if audio else None


def _names_song(context="", **_) -> bool:
    """
    Whether a song is named. With SoundCloud set up, music that is only described is left to the agent, which picks it
    from the user's likes.
    """
    words = (context or "").lower().split()
    if not words or not app.config["plugins"].get("soundcloud", {}).get("enabled"):
        return bool(words)
    if all(word in soundcloud.GENRES or filler(word) for word in words) and not soundcloud.GENRES.isdisjoint(words):
        return False
    return not DESCRIBED.fullmatch(" ".join(words))


@app.action(accepts=_names_song)
def play_song(context="", *, shown, **_):
    query = (context or "").strip()
    if not query:
        return app.Result(app.locales.translate("media", "song.not_found"))
    log.info(f"Searching music sources for {query}")
    shown.change(detail=query)
    for result in _get_ytmusic().search(query, filter="videos"):
        if not result or not result.get("videoId"):
            continue
        artist = result["artists"][0]["name"] if result.get("artists") else "Unknown"
        title = f'{artist} - {result["title"]}'
        try:
            song = _fetch_song("https://music.youtube.com/watch?v=" + result["videoId"], title)
        except Exception as e:
            log.error(f"Failed to fetch song {title}: {e}")
            continue
        if song:
            notify(title, app.locales.translate("media", "song.playing"), 8)
            soundcloud.stop()
            if song.startswith("http"):
                app.audio.stream(song)
            else:
                app.audio.play(song)
            return app.Result(**views.video(result["videoId"], result["title"], artist))

    return app.Result(app.locales.translate("media", "song.not_found"))
