"""Starting Stewart with the computer: a systemd service of the user's graphical session, which is there or not."""
import os
import shutil
import subprocess

from utils.constants import APP_NAME, XDG_CONFIG_HOME

UNITS = XDG_CONFIG_HOME / "systemd/user"
UNIT = """\
# Written by Stewart when "Start with the computer" is turned on in its settings
[Unit]
Description=Stewart, the voice assistant
PartOf=graphical-session.target
After=graphical-session.target pipewire.service wireplumber.service

[Service]
ExecStart="{program}"
Environment="PATH={path}"
Restart=on-failure
RestartSec=5
# "Стоп" ends Stewart with SIGKILL, for good; what Stewart started goes on
RestartPreventExitStatus=SIGKILL
KillMode=process

[Install]
WantedBy=graphical-session.target
"""


def is_enabled() -> bool:
    return (UNITS / f"graphical-session.target.wants/{APP_NAME}.service").is_symlink()


def enable(enabled: bool):
    """Has Stewart started at the next logins, or not; the one that runs goes on. ValueError if it cannot be done."""
    if enabled == is_enabled():
        return
    if enabled:
        # The session's own PATH may lack what Stewart has now, such as ~/.local/bin. The store's paths, which its package
        # adds each time, are of this build: the next one would not be started.
        path = ":".join(part for part in os.environ["PATH"].split(":") if not part.startswith("/nix/store/"))
        program = shutil.which(APP_NAME, path=path) or shutil.which(APP_NAME)
        if program is None:
            raise ValueError("The stewart program was not found")
        UNITS.mkdir(parents=True, exist_ok=True)
        unit = UNIT.format(program=program.replace("%", "%%"), path=path.replace("%", "%%"))
        (UNITS / f"{APP_NAME}.service").write_text(unit, encoding="utf-8")
    try:
        subprocess.run(["systemctl", "--user", "enable" if enabled else "disable", f"{APP_NAME}.service"], check=True,
                       capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError(f"systemd could not do it: {(getattr(e, 'stderr', '') or str(e)).strip()}") from e
