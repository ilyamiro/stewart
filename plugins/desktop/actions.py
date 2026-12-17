"""Applications, windows, workspaces and the desktop shell."""
import json
import logging
import time
from pathlib import Path

from api import app
from api import shown as views
from utils.levels import parse_level_change

log = logging.getLogger("plugin: desktop")

SCREENSHOTS = "~/Pictures/Screenshots"  # where Serpantinum saves them by default
NOT_PROGRAMS = {"killall", "pkill", "gio", "bluetoothctl", "sudo", "serpantinum"}  # what launch_app runs but programs


@app.action
def launch_app(command, context="", *, shown, **_):
    program = command.parameters.get("command") or context
    if not program:
        return
    words = program if isinstance(program, list) else program.split()
    view = views.opened(words)
    if view:
        shown.change(**view)
    elif not command.show:
        shown.change(icon="application", doing="Starting", done="Started", detail=words[0])
    if not app.desktop.launch_app(program):
        raise RuntimeError(f"{words[0]} could not be started")
    address = next((word for word in words if word.startswith("http")), None)
    if address:
        return app.Result(**views.look_up(address))


@app.agent_knows
def programs() -> str:
    """The programs the voice commands start, the user's own included: "открой телеграм: Telegram"."""
    started = {}
    for command in app.manager.commands:
        program = command.parameters.get("command")
        if not program or app.find_action(command.action_key) is not launch_app:
            continue
        words = program if isinstance(program, list) else str(program).split()
        if words and words[0] not in NOT_PROGRAMS:
            started.setdefault(" ".join(words), " ".join(command.keywords))
    if not started:
        return ""
    return "What the fixed voice commands start:\n" + "\n".join(f"{said}: {program}" for program, said in started.items())


def _check(done):
    """Makes the desktop app show the command as failed, unless it is done."""
    if not done:
        raise RuntimeError("The compositor did not do it")


@app.action
def close_window(**_):
    _check(app.desktop.close_active_window())


@app.action
def toggle_floating(**_):
    _check(app.desktop.toggle_floating())


@app.action
def toggle_fullscreen(**_):
    _check(app.desktop.toggle_fullscreen())


@app.action
def move_window_to_monitor(command, **_):
    _check(app.desktop.move_window_to_monitor(command.parameters.get("direction", "next")))


def _workspace(command, context) -> str | None:
    workspace = command.parameters.get("workspace")
    return str(workspace) if workspace else app.desktop.extract_workspace(command.parameters.get("context") or context)


def _has_workspace(command=None, context="", text="", **_) -> bool:
    if command and command.parameters.get("workspace"):
        return True
    return app.desktop.extract_workspace(text or context) is not None


def _numbered(workspace: str) -> dict:
    """The view of a workspace by its number; "+1" and the like are not shown."""
    return {"detail": workspace} if workspace.isdigit() else {}


@app.action(accepts=_has_workspace)
def switch_workspace(command, context="", **_):
    workspace = _workspace(command, context)
    if not workspace:
        return app.Result("")  # not understood: nothing was done
    _check(app.desktop.switch_workspace(workspace))
    return app.Result(**_numbered(workspace))


@app.action(accepts=_has_workspace)
def move_window_to_workspace(command, context="", **_):
    workspace = _workspace(command, context)
    if not workspace:
        return app.Result("")  # not understood: nothing was done
    _check(app.desktop.move_window_to_workspace(workspace))
    return app.Result(**_numbered(workspace))


_MAX_CLIPBOARD_SPEAK = 240


@app.action
def read_clipboard(**_):
    status, text = app.desktop.get_clipboard()
    if status == "password":
        return app.Result(app.locales.translate("desktop", "clipboard.password"))
    if status == "non_text":
        return app.Result(app.locales.translate("desktop", "clipboard.non_text"))
    if status == "unavailable" or text is None:
        return app.Result(app.locales.translate("desktop", "clipboard.unavailable"))
    cleaned = " ".join(text.split())
    if status == "empty" or not cleaned:
        return app.Result(app.locales.translate("desktop", "clipboard.empty"))
    if len(cleaned) > _MAX_CLIPBOARD_SPEAK:
        snippet = cleaned[:_MAX_CLIPBOARD_SPEAK].rsplit(" ", 1)[0]
        return app.Result(app.locales.translate("desktop", "clipboard.truncated", text=snippet), detail=snippet + "…")
    return app.Result(app.locales.translate("desktop", "clipboard.text", text=cleaned), detail=cleaned)


@app.action
def serp_widget(command, **_):
    app.desktop.toggle_widget(command.parameters.get("widget", "launcher"))


@app.action
def serp_reload(**_):
    app.desktop.reload_shell()


@app.action
def screenshot(command, **_):
    started = time.time()
    app.desktop.screenshot(command.parameters.get("mode", "area"))
    folder = Path(app.desktop.serp_output("config", "get", "screenshotDir") or SCREENSHOTS).expanduser()
    taken = [path for path in folder.glob("*.png") if path.stat().st_mtime >= started]
    if taken:
        return app.Result(preview={"title": taken[-1].name, "subtitle": str(folder), "url": taken[-1].as_uri(),
                                   "image": taken[-1].as_uri()})


@app.action
def lock_session(**_):
    app.desktop.lock_session()


def _switch(command) -> str:
    return "on" if command.parameters.get("way", "on") == "on" else "off"


@app.action
def night_light(command, context="", **_):
    """
    Switches Serpantinum's night light the way its own toggle does: through the shell's settings,
    which it watches and applies. A number in the context sets the strength (0-100) and turns it on.
    """
    _, strength = parse_level_change("set", context, app.lang_utils)
    enabled = strength is not None or _switch(command) == "on"

    # Unreadable settings must not be mistaken for empty ones: they are written back as a whole below.
    try:
        display = json.loads(app.desktop.serp_output("config", "get", "display", "{}"))
    except ValueError:
        display = None
    if not isinstance(display, dict):
        raise RuntimeError("Could not read Serpantinum's display settings; the night light is left as it is")
    monitors = display.setdefault("monitors", {})
    for name in set(monitors) | set(app.desktop.serp_output("info", "monitors").split()):
        monitors.setdefault(name, {})["enabled"] = enabled
        if strength is not None:
            monitors[name]["temperature"] = strength
    if "enabled" in display:
        display["enabled"] = enabled
    _check(app.desktop.run_serp("config", "set", "display", json.dumps(display)))
    return app.Result(**({} if strength is None else {"detail": f"{strength}%"}))


@app.action
def do_not_disturb(command, **_):
    app.desktop.run_serp("set", "notifications", "dnd", _switch(command))


@app.action
def caffeine(command, **_):
    """Keeps the screen from dimming, locking and sleeping."""
    app.desktop.run_serp("set", "idle", "caffeine", _switch(command))


@app.action
def clear_notifications(**_):
    app.desktop.run_serp("trigger", "notifications", "clear")


@app.action
def next_wallpaper(**_):
    app.desktop.run_serp("set", "wallpaper", "random")
