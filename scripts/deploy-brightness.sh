#!/usr/bin/env bash
# Scoped update for the verified DSI backlight; preserves player credentials and data.
set -euo pipefail
[[ ! -f /opt/daytone/state.json ]] || {
 echo 'OTA jest aktywne. Aktualizuj aplikację podpisaną paczką w panelu.' >&2; exit 1;
}
[[ $EUID == 0 ]] || { echo 'Uruchom przez sudo.' >&2; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
sha256sum --check SHA256SUMS >/dev/null
LIGHT=/sys/class/backlight/10-0045/brightness
RULE=/etc/udev/rules.d/99-kadius-backlight.rules
[[ -w $LIGHT && -f /etc/kadius/clock.json && -d /opt/kadius/kadius_clock ]]
BACKUP="/var/backups/kadius/brightness-$(date -u +%Y%m%dT%H%M%SZ)-$$"
install -d -m 0700 "$BACKUP"
cp -a /opt/kadius/kadius_clock "$BACKUP/"
cp -a /etc/kadius/clock.json "$BACKUP/clock.json"
if [[ -e $RULE ]]; then cp -a "$RULE" "$BACKUP/backlight.rules"; fi
cat "$LIGHT" > "$BACKUP/brightness"
stat -c '%a %g' "$LIGHT" > "$BACKUP/permissions"
WEB_ACTIVE=0
if systemctl is-active --quiet kadius-web; then WEB_ACTIVE=1; fi
rollback() {
    trap - ERR
    systemctl stop kadius-clock || true
    cp -a "$BACKUP/kadius_clock/." /opt/kadius/kadius_clock/
    cp -a "$BACKUP/clock.json" /etc/kadius/clock.json
    if [[ -e $BACKUP/backlight.rules ]]; then cp -a "$BACKUP/backlight.rules" "$RULE"; else rm -f "$RULE"; fi
    udevadm control --reload-rules || true
    read -r mode group < "$BACKUP/permissions"
    chgrp "$group" "$LIGHT" || true
    chmod "$mode" "$LIGHT" || true
    cat "$BACKUP/brightness" > "$LIGHT" || true
    systemctl restart kadius-clock || true
    if [[ $WEB_ACTIVE == 1 ]]; then systemctl restart kadius-web || true; fi
    echo "Aktualizacja nieudana; przywrócono kopię $BACKUP" >&2
    exit 1
}
trap rollback ERR
systemctl stop kadius-clock
if [[ $WEB_ACTIVE == 1 ]]; then systemctl stop kadius-web; fi
for file in core.py app.py player.py stations.py preferences.py station_art.py wifi.py touchscreen_copy.py ota_client.py playback_api.py; do
    install -o root -g root -m 0644 "kadius_clock/$file" "/opt/kadius/kadius_clock/$file"
done
for file in index.html app.js; do
    install -o root -g root -m 0644 "kadius_clock/web_assets/$file" "/opt/kadius/kadius_clock/web_assets/$file"
done
install -m 0644 deploy/99-kadius-backlight.rules "$RULE"
udevadm control --reload-rules
chgrp video "$LIGHT"
chmod g+w "$LIGHT"
python3 - <<'PY'
import json, os
from pathlib import Path
path = Path('/etc/kadius/clock.json')
metadata = path.stat()
config = json.loads(path.read_text())
config['backlight'] = dict(path='/sys/class/backlight/10-0045/brightness', day_percent=100, night_percent=4)
new = path.with_name('clock.json.brightness-new')
with new.open('w') as output:
    os.chmod(new, metadata.st_mode & 0o777)
    os.chown(new, metadata.st_uid, metadata.st_gid)
    json.dump(config, output, ensure_ascii=False, indent=2)
    output.write('\n')
os.replace(new, path)
PY
runuser -u kadius -- test -w "$LIGHT"
systemctl start kadius-clock
if [[ $WEB_ACTIVE == 1 ]]; then systemctl start kadius-web; fi
sleep 3
systemctl is-active --quiet kadius-clock
if [[ $WEB_ACTIVE == 1 ]]; then systemctl is-active --quiet kadius-web; fi
trap - ERR
printf 'Regulacja jasności wdrożona. Kopia: %s\n' "$BACKUP"
