"""Shutdown, reboot and system updates."""
import shutil
import subprocess as sp
import threading

from api import app


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("system", key, **kwargs)


def _run(*args):
    sp.run(args, stdout=sp.DEVNULL, stderr=sp.DEVNULL)


def _power(kind: str, command, context: str):
    """kind: 'power_off' or 'power_reload'. Parameter `way`: 'off' (delayed), 'now', anything else cancels."""
    flag, systemd_verb = ("-h", "poweroff") if kind == "power_off" else ("-r", "reboot")
    way = command.parameters["way"]

    if way == "off":
        numbers = app.lang_utils.find_num(context)
        minutes = numbers[0] if numbers else 1
        if numbers:
            app.say(_t(f"{kind}.x_minutes", minutes=app.lang_utils.count(minutes, "minute", accusative=True)))
        else:
            app.say(_t(f"{kind}.one_minute"))
        if shutil.which("shutdown"):
            _run("shutdown", flag, f"+{minutes}")
        elif shutil.which("systemctl"):
            _run("systemctl", systemd_verb)

    elif way == "now":
        app.say(_t(f"{kind}.now"))

        def act():
            if shutil.which("systemctl"):
                _run("systemctl", systemd_verb)
            else:
                _run("shutdown", flag, "now")
        threading.Timer(2.5, act).start()

    else:
        app.say(_t(f"{kind}.cancel"))
        if shutil.which("shutdown"):
            _run("shutdown", "-c")


@app.action
def power_off(command, context="", **_):
    _power("power_off", command, context)


@app.action
def power_reload(command, context="", **_):
    _power("power_reload", command, context)


@app.action
def update(**_):
    custom = app.config.get("plugins", {}).get("system", {}).get("update-command")
    if custom:
        app.say(_t("update.started"))
        sp.run(custom, shell=isinstance(custom, str))
        app.say(_t("update.update_after"))
        return

    if shutil.which("nixos-rebuild"):
        app.say(_t("update.nixos"))
        return

    if shutil.which("dnf"):
        check = sp.run(["dnf", "check-update"], capture_output=True, text=True)
        pending = [line for line in check.stdout.splitlines() if line.strip() and not line.startswith("Last metadata")]
        if not pending:
            app.say(_t("update.no_update"))
            return
        app.say(_t("update.update_before", packages=app.lang_utils.count(len(pending), "package")))
        sp.run(["sudo", "dnf", "update", "--refresh", "--best", "--allowerasing", "-y"])
        app.say(_t("update.update_after"))
        return

    for manager, commands in (("apt", [["sudo", "apt", "update"], ["sudo", "apt", "upgrade", "-y"]]),
                              ("pacman", [["sudo", "pacman", "-Syu", "--noconfirm"]])):
        if shutil.which(manager):
            app.say(_t("update.started"))
            for cmd in commands:
                sp.run(cmd)
            app.say(_t("update.update_after"))
            return

    app.say(_t("update.no_manager"))
