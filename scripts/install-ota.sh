#!/usr/bin/env bash
# One-time local administrator setup. Subsequent application releases use the panel.
set -euo pipefail
[[ $EUID == 0 ]] || { echo 'Uruchom przez sudo.' >&2; exit 1; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
KEY=${1:?Podaj plik klucza publicznego}
PACKAGE=${2:?Podaj podpisaną paczkę .daytone}
[[ -f $KEY && -f $PACKAGE && -d /opt/kadius/kadius_clock ]]
[[ ! -e /opt/daytone/state.json && ! -L /opt/kadius/kadius_clock ]] || {
 echo 'OTA jest już skonfigurowane. Użyj panelu; instalator nie nadpisze wydań.' >&2; exit 1;
}
[[ $(uname -m) == armv7l && $(getconf LONG_BIT) == 32 ]] || {
 echo 'Wymagany 32-bitowy system Raspberry Pi ARMv7.' >&2; exit 1;
}
for unit in kadius-clock kadius-web; do systemctl is-active --quiet "$unit"; done
command -v openssl >/dev/null
# Verify signature, payload, installed runtime and free space before stopping anything.
PYTHONPATH="$ROOT" /usr/bin/python3 - "$PACKAGE" "$KEY" <<'PY'
import sys, shutil
from pathlib import Path
import aiohttp, pygame, PIL
from kadius_clock.ota import verify_package, MAX_PACKAGE
package = Path(sys.argv[1])
assert package.stat().st_size <= MAX_PACKAGE, 'Paczka jest zbyt duża'
verify_package(package.read_bytes(), Path(sys.argv[2]))
assert shutil.disk_usage('/opt').free > 128 * 1024 * 1024, 'Wymagane 128 MiB wolnego miejsca'
PY
BACKUP="/var/backups/kadius/ota-$(date -u +%Y%m%dT%H%M%SZ)-$$"
install -d -m 0700 "$BACKUP"
cp -a /opt/kadius/kadius_clock "$BACKUP/"
cp -p /etc/kadius/web.env "$BACKUP/web.env"
cp -p /etc/systemd/system/kadius-web.service "$BACKUP/kadius-web.service"
for unit in kadius-clock kadius-web; do
 [[ ! -d /etc/systemd/system/$unit.service.d ]] || cp -a "/etc/systemd/system/$unit.service.d" "$BACKUP/"
done
rollback() {
 trap - ERR
 if [[ -e /opt/daytone/operation.uncertain || -L /opt/daytone/operation.uncertain ]]; then
  echo "Nie potwierdzono zakończenia operacji systemowej. Zachowano stan i kopię: $BACKUP" >&2
  echo 'Sprawdź dziennik i uruchom Pi ponownie z lokalnej konsoli przed odzyskiwaniem OTA.' >&2
  exit 1
 fi
 systemctl stop daytone-ota kadius-clock kadius-web || true
 if [[ -L /opt/kadius/kadius_clock ]]; then
  rm /opt/kadius/kadius_clock
  cp -a "$BACKUP/kadius_clock" /opt/kadius/kadius_clock
 fi
 for unit in kadius-clock kadius-web; do rm -f "/etc/systemd/system/$unit.service.d/ota.conf"; done
 cp -p "$BACKUP/web.env" /etc/kadius/web.env
 cp -p "$BACKUP/kadius-web.service" /etc/systemd/system/kadius-web.service
 systemctl disable daytone-ota daytone-ota-recover || true
 if [[ -d /opt/daytone ]]; then mv /opt/daytone "$BACKUP/daytone-failed"; fi
 systemctl daemon-reload
 systemctl restart kadius-clock kadius-web || true
 echo "Instalacja OTA nieudana. Przywrócono kod. Kopia: $BACKUP" >&2
 exit 1
}
trap rollback ERR
install -d -o root -g root -m 0755 /usr/local/lib/daytone-ota /opt/daytone
install -o root -g root -m 0644 "$ROOT/kadius_clock/ota.py" /usr/local/lib/daytone-ota/ota.py
install -o root -g root -m 0644 "$KEY" /etc/kadius/ota-public.pem
install -o root -g root -m 0644 "$ROOT/deploy/daytone-ota.service" "$ROOT/deploy/daytone-ota-recover.service" /etc/systemd/system/
install -o root -g root -m 0644 "$ROOT/deploy/kadius-web.service" /etc/systemd/system/kadius-web.service
python3 - <<'PY'
from pathlib import Path
path = Path('/etc/kadius/web.env')
lines = [line for line in path.read_text().splitlines() if not line.startswith('KADIUS_WEB_PORT=')]
path.write_text('\n'.join(lines + ['KADIUS_WEB_PORT=8080']) + '\n')
PY
systemctl stop kadius-clock kadius-web
/usr/bin/python3 -I /usr/local/lib/daytone-ota/ota.py bootstrap
for unit in kadius-clock kadius-web; do
 install -d -m 0755 "/etc/systemd/system/$unit.service.d"
 printf '[Unit]\nRequires=daytone-ota-recover.service\nAfter=daytone-ota-recover.service\n' > "/etc/systemd/system/$unit.service.d/ota.conf"
done
systemctl daemon-reload
systemctl enable daytone-ota-recover daytone-ota
systemctl start daytone-ota-recover
/usr/bin/python3 -I /usr/local/lib/daytone-ota/ota.py install --package "$PACKAGE"
systemctl start daytone-ota
for unit in kadius-clock kadius-web daytone-ota; do systemctl is-active --quiet "$unit"; done
trap - ERR
echo "OTA zainstalowane. Kopia początkowa: $BACKUP"
echo 'Otwórz panel → Urządzenie → Aktualizacje aplikacji.'
