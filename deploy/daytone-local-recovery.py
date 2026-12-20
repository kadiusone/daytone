#!/usr/bin/python3 -I
# daytone-operation-lock-v2
"""Installed outside the application. No app imports or user-supplied root commands."""
import fcntl
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

IFACE = 'wlan0'
NMCLI = '/usr/bin/nmcli'
SYSTEMCTL = '/usr/bin/systemctl'
CONFIG = Path('/etc/daytone-local/wlan0.uuid')
OTA_SOCKET = Path('/run/daytone-ota/control.sock')
LOCK = Path('/opt/daytone/operation.lock')
BOOT_ID = Path('/proc/sys/kernel/random/boot_id')
UUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}')


def run(args, *, timeout=2):
    try:
        result = subprocess.run(args, timeout=timeout, check=True, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, errors='replace',
                                env={'LC_ALL': 'C', 'PATH': '/usr/sbin:/usr/bin'})
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip()


def nm(*args, wait=1):
    return run([NMCLI, '--wait', str(wait), *args], timeout=wait + 1)


def active_profiles():
    result = nm('-t', '-f', 'UUID,TYPE,DEVICE', 'connection', 'show', '--active')
    if result is None:
        raise RuntimeError('NetworkManager active profiles unavailable')
    profiles = {}
    for line in result.splitlines():
        uuid, kind, device = line.split(':', 2)
        if kind in ('wifi', '802-11-wireless') and UUID.fullmatch(uuid):
            profiles[uuid] = device
    return profiles


def configured_profile():
    try:
        return CONFIG.read_text(encoding='ascii').strip()
    except (OSError, UnicodeError) as exc:
        raise RuntimeError('saved wlan0 UUID unavailable') from exc


def validate_profile(uuid):
    if not UUID.fullmatch(uuid):
        raise RuntimeError('invalid Wi-Fi profile UUID')
    settings = nm('-g', 'connection.type,connection.interface-name', 'connection', 'show', 'uuid', uuid)
    if settings not in ('802-11-wireless', '802-11-wireless\n--', f'802-11-wireless\n{IFACE}'):
        raise RuntimeError('profile is not saved Wi-Fi for wlan0')


def ipv4(value, parser):
    try:
        return str(parser(value.splitlines()[0]))
    except (ValueError, IndexError, AttributeError):
        return '-'


def probe(reason, profiles=None):
    if profiles is None:
        try:
            profiles = active_profiles()
        except (RuntimeError, ValueError):
            profiles = {}
    uuid = next((uuid for uuid, device in profiles.items() if device == IFACE), '-')
    state = nm('-g', 'GENERAL.STATE', 'device', 'show', IFACE) or ''
    state = re.match(r'^\d{1,3}(?=\s|$)', state)
    address = ipv4(nm('-g', 'IP4.ADDRESS', 'device', 'show', IFACE), ipaddress.IPv4Interface)
    gateway = ipv4(nm('-g', 'IP4.GATEWAY', 'device', 'show', IFACE), ipaddress.IPv4Address)
    ping = '-' if gateway == '-' else ('yes' if run(['/usr/bin/ping', '-n', '-I', IFACE, '-c', '1',
                                                     '-W', '1', gateway]) is not None else 'no')
    dns = 'yes' if run(['/usr/bin/getent', 'ahostsv4', 'api.open-meteo.com']) is not None else 'no'
    panel = 'no'
    for host in (['127.0.0.1'] if address == '-' else ['127.0.0.1', address.split('/')[0]]):
        response = run(['/usr/bin/curl', '-q', '--noproxy', '*', '--silent', '--head', '--max-time', '1',
                        '--output', '/dev/null', '--write-out', '%{http_code}', f'http://{host}:8080/'])
        if response and re.fullmatch(r'[1-5][0-9]{2}', response):
            panel = response
            break
    print(f'daytone-wifi reason={reason} iface={IFACE} state={state[0] if state else "-"} profile={uuid} '
          f'ipv4={address} gateway={gateway} gateway_ping={ping} dns={dns} panel={panel}', flush=True)


def ota_guard():
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(2)
            connection.connect(str(OTA_SOCKET))
            connection.sendall(b'{"operation":"status","size":0,"expected":null}\n')
            with connection.makefile('rb') as reply:
                line = reply.readline(8193)
        if len(line) > 8192 or not line.endswith(b'\n'):
            raise ValueError('invalid OTA reply')
        state = json.loads(line)
        if state['operation_lock'] != 2 or state['needs_recovery'] is not False:
            raise ValueError('OTA operation lock unavailable or recovery pending')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError('OTA status unavailable') from exc


def mutate(args, *, timeout):
    # Arm before dispatch: the manager job may outlive either client or helper.
    marker = LOCK.with_name('operation.uncertain')
    marker.unlink(missing_ok=True)  # Only an earlier boot's marker can remain here.
    marker.symlink_to(BOOT_ID.read_text().strip())
    try:
        subprocess.run(args, timeout=timeout, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, env={'LC_ALL': 'C', 'PATH': '/usr/sbin:/usr/bin'})
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f'{Path(args[0]).name} did not confirm completion; local actions and OTA blocked until reboot') from exc
    marker.unlink()


def wifi_change(*args, wait):
    mutate([NMCLI, '--wait', str(wait), *args], timeout=wait + 2)


def reconnect():
    profiles = active_profiles()
    active = [uuid for uuid, device in profiles.items() if device == IFACE]
    if len(active) > 1:
        raise RuntimeError('wlan0 active profile is ambiguous')
    uuid = active[0] if active else configured_profile()
    if uuid in profiles and profiles[uuid] != IFACE:
        raise RuntimeError('saved profile is active on another interface')
    validate_profile(uuid)
    probe('pre-reconnect', profiles)
    current = active_profiles()
    if [key for key, device in current.items() if device == IFACE] != active or current.get(uuid) not in (None, IFACE):
        raise RuntimeError('active Wi-Fi changed during the probe; try again')
    if active:
        wifi_change('device', 'disconnect', IFACE, wait=8)
    wifi_change('connection', 'up', 'uuid', uuid, 'ifname', IFACE, wait=24)
    print('daytone-wifi result=profile-activated', flush=True)


def restart():
    units = ['kadius-clock.service']
    web = run([SYSTEMCTL, 'show', '-p', 'LoadState', '--value', 'kadius-web.service'])
    if web == 'loaded':
        units.append('kadius-web.service')
    elif web != 'not-found':
        print('daytone-restart web=load-state-unavailable', flush=True)
    mutate([SYSTEMCTL, '--job-mode=fail', 'restart', *units], timeout=45)
    print('daytone-restart screen=job-completed', flush=True)


def main(args):
    if args == ['probe', 'weather-first-failure']:
        probe(args[1])
    elif len(args) == 2 and args[0] == 'validate':
        validate_profile(args[1])
    elif args in (['reconnect'], ['restart']):
        try:
            lock = os.fdopen(os.open(LOCK, os.O_RDONLY | os.O_NOFOLLOW), 'rb')
        except OSError as exc:
            raise RuntimeError('OTA operation lock unavailable') from exc
        with lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError('OTA or another local service action is busy') from exc
            try:
                previous_boot = LOCK.with_name('operation.uncertain').readlink()
            except FileNotFoundError:
                pass
            else:
                if str(previous_boot) == BOOT_ID.read_text().strip():
                    raise RuntimeError('Previous operation not confirmed; OTA and local actions blocked until reboot')
            ota_guard()
            (reconnect if args[0] == 'reconnect' else restart)()
    else:
        raise RuntimeError('unknown local recovery action')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except RuntimeError as exc:
        print(f'daytone-recovery: {exc}', file=sys.stderr, flush=True)
        sys.exit(1)
    except (OSError, ValueError):
        print('daytone-recovery: local operation unavailable', file=sys.stderr, flush=True)
        sys.exit(1)
