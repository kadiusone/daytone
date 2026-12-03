#!/usr/bin/env bash
# Apply the Daytone branding to an existing installation without reinstalling it.
set -euo pipefail
[[ ! -f /opt/daytone/state.json ]] || {
 echo 'OTA jest aktywne. Aktualizuj aplikację podpisaną paczką w panelu.' >&2; exit 1;
}
[[ $EUID == 0 ]] || { echo 'Uruchom ten skrypt przez sudo.' >&2; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
sha256sum --check SHA256SUMS >/dev/null
[[ -d /opt/kadius/kadius_clock && -f /etc/kadius/clock.json ]]
BACKUP="/var/backups/kadius/daytone-$(date -u +%Y%m%dT%H%M%SZ)-$$"
install -d -m 0700 "$BACKUP"
cp -a /opt/kadius/kadius_clock "$BACKUP/"
cp -a /etc/kadius/clock.json "$BACKUP/clock.json"
SOLOIST_ACTIVE=0
if systemctl is-active --quiet kadius-soloist; then SOLOIST_ACTIVE=1; fi
rollback() {
    trap - ERR
    echo "Aktualizacja nieudana; przywracam kopię $BACKUP" >&2
    cp -a "$BACKUP/kadius_clock/." /opt/kadius/kadius_clock/
    cp -a "$BACKUP/clock.json" /etc/kadius/clock.json
    if [[ $SOLOIST_ACTIVE == 1 ]]; then systemctl restart kadius-soloist || true; fi
    systemctl restart kadius-clock kadius-web || true
    exit 1
}
trap rollback ERR
for file in __init__.py app.py net.py player.py soloist.py spotify.py stations.py preferences.py station_art.py wifi.py touchscreen_copy.py ota_client.py playback_api.py; do
    install -o root -g root -m 0644 "kadius_clock/$file" "/opt/kadius/kadius_clock/$file.new"
    mv "/opt/kadius/kadius_clock/$file.new" "/opt/kadius/kadius_clock/$file"
done
for file in index.html app.js; do
    install -o root -g root -m 0644 "kadius_clock/web_assets/$file" "/opt/kadius/kadius_clock/web_assets/$file.new"
    mv "/opt/kadius/kadius_clock/web_assets/$file.new" "/opt/kadius/kadius_clock/web_assets/$file"
done
python3 - <<'PY'
import json, os
from pathlib import Path
path = Path('/etc/kadius/clock.json')
metadata = path.stat()
config = json.loads(path.read_text())
config['spotify_device_name'] = 'Daytone'
new = path.with_name('clock.json.daytone-new')
with new.open('x') as output:
    os.chmod(new, metadata.st_mode & 0o777)
    os.chown(new, metadata.st_uid, metadata.st_gid)
    json.dump(config, output, ensure_ascii=False, indent=2)
    output.write('\n')
os.replace(new, path)
PY
if [[ $SOLOIST_ACTIVE == 1 ]]; then systemctl restart kadius-soloist; fi
systemctl restart kadius-clock kadius-web
sleep 3
systemctl is-active --quiet kadius-clock
systemctl is-active --quiet kadius-web
if [[ $SOLOIST_ACTIVE == 1 ]]; then systemctl is-active --quiet kadius-soloist; fi
trap - ERR
printf 'Daytone wdrożony. Kopia: %s\n' "$BACKUP"
