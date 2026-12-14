"""CPU, memory, temperature and disk usage, from Serpantinum's system monitor."""
import json
import subprocess as sp

from api import app


@app.action
def system_status(**_):
    try:
        info = json.loads(sp.run(["serpantinum-core", "sysinfo"], capture_output=True, text=True, timeout=10).stdout)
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
