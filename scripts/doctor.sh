#!/bin/bash
set -u
failed=0
check() {
    echo "--- $*"
    "$@" || failed=1
}
check systemctl show kadius-clock.service mpd.service -p ActiveState -p SubState -p Result -p MainPID
if python3 -c 'import json; c=json.load(open("/etc/kadius/clock.json")); raise SystemExit(0 if c.get("spotify_backend") == "soloist" else 1)'; then
    # Do not print status/argv: the official daemon takes its private key in argv.
    check systemctl show kadius-soloist.service kadius-pulse.service -p ActiveState -p SubState -p Result -p MainPID
    check /usr/local/bin/soloist ctl --ws 127.0.0.1:9090 status
else
    check systemctl show raspotify.service -p ActiveState -p SubState -p Result -p MainPID
fi
check aplay -l
check amixer -c Headphones sget PCM
check free -h
check timedatectl status
check sudo -u kadius sudo -n -l
check env PYTHONPATH=/opt/kadius python3 -c '
from kadius_clock.core import load_config
from kadius_clock.mpd import MPD
cfg = load_config("/etc/kadius/clock.json")
status, song = MPD(cfg["mpd_host"], cfg["mpd_port"]).status()
print("MPD state:", status.get("state"), "error:", status.get("error", "none"))
print("Config valid; Spotify OAuth configured:", bool(cfg["spotify_client_id"]))
'
echo "The Spotify service is intentionally inactive in RADIO / STOP mode. Review that status in context."
echo "Inspect logs locally; do not publish credentials or full Soloist process arguments."
exit "$failed"
