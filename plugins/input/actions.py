"""Keyboard and mouse input."""
from api import app


@app.action
def typing(command, context="", **_):
    text = command.parameters.get("context") or context
    if text:
        app.desktop.type_text(text)


@app.action
def click(command, **_):
    app.desktop.mouse_click(command.parameters.get("button", "left"))


@app.action
def hotkey(command, **_):
    keys = command.parameters.get("hotkey") or command.parameters.get("keys")
    if isinstance(keys, str):
        keys = [keys]
    if keys:
        app.desktop.send_hotkey(keys, use_xdotool_delay=bool(command.parameters.get("xdotool", False)))


@app.action
def key(command, **_):
    name = command.parameters.get("key")
    if name:
        app.desktop.tap_key(name)


@app.action
def scroll(command, **_):
    app.desktop.mouse_scroll(
        direction=command.parameters.get("way", "up"),
        amount=int(command.parameters.get("amount", 10)),
    )
