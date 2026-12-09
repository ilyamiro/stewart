"""Android phone over adb (device IP: $ADB_DEVICE_IP)."""
import logging
import re
import subprocess

from api import app
from utils.constants import ADB_DEVICE_IP
from utils.system import notify, run_stdout

log = logging.getLogger("plugin: phone")


def _t(key: str, **kwargs) -> str:
    return app.locales.translate("phone", key, **kwargs)


def _is_charging():
    """Check if the device is charging based on dumpsys battery output."""
    try:
        output = run_stdout('adb', 'shell', 'dumpsys', 'battery')

        ac_powered = re.search(r'AC powered:\s*(\w+)', output)
        usb_powered = re.search(r'USB powered:\s*(\w+)', output)
        wireless_powered = re.search(r'Wireless powered:\s*(\w+)', output)

        if (ac_powered and ac_powered.group(1) == 'true') or \
                (usb_powered and usb_powered.group(1) == 'true') or \
                (wireless_powered and wireless_powered.group(1) == 'true'):
            return True
    except Exception as e:
        log.warning(f"Error checking charging state: {e}")
    return False


@app.action
def phone_battery(**_):
    _ensure_connected()
    try:
        charging = _is_charging()
        output = run_stdout('adb', 'shell', 'dumpsys', 'battery')
        battery_match = re.search(r'level:\s*(\d+)', output)
        battery = int(battery_match.group(1)) if battery_match else 0

        phone_model = run_stdout("adb", "shell", "getprop", "ro.product.manufacturer").strip() + " " + \
                      run_stdout("adb", "shell", "getprop", "ro.product.marketname").strip().upper()

        if charging:
            level = "charging"
        elif battery <= 10:
            level = "critical"
        elif battery <= 20:
            level = "low"
        elif battery <= 50:
            level = "moderate"
        else:
            level = "enough"

        app.say(_t("battery.spoken", percent=app.lang_utils.count(battery, "percent"),
                   suggestion=_t(f"battery.suggestion.{level}")))
        notify(f"{phone_model}: {battery}%", _t(f"battery.notification.{level}"), 60)
    except Exception as e:
        log.error(f"Failed to check battery via adb: {e}")
        app.say(_t("battery.failed"))


def _connect(device_ip: str = ADB_DEVICE_IP):
    try:
        subprocess.run(["adb", "connect", f"{device_ip}:5555"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.debug(f"Connected to {device_ip} via adb")
    except Exception as e:
        log.warning(f"Failed to connect to adb device {device_ip}: {e}")


def _ensure_connected(device_ip: str = ADB_DEVICE_IP):
    try:
        output = run_stdout("adb", "devices")
        if device_ip in output:
            return True
        _connect(device_ip)
    except Exception as e:
        log.warning(f"Error checking adb devices: {e}")
