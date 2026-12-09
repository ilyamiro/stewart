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


class DesktopService:
    """
    Hardware and Desktop Compatibility Layer for Stewart.
    Decouples user intent from specific Wayland compositors (Hyprland, Niri)
    and the Serpantinum shell.
    """

    def get_compositor(self) -> str:
        """Identifies active Wayland compositor or desktop environment."""
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            return "hyprland"
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        if "hyprland" in desktop:
            return "hyprland"
        if "niri" in desktop:
            return "niri"
        if "sway" in desktop:
            return "sway"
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
    def extract_workspace(text: str) -> str:
        """
        Extracts workspace number from text using digits, modules.words2num,
        or localized number finders.
        """
        nums = re.findall(r"\d+", text)
        if nums:
            return nums[0]

        words = text.strip().split()
        for word in words:
            clean = re.sub(r"[^a-zA-Z]", "", word).lower()
            if clean:
                try:
                    from modules.words2num import w2n
                    return str(w2n(clean))
                except Exception:
                    pass

        try:
            from utils.lang.ru import find_num
            ru_nums = find_num(text)
            if ru_nums:
                return str(ru_nums[0])
        except Exception:
            pass

        return "+1"

    def close_active_window(self) -> bool:
        """Closes the currently focused active window."""
        comp = self.get_compositor()
        if comp == "hyprland" and shutil.which("hyprctl"):
            sp.run(["hyprctl", "dispatch", "killactive"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        if comp == "niri" and shutil.which("niri"):
            sp.run(["niri", "msg", "action", "close-window"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        return False

    def toggle_floating(self) -> bool:
        """Toggles floating state for the active window."""
        comp = self.get_compositor()
        if comp == "hyprland" and shutil.which("hyprctl"):
            sp.run(["hyprctl", "dispatch", "togglefloating"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        if comp == "niri" and shutil.which("niri"):
            sp.run(["niri", "msg", "action", "toggle-window-floating"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        return False

    def toggle_fullscreen(self) -> bool:
        """Toggles fullscreen state for the active window."""
        comp = self.get_compositor()
        if comp == "hyprland" and shutil.which("hyprctl"):
            sp.run(["hyprctl", "dispatch", "fullscreen", "1"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        if comp == "niri" and shutil.which("niri"):
            sp.run(["niri", "msg", "action", "fullscreen-window"], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        return False

    def move_window_to_monitor(self, direction: str = "next") -> bool:
        """Moves active window to next/previous monitor."""
        comp = self.get_compositor()
        is_right = direction.lower() in ["next", "right"]
        if comp == "hyprland" and shutil.which("hyprctl"):
            target = "mon:+1" if is_right else "mon:-1"
            sp.run(["hyprctl", "dispatch", "movewindow", target], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        if comp == "niri" and shutil.which("niri"):
            action = "move-window-to-monitor-right" if is_right else "move-window-to-monitor-left"
            sp.run(["niri", "msg", "action", action], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        return False

    def switch_workspace(self, workspace: str) -> bool:
        """Switches desktop viewport to given workspace."""
        if self.run_serp("msg", "workspace", str(workspace)):
            return True
        comp = self.get_compositor()
        if comp == "hyprland" and shutil.which("hyprctl"):
            sp.run(["hyprctl", "dispatch", "workspace", str(workspace)], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        if comp == "niri" and shutil.which("niri"):
            sp.run(["niri", "msg", "action", "focus-workspace", str(workspace)], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            return True
        return False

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
