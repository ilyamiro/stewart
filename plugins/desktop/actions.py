"""Applications, windows, workspaces and the desktop shell."""
from api import app


@app.action
def launch_app(command, context="", **_):
    cmd = command.parameters.get("command") or context
    if cmd:
        app.desktop.launch_app(cmd)


@app.action
def close_window(**_):
    app.desktop.close_active_window()


@app.action
def toggle_floating(**_):
    app.desktop.toggle_floating()


@app.action
def toggle_fullscreen(**_):
    app.desktop.toggle_fullscreen()


@app.action
def move_window_to_monitor(command, **_):
    app.desktop.move_window_to_monitor(command.parameters.get("direction", "next"))


def _workspace(command, context) -> str:
    workspace = command.parameters.get("workspace")
    return str(workspace) if workspace else app.desktop.extract_workspace(command.parameters.get("context") or context)


@app.action
def switch_workspace(command, context="", **_):
    app.desktop.switch_workspace(_workspace(command, context))


@app.action
def move_to_workspace(command, context="", **_):
    app.desktop.move_to_workspace(_workspace(command, context))


@app.action
def serp_widget(command, **_):
    app.desktop.toggle_widget(command.parameters.get("widget", "launcher"))


@app.action
def serp_reload(**_):
    app.desktop.reload_shell()


@app.action
def screenshot(command, **_):
    app.desktop.screenshot(command.parameters.get("mode", "area"))


@app.action
def lock_session(**_):
    app.desktop.lock_session()
