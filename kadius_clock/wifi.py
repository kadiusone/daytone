"""Read-only WiFi link status from sysfs and procfs.

Reports the radio link only — never internet reachability, SSID, or credentials,
and never changes network state.
"""
from pathlib import Path

SYS_NET = Path('/sys/class/net')
PROC_WIRELESS = Path('/proc/net/wireless')
DOWN_STATES = ('down', 'lowerlayerdown', 'notpresent', 'dormant')


def _read(path):
    try:
        return path.read_text(encoding='utf-8').strip()
    except OSError:
        return None


def _percent(level):
    # RSSI window: -100 dBm reads as0%, -50 dBm and better as100%.
    return round(max(0, min(100, (level + 100) * 2)))


def _signal(name):
    try:
        lines = PROC_WIRELESS.read_text(encoding='utf-8').splitlines()
    except OSError:
        return None
    for line in lines:
        parts = line.split()
        if not parts or parts[0].rstrip(':') != name:
            continue
        try:
            link, level = float(parts[2]), float(parts[3])
        except (IndexError, ValueError):
            return None
        if -100 <= level < 0:  # RSSI in dBm; -256 and friends mean "not measured".
            return _percent(level)
        if 0 <= link <= 100:  # Drivers without dBm fall back to link quality.
            return int(link)
        return None
    return None


def read_wifi():
    """Return {'state': connected|disconnected|unknown, 'signal': int0..100 or None}."""
    try:
        interfaces = sorted(entry.name for entry in SYS_NET.iterdir()
                            if (entry / 'wireless').exists())
    except OSError:
        return {'state': 'unknown', 'signal': None}
    state, chosen = 'unknown', None
    for name in interfaces:
        carrier = _read(SYS_NET / name / 'carrier')
        operstate = _read(SYS_NET / name / 'operstate')
        if carrier == '0':  # Kernel states no link explicitly.
            state, chosen = 'disconnected', name
        elif carrier == '1' or operstate == 'up':
            state, chosen = 'connected', name
            break
        elif operstate in DOWN_STATES:
            state, chosen = 'disconnected', name
    if state == 'unknown':  # No interface, or none readable without privileges.
        return {'state': 'unknown', 'signal': None}
    return {'state': state, 'signal': _signal(chosen) if state == 'connected' else None}
