"""CPU, memory, temperature, disk usage and network status via serpantinum-core."""
import json
import subprocess as sp
import threading

from api import app


def _sysinfo() -> dict | None:
    """Reads one sysinfo JSON sample from serpantinum-core, or None if unavailable."""
    try:
        res = sp.run(["serpantinum-core", "sysinfo"], check=False, capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            return None
        data = json.loads(res.stdout)
        return data if isinstance(data, dict) else None
    except (OSError, sp.SubprocessError, ValueError):
        return None


@app.action
def system_status(**_):
    info = _sysinfo()
    if info is None or not all(k in info for k in ("cpu", "ramPercent", "temp", "diskPercent")):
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
    info = _sysinfo()
    if info is None or not all(k in info for k in ("diskUsedGb", "diskTotalGb", "diskPercent")):
        app.say(app.locales.translate("system", "disk.unavailable"))
        return
    used_gb = round(info["diskUsedGb"])
    total_gb = round(info["diskTotalGb"])
    percent = round(info["diskPercent"])
    app.show(detail=f"{used_gb} / {total_gb} GB ({percent}%)")
    count = app.lang_utils.count
    app.say(app.locales.translate(
        "system", "disk.report",
        used=count(used_gb, "gigabyte"),
        total=count(total_gb, "gigabyte"),
        percent=count(percent, "percent"),
    ))


def _read_network_state(timeout: float = 5.0) -> dict | None:
    """Reads the initial JSON line from `serpantinum-core watch network` and terminates the watcher."""
    try:
        proc = sp.Popen(["serpantinum-core", "watch", "network"], stdout=sp.PIPE, stderr=sp.DEVNULL, text=True)
    except (OSError, sp.SubprocessError):
        return None

    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    try:
        line = proc.stdout.readline() if proc.stdout else ""
    except (OSError, ValueError):
        line = ""
    finally:
        timer.cancel()
        try:
            proc.terminate()
            proc.wait(timeout=1)
        except (OSError, sp.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass
        if proc.stdout:
            try:
                proc.stdout.close()
            except OSError:
                pass

    if not line or not line.strip():
        return None
    try:
        data = json.loads(line)
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def _classify_network(state: dict) -> str:
    """Maps a `watch network` payload to 'wifi', 'ethernet', 'limited', 'portal', or 'offline'."""
    interfaces = state.get("interfaces") or {}
    non_lo = {name: info for name, info in interfaces.items() if name != "lo" and isinstance(info, dict)}
    has_wifi = any(info.get("frequency") is not None for info in non_lo.values())
    has_addr = any(bool(info.get("ipv4")) for info in non_lo.values())
    connectivity = str(state.get("connectivity") or "unknown").lower()

    if connectivity == "full":
        return "wifi" if has_wifi else "ethernet"
    if connectivity == "limited":
        return "limited"
    if connectivity == "portal":
        return "portal"
    if connectivity == "none":
        return "offline"
    # connectivity == "unknown" (no NetworkManager): judge by non-lo IPv4 address.
    if has_addr:
        return "wifi" if has_wifi else "ethernet"
    return "offline"


_NETWORK_DETAILS = {
    "wifi": "Wi-Fi",
    "ethernet": "Ethernet",
    "limited": "No internet",
    "portal": "Captive portal",
    "offline": "Offline",
}


@app.action
def network_status(**_):
    state = _read_network_state()
    if state is None:
        app.say(app.locales.translate("system", "network.unavailable"))
        return
    status = _classify_network(state)
    app.show(detail=_NETWORK_DETAILS[status])
    app.say(app.locales.translate("system", f"network.{status}"))
