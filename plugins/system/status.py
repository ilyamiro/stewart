"""CPU, memory, temperature, disk space and network status."""
import json
import shutil
import subprocess as sp
from pathlib import Path

from api import app

NET_DIR = Path("/sys/class/net")


@app.action
def system_status(**_):
    try:
        info = json.loads(sp.run(["serpantinum-core", "sysinfo"], check=False, capture_output=True, text=True, timeout=10).stdout)
    except (OSError, sp.SubprocessError, ValueError):
        app.say(app.locales.translate("system", "status.unavailable"))
        return
    app.show(detail=f"processor {info['cpu']:.0f}%, memory {info['ramPercent']:.0f}%, {info['temp']:.0f}°, "
                    f"disk {info['diskPercent']:.0f}%")
    count = app.lang_utils.count
    app.say(app.locales.translate(
        "system", "status.report",
        cpu=count(round(info["cpu"]), "percent"),
        ram=count(round(info["ramPercent"]), "percent"),
        temperature=count(round(info["temp"]), "degree"),
        disk=count(round(info["diskPercent"]), "percent"),
    ))


@app.action
def disk_status(**_):
    try:
        usage = shutil.disk_usage("/")
    except OSError:
        app.say(app.locales.translate("system", "disk.unavailable"))
        return
    free_gb = round(usage.free / (1024 ** 3))
    used_pct = round(usage.used / usage.total * 100) if usage.total else 0
    app.show(detail=f"{free_gb} GB free ({used_pct}% used)")
    count = app.lang_utils.count
    app.say(app.locales.translate(
        "system", "disk.report",
        free=count(free_gb, "gigabyte"),
        used=count(used_pct, "percent"),
    ))


def _read_network():
    """Returns (kind, name) where kind is 'wifi', 'ethernet', 'connected', or 'offline'."""
    if shutil.which("nmcli"):
        try:
            out = sp.check_output(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "dev"], text=True, timeout=5)
            for line in out.splitlines():
                parts = line.split(":", 2)
                if len(parts) == 3 and parts[1] == "connected":
                    kind, _, name = parts
                    if kind == "wifi":
                        return "wifi", name
                    if kind == "ethernet":
                        return "ethernet", name
            return "offline", ""
        except (OSError, sp.SubprocessError):
            pass

    if shutil.which("iwgetid"):
        try:
            ssid = sp.check_output(["iwgetid", "-r"], text=True, timeout=3).strip()
            if ssid:
                return "wifi", ssid
        except (OSError, sp.SubprocessError):
            pass

    if NET_DIR.exists():
        for iface in sorted(NET_DIR.iterdir()):
            if iface.name == "lo":
                continue
            try:
                if (iface / "operstate").read_text().strip().lower() == "up":
                    kind = "wifi" if (iface / "wireless").exists() else "ethernet"
                    return kind, iface.name
            except OSError:
                continue
    return "offline", ""


@app.action
def network_status(**_):
    kind, name = _read_network()
    if kind == "wifi" and name:
        app.show(detail=f"Wi-Fi: {name}")
        app.say(app.locales.translate("system", "network.wifi", name=name))
    elif kind == "ethernet":
        app.show(detail="Ethernet")
        app.say(app.locales.translate("system", "network.ethernet"))
    else:
        app.show(detail="Offline")
        app.say(app.locales.translate("system", "network.offline"))
