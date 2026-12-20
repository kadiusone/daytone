#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077

if [[ ($# != 2 || ${1:-} != enable) && ($# != 1 || ${1:-} != disable) ]]; then
    printf 'Usage: %s enable WLAN0_PROFILE_UUID | disable\n' "$0" >&2
    exit 2
fi
[[ $EUID == 0 ]] || { echo 'Run from a trusted staging directory as administrator.' >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
CONFIG=/etc/daytone-local
LIB=/usr/local/lib/daytone-local
UNITS=/etc/systemd/system
POLICY=/etc/sudoers.d/daytone-local-recovery
LEGACY=/etc/sudoers.d/kadius-local-restart
BACKUP=$CONFIG/restart-policy-v1.8.14
services=(daytone-local-restart.service daytone-wifi-reconnect.service)

legacy_policy_can_restore() {
    local worker=/usr/local/lib/daytone-ota/ota.py
    local control=/run/daytone-ota/control.sock
    local checksum
    if [[ ! -e /opt/daytone/state.json && ! -S $control ]]; then
        return 0
    fi
    [[ -f $worker && ! -L $worker ]] || return 1
    checksum=$(sha256sum "$worker")
    [[ ${checksum%% *} == e6131c266d8fc807661f869d819ca1636de09c68c20b9c8b398331e005c7351d ]] || return 1
    /usr/bin/python3 -I - "$control" <<'STATUS'
import json
import socket
import sys

try:
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(2)
        connection.connect(sys.argv[1])
        connection.sendall(b'{"operation":"status","size":0,"expected":null}\n')
        with connection.makefile('rb') as reply:
            state = json.loads(reply.readline(8192))
    if (state.get('available') is True and state.get('busy') is False
            and 'operation_lock' not in state):
        sys.exit(0)
except (OSError, ValueError, AttributeError):
    pass
sys.exit(1)
STATUS
}

# Run only during a local maintenance window, with no OTA or service action in progress.
for service in "${services[@]}"; do
    state=$(systemctl show -p ActiveState --value "$service")
    [[ $state == inactive || $state == failed ]] || { echo "Action in progress: $service" >&2; exit 1; }
done

for dir in "$CONFIG" "$LIB"; do
    if [[ -e $dir || -L $dir ]]; then
        [[ ! -L $dir && -d $dir && $(stat -c '%u:%a' -- "$dir") == @(0:700|0:755) ]] || {
            echo "Unsafe managed directory: $dir" >&2; exit 1;
        }
    fi
done

visudo -c
if [[ $1 == enable ]]; then
    uuid=$2
    [[ $uuid =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ ]] || { echo 'Expected a wlan0 profile UUID.' >&2; exit 2; }
    for bin in /usr/bin/{python3,nmcli,getent,ping,curl,sudo,systemctl}; do
        [[ -x $bin ]] || { echo "Required executable not found: $bin" >&2; exit 1; }
    done
    if [[ -e $LEGACY || -L $LEGACY ]]; then
        [[ ! -L $LEGACY && -f $LEGACY && ! -e $BACKUP && ! -L $BACKUP ]] &&
            cmp -s -- "$LEGACY" "$ROOT/deploy/kadius-local-restart.sudoers" || {
                echo 'Legacy restart policy differs or is already backed up; review it manually.' >&2; exit 1;
            }
    fi
    visudo -cf "$ROOT/deploy/daytone-local-recovery.sudoers"
    install -d -o root -g root -m 0700 "$CONFIG"
    install -d -o root -g root -m 0755 "$LIB"
    stage=$(mktemp -d -- "$CONFIG/setup.XXXXXXXX")
    trap 'rm -rf -- "$stage"' EXIT
    install -o root -g root -m 0755 "$ROOT/deploy/daytone-local-recovery.py" "$stage/recovery"
    "$stage/recovery" validate "$uuid"
    printf '%s\n' "$uuid" > "$stage/wlan0.uuid"
    install -o root -g root -m 0600 "$stage/wlan0.uuid" "$CONFIG/wlan0.uuid"
    for service in "${services[@]}"; do
        install -o root -g root -m 0644 "$ROOT/deploy/$service" "$UNITS/$service"
    done
    systemctl daemon-reload
    # Advertise the helper capability only after the matching units are loaded.
    helper=$(mktemp -- "$LIB/.recovery.XXXXXXXX")
    trap 'rm -rf -- "$stage"; rm -f -- "$helper"' EXIT
    install -o root -g root -m 0755 "$stage/recovery" "$helper"
    mv -T -- "$helper" "$LIB/recovery"
    if [[ -f $LEGACY ]]; then
        mv -- "$LEGACY" "$BACKUP"
    fi
    install -o root -g root -m 0440 "$ROOT/deploy/daytone-local-recovery.sudoers" "$POLICY"
    visudo -c
else
    if [[ -e $BACKUP || -L $BACKUP ]]; then
        legacy_policy_can_restore || {
            echo 'Restore and verify the stock OTA worker before restoring its legacy restart policy.' >&2
            exit 1
        }
        [[ ! -L $BACKUP && -f $BACKUP && ! -e $LEGACY && ! -L $LEGACY ]] && visudo -cf "$BACKUP" || {
            echo 'Cannot safely restore the legacy restart policy; review it manually.' >&2; exit 1;
        }
    fi
    rm -f -- "$POLICY"
    for service in "${services[@]}"; do
        rm -f -- "$UNITS/$service"
    done
    systemctl daemon-reload
    rm -f -- "$LIB/recovery" "$CONFIG/wlan0.uuid"
    if [[ -f $BACKUP ]]; then
        mv -- "$BACKUP" "$LEGACY"
    fi
    visudo -c
fi
