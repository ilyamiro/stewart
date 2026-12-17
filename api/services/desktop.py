"""The desktop: windows, programs, the web browser and the compositor in use.
"""
import os
import re
import shutil
import logging
import webbrowser
import subprocess as sp
from pathlib import Path
from typing import List, Union

log = logging.getLogger("service: desktop")

SERP_DISPATCH_PATHS = [
    Path.home() / ".config/hypr/serp-dispatch.sh",
    Path.home() / ".config/niri/serp-dispatch.sh",
]

# The variable each compositor sets in its session. Hyprland is last: another one nested in it inherits its variable.
COMPOSITORS = {
    "niri": "NIRI_SOCKET",
    "mango": "MANGO_INSTANCE_SIGNATURE",
    "umbriel": "UMBRIEL_SOCKET",
    "sway": "SWAYSOCK",
    "hyprland": "HYPRLAND_INSTANCE_SIGNATURE",
}

# What each compositor calls an action, given to its command below.
# Hyprland with a Lua config takes the first form, older versions the second.
COMPOSITOR_ACTIONS = {
    "close": {
        "hyprland": ["hl.dsp.window.close()", "killactive"],
        "niri": ["close-window"],
        "sway": ["kill"],
        "mango": ["killclient"],
        "umbriel": ["window-close"],
    },
    "floating": {
        "hyprland": ['hl.dsp.window.float({ action = "toggle" })', "togglefloating"],
        "niri": ["toggle-window-floating"],
        "sway": ["floating toggle"],
        "mango": ["togglefloating"],
        "umbriel": ["window-toggle-floating"],
    },
    "fullscreen": {
        "hyprland": ['hl.dsp.window.fullscreen({ mode = "maximized", action = "toggle" })', "fullscreen 1"],
        "niri": ["fullscreen-window"],
        "sway": ["fullscreen toggle"],
        "mango": ["togglefullscreen"],
        "umbriel": ["window-toggle-fullscreen"],
    },
    "monitor-next": {
        "hyprland": ['hl.dsp.window.move({ monitor = "+1" })', "movewindow mon:+1"],
        "niri": ["move-window-to-monitor-next"],
        "sway": ["move container to output right"],
        "mango": ["tagmon,right"],
        "umbriel": ["window-move-to-output-next"],
    },
    "monitor-previous": {
        "hyprland": ['hl.dsp.window.move({ monitor = "-1" })', "movewindow mon:-1"],
        "niri": ["move-window-to-monitor-previous"],
        "sway": ["move container to output left"],
        "mango": ["tagmon,left"],
        "umbriel": ["window-move-to-output-previous"],
    },
    "workspace-next": {
        "hyprland": ['hl.dsp.focus({ workspace = "+1" })', "workspace +1"],
        "niri": ["focus-workspace-down"],
        "sway": ["workspace next"],
        "mango": ["viewtoright,0"],
        "umbriel": ["workspace-next"],
    },
    "workspace-previous": {
        "hyprland": ['hl.dsp.focus({ workspace = "-1" })', "workspace -1"],
        "niri": ["focus-workspace-up"],
        "sway": ["workspace prev"],
        "mango": ["viewtoleft,0"],
        "umbriel": ["workspace-previous"],
    },
    "workspace": {
        "hyprland": ['hl.dsp.focus({ workspace = "%s" })', "workspace %s"],
        "niri": ["focus-workspace %s"],
        "sway": ["workspace number %s"],
        "mango": ["view,%s"],
        "umbriel": ["workspace-switch --index %s"],
    },
    "move-workspace": {
        "hyprland": ['hl.dsp.window.move({ workspace = "%s" })', "movetoworkspace %s"],
        "niri": ["move-column-to-workspace %s"],
        "sway": ["move container to workspace number %s"],
        "mango": ["tag,%s"],
        "umbriel": ["window-move-to-workspace --index %s"],
    },
}
COMPOSITOR_COMMANDS = {
    "hyprland": ["hyprctl", "dispatch"],
    "niri": ["niri", "msg", "action"],
    "sway": ["swaymsg"],
    "mango": ["mmsg", "dispatch"],
    "umbriel": ["umbriel", "msg"],
}


class DesktopService:
    """
    Hardware and Desktop Compatibility Layer for Stewart.
    Decouples user intent from specific Wayland compositors (Hyprland, Niri, Sway, Mango, Umbriel)
    and the Serpantinum shell.
    """

    def get_compositor(self) -> str:
        """Identifies active Wayland compositor or desktop environment."""
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        for compositor, variable in COMPOSITORS.items():
            if os.environ.get(variable) or compositor in desktop:
                return compositor
        if shutil.which("hyprctl"):
            return "hyprland"
        if shutil.which("niri"):
            return "niri"
        return "other"

    def run_serp(self, *args) -> bool:
        """Executes a command through Serpantinum dispatch scripts or binary."""
        for script_path in SERP_DISPATCH_PATHS:
            if script_path.exists() and os.access(script_path, os.X_OK):
                try:
                    res = sp.run([str(script_path), *args], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
                    if res.returncode == 0:
                        return True
                except Exception as e:
                    log.debug(f"Failed to execute {script_path}: {e}")

        serp = shutil.which("serpantinum")
        if serp:
            try:
                res = sp.run([serp, *args], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
                return res.returncode == 0
            except Exception as e:
                log.debug(f"Failed to execute serpantinum: {e}")
        return False

    def serp_output(self, *args) -> str:
        """Runs a Serpantinum command and returns its output, or "" when it fails."""
        script = next((path for path in SERP_DISPATCH_PATHS if os.access(path, os.X_OK)), "serpantinum")
        try:
            res = sp.run([str(script), *args], capture_output=True, text=True, timeout=15)
        except (OSError, sp.SubprocessError) as e:
            log.debug(f"Failed to execute serpantinum {args}: {e}")
            return ""
        return res.stdout.strip() if res.returncode == 0 else ""

    @staticmethod
    def extract_workspace(text: str) -> str | None:
        """
        Extracts workspace number from text using digits, ordinals, or localized number finders, or None.
        """
        if not text:
            return None
        nums = re.findall(r"\d+", text)
        if nums:
            return nums[0]

        try:
            from utils.lang import en, ru
            for finder in (ru.find_ordinal, en.find_ordinal):
                found = finder(text)
                if found is not None:
                    return str(found)
        except Exception:
            pass

        words = text.strip().split()
        for word in words:
            clean = re.sub(r"[^a-zA-Z]", "", word).lower()
            if clean:
                try:
                    from modules.words2num import w2n
                    return str(w2n(clean))
                except Exception:
                    pass

        return None

    def _ask_compositor(self, action: str, value: str = "") -> bool:
        """Has the compositor do one of COMPOSITOR_ACTIONS; False when it could not."""
        comp = self.get_compositor()
        for form in COMPOSITOR_ACTIONS[action].get(comp, []):
            form = form.replace("%s", value)
            command = COMPOSITOR_COMMANDS[comp] + ([form] if form.startswith("hl.") else form.split())
            try:
                res = sp.run(command, capture_output=True, text=True, timeout=5)
            except (OSError, sp.SubprocessError) as e:
                log.error(f"Failed to run {command}: {e}")
                return False
            # hyprctl may exit with 0 after an error, but says "ok" only when it worked.
            if res.returncode == 0 and (comp != "hyprland" or res.stdout.strip() == "ok"):
                return True
            log.warning(f"{' '.join(command)}: {(res.stderr or res.stdout).strip()}")
        return False

    def close_active_window(self) -> bool:
        """Closes the currently focused active window."""
        return self._ask_compositor("close")

    def toggle_floating(self) -> bool:
        """Toggles floating state for the active window."""
        return self._ask_compositor("floating")

    def toggle_fullscreen(self) -> bool:
        """Toggles fullscreen state for the active window."""
        return self._ask_compositor("fullscreen")

    def move_window_to_monitor(self, direction: str = "next") -> bool:
        """Moves active window to next/previous monitor."""
        return self._ask_compositor("monitor-next" if direction.lower() in ["next", "right"] else "monitor-previous")

    def switch_workspace(self, workspace: str) -> bool:
        """Switches desktop viewport to given workspace: its number, "+1" or "-1"."""
        action = {"+1": "workspace-next", "-1": "workspace-previous"}.get(workspace, "workspace")
        return self._ask_compositor(action, workspace) or self.run_serp("msg", "workspace", workspace)

    def move_window_to_workspace(self, workspace: str) -> bool:
        """Moves the active window to the given workspace number."""
        return self._ask_compositor("move-workspace", workspace)

    _TEXT_MIME_NAMES = {"utf8_string", "string", "text"}

    def get_clipboard(self) -> tuple[str, str | None]:
        """
        Inspects and reads clipboard via wl-paste only.
        Returns (status, text) where status is 'text', 'empty', 'password', 'non_text', or 'unavailable'.
        Selections marked with x-kde-passwordManagerHint are never read.
        """
        if not shutil.which("wl-paste"):
            return "unavailable", None
        try:
            listed = sp.run(["wl-paste", "--list-types"], capture_output=True, text=True, timeout=3)
        except (OSError, sp.SubprocessError) as e:
            log.debug(f"Failed to list clipboard types via wl-paste: {e}")
            return "unavailable", None

        if listed.returncode != 0:
            if "nothing is copied" in (listed.stderr or "").lower():
                return "empty", ""
            return "unavailable", None

        types = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        if not types:
            return "empty", ""
        if any(t == "x-kde-passwordManagerHint" for t in types):
            return "password", ""
        if not any(t.lower().startswith("text/plain") or t.lower() in self._TEXT_MIME_NAMES for t in types):
            return "non_text", ""

        try:
            res = sp.run(["wl-paste", "--no-newline"], capture_output=True, text=True, timeout=3)
        except (OSError, sp.SubprocessError) as e:
            log.debug(f"Failed to read clipboard via wl-paste: {e}")
            return "unavailable", None
        if res.returncode == 0:
            return "text", res.stdout
        if "nothing is copied" in (res.stderr or "").lower():
            return "empty", ""
        return "unavailable", None

    def toggle_widget(self, widget: str = "launcher") -> bool:
        """Toggles a shell widget (e.g. launcher, clipboard, music, calendar)."""
        return self.run_serp("msg", "toggle", widget)

    def reload_shell(self) -> bool:
        """Forces quickshell / Serpantinum shell reload."""
        return self.run_serp("reload")

    def screenshot(self, mode: str = "area") -> bool:
        """Takes a screenshot and copies it to clipboard."""
        if mode == "full":
            if self.run_serp("screenshot", "--full"):
                return True
            if shutil.which("grim"):
                sp.run(["bash", "-c", "grim - | wl-copy"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
                return True
        else:
            if self.run_serp("screenshot"):
                return True
            if shutil.which("grim") and shutil.which("slurp"):
                sp.run(["bash", "-c", "grim -g \"$(slurp)\" - | wl-copy"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
                return True
        return False

    def lock_session(self) -> bool:
        """Locks the active session cleanly."""
        if self.run_serp("lock"):
            return True
        if shutil.which("loginctl"):
            sp.run(["loginctl", "lock-session"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        return False

    def launch_app(self, command: Union[str, List[str]], detached: bool = True) -> bool:
        """Launches a desktop application in detached background mode."""
        try:
            cmd = [os.path.expanduser(arg) for arg in (command if isinstance(command, list) else command.split())]
            if detached:
                sp.Popen(cmd, stdout=sp.DEVNULL, stderr=sp.DEVNULL, start_new_session=True)
            else:
                sp.run(cmd, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        except Exception as e:
            log.error(f"Failed to launch application '{command}': {e}")
            return False

    def open_url(self, url: str) -> bool:
        """Opens a URL in the user's default browser."""
        try:
            return webbrowser.open(url)
        except Exception as e:
            log.error(f"Failed to open URL '{url}': {e}")
            return False

    def media_control(self, action: str = "play-pause") -> bool:
        """Dispatches media playback controls via playerctl."""
        if shutil.which("playerctl"):
            sp.run(["playerctl", action], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        return False
