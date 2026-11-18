#!/bin/bash
set -u
failed=0
check() {
    echo "--- $*"
    "$@" || failed=1
}
check systemctl --no-pager --full status kadius-clock.service mpd.service raspotify.service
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
echo "Raspotify is intentionally inactive in RADIO / STOP mode. Review that status in context."
echo "Logs: journalctl -b -u kadius-clock -u mpd -u raspotify (inspect locally; do not publish tokens)."
exit "$failed"
