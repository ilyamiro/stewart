"""
How the desktop app shows what was done: "Opened app: Telegram", with its icon.

A view is a dict:
  icon     a name of config/icons.yaml, or any character of the Nerd Font; sent to the app as the character
  color    of the icon, "#2aabee"; that of config/icons.yaml unless it is given
  app      an icon of the desktop's icon theme, shown instead of `icon` if there is one
  doing    what it says meanwhile ("Opening app"), also when it failed
  done     what it says afterwards ("Opened app")
  detail   what it was done with ("Telegram")
  code     whether `detail` is a command
  preview  what was opened: title, subtitle, url, image and whether that is a poster (upright)
  until    the time (as time.time()) it counts down to, in place of `detail` until then: a timer
  since    the time it counts up from, in place of `detail` while it is there: a stopwatch

A command has its view in commands.yaml (`show:`); its action adds to it by returning app.Result(detail=...), or
changes it while it runs or later with the `shown` it is given: shown.change(detail=...).
"""
import logging
import os
import re
import threading
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from utils.constants import DEFAULT_CONFIG_DIR
from utils.system import load_yaml

log = logging.getLogger("API: shown")

ICONS = {name: {"icon": chr(int(code, 16)), "color": color}
         for name, (code, color) in load_yaml(str(DEFAULT_CONFIG_DIR / "icons.yaml")).items()}
TIMEOUT = 8  # seconds to look a video up

# The sites with a name and an icon of their own, by the end of their address.
SITES = {
    "youtube.com": ("YouTube", "youtube"), "google.com": ("Google", "google"), "github.com": ("GitHub", "github"),
    "mail.google.com": ("Gmail", "email"), "gmail.com": ("Gmail", "email"),
    "calendar.google.com": ("Google Calendar", "calendar"), "drive.google.com": ("Google Drive", "google-drive"),
    "maps.google.com": ("Google Maps", "map"), "facebook.com": ("Facebook", "facebook"),
    "instagram.com": ("Instagram", "instagram"), "twitter.com": ("Twitter", "twitter"), "x.com": ("X", "twitter"),
    "telegram.org": ("Telegram", "telegram"), "lichess.org": ("Lichess", "web"),
}
VIDEO = re.compile(r"(?:youtu\.be/|youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/))([\w-]{11})")
# Serpantinum's panels, by the name it knows them by.
PANELS = {"launcher": ("Launcher", "apps"), "applauncher": ("Launcher", "apps"), "clipboard": ("Clipboard", "clipboard"),
          "music": ("Music", "music"), "calendar": ("Calendar", "calendar"), "volume": ("Volume", "volume"),
          "network": ("Network", "wifi"), "system": ("System", "chart"), "wallpaper": ("Wallpaper", "wallpaper"),
          "guide": ("Shortcuts", "keyboard"), "settings": ("Shortcuts", "keyboard")}
# Programs that only start the one after them
WRAPPERS = {"setsid", "nohup", "env", "sudo", "exec", "gtk-launch", "steam-run", "nice"}
OPENERS = {"xdg-open", "gio", "handlr"}
TERMINALS = {"kitty", "foot", "alacritty", "ghostty", "wezterm", "xterm"}

def view(icon: str, doing: str, done: str, **more) -> dict:
    return _resolved({"icon": icon, "doing": doing, "done": done, **more})


class Shown:
    """
    A command in the conversation. It may run before it is there (see app/early.py): what its action says about it
    until then is kept.
    """

    def __init__(self, conversations, command, request=""):
        self.conversations = conversations
        self.command = command
        self.request = request or " ".join(command.keywords)  # the words it was said in
        self.answer = ""  # what its action said, unless it is one of the command's fixed responses
        self.view = {**ICONS["gear"], **_resolved(command.show or _unknown(command))}
        self.message = None
        self._lock = threading.Lock()

    def add(self, state: str) -> dict:
        parameters = ", ".join(f"{key}={value!r}" for key, value in (self.command.parameters or {}).items())
        with self._lock:
            self.message = self.conversations.add(
                "tool", name=self.command.action, title=" ".join(self.command.keywords),
                input=f"{self.command.action}({parameters})", output="", state=state, parts=[self.view],
                request=self.request, answer=self.answer)
        return self.message

    def change(self, **more):
        with self._lock:
            self.view = {**self.view, **_resolved(more)}
            if self.message:
                self.conversations.update(self.message, parts=[self.view])

    def came_to(self, result):
        """Adds what its action returned to it: the view and the answer of an app.Result."""
        if isinstance(result, Result):
            self.change(**result.view)
            if result.say:
                self.answered(result.say)

    def answered(self, text: str):
        if text in self.command.responses:
            return
        with self._lock:
            self.answer = f"{self.answer} {text}".strip()
            if self.message:
                self.conversations.update(self.message, answer=self.answer)


class Result:
    """
    What an action came to, if it returns one: `say`, what Stewart answers in place of the command's fixed response
    ("" for nothing), and what is added to the command's view: app.Result("Twenty one degrees", detail="21°").
    """

    def __init__(self, say: str = None, **view):
        self.say = say
        self.view = view


class Failure(Exception):
    """Raised by an action that failed, with what Stewart says of it in place of its general "failed"."""


def _resolved(view: dict) -> dict:
    icon = ICONS.get(view.get("icon"))
    return {**icon, **view, "icon": icon["icon"]} if icon else view


def _unknown(command) -> dict:
    name = command.action.replace("_", " ").capitalize()
    return {"doing": name, "done": name, "detail": " ".join(command.keywords)}


# Programs

def _entries():
    """The applications installed, as their desktop entries; the user's own come first."""
    data = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share"),
            *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    seen = set()
    for directory in data:
        for path in sorted(Path(directory, "applications").glob("*.desktop")):
            if path.name in seen:
                continue
            seen.add(path.name)
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError as e:  # a link to a program that was removed
                log.debug(f"{path}: {e}")
                continue
            section = text.partition("[Desktop Entry]")[2].split("\n[", 1)[0]
            # configparser would take ten times as long.
            yield path.stem, dict(re.findall(r"^(\w+) *= *(.*?) *$", section, re.MULTILINE))


def program(command: list) -> dict | None:
    """The `detail` and `app` of the application that `command`, or the name in it, stands for; None if unknown."""
    name, arguments = Path(command[0]).name.lower(), set(command[1:])
    best, best_score = None, 0
    for stem, entry in _entries():
        started = [word for word in entry.get("Exec", "").replace('"', "").split() if "=" not in word or word[0] == "-"]
        score = (8 if started and Path(started[0]).name.lower() == name and name not in WRAPPERS | OPENERS | {"flatpak"}
                 else 6 if name == stem.lower()
                 else 4 if name in (stem.lower().rsplit(".", 1)[-1], entry.get("Name", "").lower(),
                                    entry.get("StartupWMClass", "").lower())
                 else 0)
        if score:
            score += 2 * len(arguments & set(started[1:])) - (entry.get("NoDisplay") == "true")
        if score > best_score:
            best, best_score = entry, score
    if best is None:
        return None
    found = {"detail": best.get("Name", command[0]).removesuffix(" wrapper")}  # as nixpkgs calls Neovim
    return {**found, "app": best["Icon"]} if best.get("Icon") else found


def unwrapped(command: list) -> list:
    """`command` without the programs that only start it: `setsid -f Telegram` is `Telegram`."""
    while command:
        name = Path(command[0]).name
        if name in WRAPPERS:
            command = command[1:]
            while command and (command[0].startswith("-") or name == "env" and "=" in command[0]):
                command = command[1:]
        elif name in ("flatpak", "gapplication") and command[1:2] in (["run"], ["launch"]):
            return [word for word in command[2:] if not word.startswith("-")][:1]
        elif name in TERMINALS and command[1:2] in (["-e"], ["--"]):
            command = command[2:]
        else:
            break
    return command


def opened(command: list) -> dict | None:
    """The view of starting `command`: an app, an address, a folder or a panel. None if it is none of these."""
    command = unwrapped(command)
    if not command:
        return None
    name, arguments = Path(command[0]).name, [word for word in command[1:] if not word.startswith("-")]
    address = next((word for word in arguments if re.match(r"https?://", word)), None)
    if address:
        return page(address)
    if name in ("killall", "pkill") and arguments:
        return view("window-close", "Closing app", "Closed app",
                    **(program(arguments[-1:]) or {"detail": arguments[-1]}))
    if name in OPENERS and arguments and arguments[0] != "trash":
        return _opened_path(arguments[-1])
    if name == "serpantinum" and arguments[:2] in (["msg", "toggle"], ["msg", "open"]) and len(arguments) > 2:
        title, icon = PANELS.get(arguments[2], (arguments[2].capitalize(), "window"))
        return view(icon, "Opening panel", "Opened panel", detail=title)
    found = program(command)
    return view("application", "Opening app", "Opened app", **found) if found else None


def _opened_path(path: str) -> dict:
    path = Path(unquote(path.removeprefix("file://"))).expanduser()
    if path.is_dir():
        return view("folder", "Opening folder", "Opened folder", detail="Home" if path == Path.home() else path.name)
    return view("file", "Opening file", "Opened file", detail=path.name)


# Addresses

def page(url: str) -> dict:
    """The view of opening `url`."""
    if VIDEO.search(url):
        return view("youtube", "Opening YouTube video", "Opened YouTube video")
    parts = urlsplit(url)
    host = (parts.hostname or url).removeprefix("www.")
    asked = parse_qs(parts.query)
    if host == "youtube.com" and parts.path == "/results" and "search_query" in asked:
        return view("youtube", "Searching YouTube", "Searched YouTube", detail=asked["search_query"][0])
    if host in ("google.com", "duckduckgo.com", "bing.com") and "q" in asked:
        return view("search", "Searching the web", "Searched the web", detail=asked["q"][0])
    known = max((site for site in SITES if host == site or host.endswith("." + site)), key=len, default=None)
    name, icon = SITES.get(known, (host, "web"))
    return view(icon, "Opening site", "Opened site", detail=name)


def video(video_id: str, title: str, subtitle: str = "") -> dict:
    """What a view gets to show a YouTube video."""
    return {"detail": title, "preview": {"title": title, "subtitle": subtitle,
                                         "url": f"https://www.youtube.com/watch?v={video_id}",
                                         "image": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"}}


def look_up(url: str) -> dict:
    """What can be found out about the video or film at `url`, to add to its view. This asks YouTube or IMDb."""
    import requests

    try:
        if found := VIDEO.search(url):
            about = requests.get("https://www.youtube.com/oembed", timeout=TIMEOUT, params={
                "format": "json", "url": f"https://www.youtube.com/watch?v={found[1]}"}).json()
            return video(found[1], about["title"], about["author_name"])
        if found := re.search(r"\btt\d{7,}\b", url):
            film = requests.get(f"https://v3.sg.media-imdb.com/suggestion/x/{found[0]}.json", timeout=TIMEOUT).json()["d"][0]
            image = film.get("i", {}).get("imageUrl", "").replace("._V1_.", "._V1_UY400_.")
            return {"preview": {"title": film["l"], "subtitle": ", ".join(str(film[key]) for key in ("y", "s") if key in film),
                                "url": url, "image": image, "poster": True}}
    except (requests.RequestException, ValueError, KeyError, IndexError) as e:
        log.warning(f"Nothing found out about {url}: {e!r}")
    return {}
