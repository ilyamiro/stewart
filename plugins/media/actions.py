"""Audio playback, music, volume and media keys."""
import logging
import os
import re
import shutil
import subprocess

from api import app, shown
from utils.system import notify, sanitize_filename

log = logging.getLogger("plugin: media")

BASS_BOOST_GAIN = 0.5
BASS_FREQUENCIES = (30, 40, 50, 60, 70, 80)
MAX_SONG_SIZE = 20 * 1024 * 1024

_ytmusic = None


def _run(*args):
    subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@app.action
def kill_audio(**_):
    app.audio.stop()


@app.action
def pause_audio(**_):
    app.audio.pause()


@app.action
def resume_audio(**_):
    app.audio.resume()


@app.action
def media_control(command, **_):
    app.desktop.media_control(command.parameters.get("control", "play-pause"))


@app.action
def stream(command, **_):
    app.audio.stream(command.parameters["link"])


@app.action
def mute_volume(command, **_):
    cmd = command.parameters.get("command", "toggle")
    value = "1" if cmd == "mute" else ("0" if cmd == "unmute" else "toggle")
    if shutil.which("wpctl"):
        _run("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", value)
    elif shutil.which("pactl"):
        _run("pactl", "set-sink-mute", "@DEFAULT_SINK@", value)
    elif shutil.which("amixer"):
        _run("amixer", "set", "Master", cmd)


@app.action
def volume(command, context="", **_):
    text = (context or "").strip().lower()
    cmd = command.parameters.get("command", "set")
    if any(w in text for w in ("max", "максимум", "максимальн", "предел")):
        cmd, num = "set", 100
    elif any(w in text for w in ("min", "минимум", "минимальн", "ноль", "нуля", "нулю")):
        cmd, num = "set", 0
    elif any(w in text for w in ("half", "половин")):
        cmd, num = "set", 50
    else:
        numbers = app.lang_utils.find_num(text)
        num = max(0, min(100, numbers[0])) if numbers else None

    step = num if num is not None else 25
    if cmd in ("up", "down") or num is not None:
        app.show(detail={"up": f"+{step}%", "down": f"−{step}%"}.get(cmd, f"{num}%"))

    if shutil.which("wpctl"):
        target = {"up": f"{step}%+", "down": f"{step}%-"}.get(cmd, f"{num}%" if num is not None else None)
        if target:
            _run("wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", target)  # capped at 100%, like Serpantinum
    elif shutil.which("pactl"):
        target = {"up": f"+{step}%", "down": f"-{step}%"}.get(cmd, f"{num}%" if num is not None else None)
        if target:
            _run("pactl", "set-sink-volume", "@DEFAULT_SINK@", target)
    elif shutil.which("amixer"):
        if cmd == "set" and num is not None:
            target = num
        else:
            sign = "+" if cmd == "up" else "-"
            target = f"{step}%{sign}"
        _run("amixer", "set", "Master", f"{target}%" if isinstance(target, int) else target)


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
        app.say(app.locales.translate("media", "volume.unavailable"))
        return
    percent, muted = reading
    app.show(detail="muted" if muted else f"{percent}%")
    if muted:
        app.say(app.locales.translate("media", "volume.muted"))
    else:
        app.say(app.locales.translate("media", "volume.level", percent=app.lang_utils.count(percent, "percent")))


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


@app.action
def play_song(context="", **_):
    query = (context or "").strip()
    if not query:
        app.say(app.locales.translate("media", "song.not_found"))
        return
    log.info(f"Searching music sources for {query}")
    app.show(detail=query)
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
            app.show(**shown.video(result["videoId"], result["title"], artist))
            notify(title, app.locales.translate("media", "song.playing"), 8)
            if song.startswith("http"):
                app.audio.stream(song)
            else:
                app.audio.play(song)
            return

    app.say(app.locales.translate("media", "song.not_found"))
