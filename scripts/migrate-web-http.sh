#!/usr/bin/env bash
# Administrator migration of transport and the fixed OTA helper. Never resets access policy.
set -euo pipefail
[[ $EUID == 0 ]] || { echo 'Uruchom przez sudo.' >&2; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
sha256sum --check SHA256SUMS >/dev/null
PACKAGE="$ROOT/daytone-1.3.0.daytone"
if [[ ! -f /opt/daytone/state.json ]]; then
 exec bash "$ROOT/scripts/install-ota.sh" "$ROOT/ota-public.pem" "$PACKAGE"
fi
[[ -L /opt/kadius/kadius_clock && -f /usr/local/lib/daytone-ota/ota.py ]]
# Verify with the key already trusted on the Pi, before replacing the helper or services.
PYTHONPATH="$ROOT" /usr/bin/python3 - "$PACKAGE" <<'PY'
import json, sys
from pathlib import Path
from kadius_clock.ota import verify_package, MAX_PACKAGE
state = json.loads(Path('/opt/daytone/state.json').read_text())
assert not state.get('pending'), 'Poprzednia aktualizacja jest w toku; zaczekaj lub odzyskaj ją najpierw.'
package = Path(sys.argv[1])
assert package.stat().st_size <= MAX_PACKAGE, 'Paczka jest zbyt duża'
verify_package(package.read_bytes(), Path('/etc/kadius/ota-public.pem'))
PY
trap 'systemctl start daytone-ota || true' ERR
systemctl stop daytone-ota
python3 - <<'PY'
import json
from pathlib import Path
assert not json.loads(Path('/opt/daytone/state.json').read_text()).get('pending'), 'Przerwana aktualizacja: uruchom odzyskanie przed migracją.'
PY
BACKUP="/var/backups/kadius/http-$(date -u +%Y%m%dT%H%M%SZ)-$$"
install -d -m 0700 "$BACKUP"
cp -p /usr/local/lib/daytone-ota/ota.py "$BACKUP/ota.py"
cp -p /etc/systemd/system/kadius-web.service "$BACKUP/kadius-web.service"
cp -p /etc/kadius/web.env "$BACKUP/web.env"
cp -p /opt/daytone/state.json "$BACKUP/state.json"
readlink /opt/daytone/current > "$BACKUP/current"
rollback() {
 trap - ERR
 systemctl stop daytone-ota kadius-clock kadius-web || true
 cp -p "$BACKUP/ota.py" /usr/local/lib/daytone-ota/ota.py
 cp -p "$BACKUP/kadius-web.service" /etc/systemd/system/kadius-web.service
 cp -p "$BACKUP/web.env" /etc/kadius/web.env
 cp -p "$BACKUP/state.json" /opt/daytone/state.json
 ln -s "$(cat "$BACKUP/current")" "/opt/daytone/current.http-restore-$$"
 mv -Tf "/opt/daytone/current.http-restore-$$" /opt/daytone/current
 systemctl daemon-reload
 systemctl restart kadius-clock kadius-web daytone-ota || true
 echo "Migracja nieudana. Przywrócono poprzednią konfigurację. Kopia: $BACKUP" >&2
 exit 1
}
trap rollback ERR
install -o root -g root -m 0644 "$ROOT/kadius_clock/ota.py" /usr/local/lib/daytone-ota/ota.py
install -o root -g root -m 0644 "$ROOT/deploy/kadius-web.service" /etc/systemd/system/kadius-web.service
python3 - <<'PY'
from pathlib import Path
path = Path('/etc/kadius/web.env')
lines = [line for line in path.read_text().splitlines() if not line.startswith('KADIUS_WEB_PORT=')]
path.write_text('\n'.join(lines + ['KADIUS_WEB_PORT=8080']) + '\n')
PY
systemctl daemon-reload
/usr/bin/python3 -I /usr/local/lib/daytone-ota/ota.py install --package "$PACKAGE"
systemctl start daytone-ota
for unit in kadius-clock kadius-web daytone-ota; do systemctl is-active --quiet "$unit"; done
trap - ERR
echo "Panel działa przez HTTP na porcie 8080. Kopia: $BACKUP"
echo 'Hasło pozostaje zgodne z dotychczasowym ustawieniem. Możesz je wyłączyć w Urządzenie → Dostęp do panelu.'
