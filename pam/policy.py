#!/usr/bin/python3 -I
"""Persistent Wi-Fi choices and per-boot password timestamps for PAM."""

import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time

RUNTIME = Path("/run/facial-unlock")
SETTINGS = Path("/etc/facial-unlock")
PASSWORD_WINDOW = 6 * 60 * 60
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
BSSID = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")


def seconds_since_boot():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def read_json(path, kind):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
            info = os.fstat(stream.fileno())
            if info.st_uid != 0 or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                return kind()
            value = json.loads(stream.read(16384))
            return value if isinstance(value, kind) else kind()
    except (OSError, ValueError):
        return kind()


def save_json(path, value, directory_mode):
    path.parent.mkdir(mode=directory_mode, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream)
            stream.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def get_active_wifi():
    """Identify a WPA2/WPA3 personal association from its applied NM settings."""
    from gi.repository import Gio, GLib

    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    nm = "org.freedesktop.NetworkManager"

    def call(path, interface, method, signature=None, arguments=()):
        parameters = GLib.Variant(signature, arguments) if signature else None
        return bus.call_sync(nm, path, interface, method, parameters, None,
                             Gio.DBusCallFlags.NONE, 350, None).unpack()[0]

    def prop(path, interface, name):
        return call(path, "org.freedesktop.DBus.Properties", "Get", "(ss)", (interface, name))

    devices = call("/org/freedesktop/NetworkManager", nm, "GetDevices")
    for device in devices:
        if prop(device, f"{nm}.Device", "DeviceType") != 2:
            continue
        if prop(device, f"{nm}.Device", "State") != 100:
            continue
        settings = call(device, f"{nm}.Device", "GetAppliedConnection", "(u)", (0,))
        uuid = settings.get("connection", {}).get("uuid", "").lower()
        key_mgmt = settings.get("802-11-wireless-security", {}).get("key-mgmt")
        if key_mgmt not in {"wpa-psk", "sae"} or not UUID.fullmatch(uuid):
            continue
        ap = prop(device, f"{nm}.Device.Wireless", "ActiveAccessPoint")
        if ap == "/":
            continue
        bssid = prop(ap, f"{nm}.AccessPoint", "HwAddress").lower()
        if BSSID.fullmatch(bssid) and prop(ap, f"{nm}.AccessPoint", "RsnFlags"):
            return {"uuid": uuid, "bssid": bssid, "security": key_mgmt}
    return None


def active_wifi():
    try:
        from gi.repository import GLib
        try:
            return get_active_wifi()
        except GLib.Error:
            return None
    except (ImportError, OSError, AttributeError):
        return None


def stamp_age(stamp):
    value = stamp.get("at")
    return seconds_since_boot() - value if type(value) in (int, float) else float("inf")


def access_allowed(stamp, trusted, current_wifi):
    age = stamp_age(stamp)
    if 0 <= age < PASSWORD_WINDOW:
        return True
    # An accepted password in this boot is required even on a trusted network.
    if not (0 <= age < float("inf")) or not trusted:
        return False
    wifi = current_wifi()
    return wifi is not None and wifi in trusted


def main():
    if os.geteuid() != 0 or len(sys.argv) != 3 or not sys.argv[2].isdigit():
        return 1
    action, uid = sys.argv[1:]
    stamp_path = RUNTIME / f"password-{uid}"
    settings_path = SETTINGS / f"wifi-{uid}.json"
    if action == "password":
        wifi = active_wifi()
        save_json(stamp_path, {"at": seconds_since_boot(), "wifi": wifi}, 0o755)
        return 0
    if action == "forget":
        settings_path.unlink(missing_ok=True)
        print("Redes Wi-Fi confiáveis removidas.")
        return 0

    stamp = read_json(stamp_path, dict)
    trusted = read_json(settings_path, list)
    if action == "allowed":
        return 0 if access_allowed(stamp, trusted, active_wifi) else 1
    if action == "trust":
        wifi = active_wifi()
        if not wifi:
            print("Conecte-se a uma rede WPA2/WPA3 pessoal e tente novamente.", file=sys.stderr)
            return 1
        if not 0 <= stamp_age(stamp) < PASSWORD_WINDOW:
            print("O cadastro exige uma senha aceita pelo GNOME há menos de 6 horas. "
                  "Desbloqueie a tela com a senha nesta rede.", file=sys.stderr)
            return 1
        if wifi != stamp.get("wifi"):
            print("O ponto de acesso atual difere do registrado na última senha. "
                  "Desbloqueie o GNOME com a senha nesta rede.", file=sys.stderr)
            return 1
        if wifi not in trusted:
            save_json(settings_path, [*trusted, wifi], 0o700)
        print(f"Rede confiável registrada para o ponto de acesso {wifi['bssid']}.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
