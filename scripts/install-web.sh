#!/bin/bash
# First LAN HTTP setup; password entry stays on the local terminal.
set -euo pipefail
[[ ! -f /opt/daytone/state.json ]] || {
 echo 'OTA jest aktywne. Aktualizuj aplikację podpisaną paczką w panelu.' >&2; exit 1;
}
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
((EUID == 0)) || { echo 'Uruchom przez sudo.'; exit 1; }
id kadius >/dev/null
[[ -d /opt/kadius/kadius_clock && -f /etc/kadius/clock.json ]] || { echo 'Najpierw zainstaluj zegar.'; exit 1; }
prepare_password_setup() {
 # The administrator's home can be 0700. Never relax it for the service user.
 SETUP_ROOT=$(mktemp -d /var/tmp/kadius-web-setup.XXXXXX)
 trap 'rm -rf -- "$SETUP_ROOT"' EXIT
 chmod 0755 "$SETUP_ROOT"
 install -d -m 0755 "$SETUP_ROOT/kadius_clock"
 for file in __init__.py core.py net.py palettes.py preferences.py radio_catalog.py stations.py ota_client.py web_access.py playback_api.py web.py; do
  install -o root -g root -m 0644 "$ROOT/kadius_clock/$file" "$SETUP_ROOT/kadius_clock/$file"
 done
 (
  cd "$SETUP_ROOT"
  sudo -u kadius env PYTHONPATH="$SETUP_ROOT" /usr/bin/python3 -c \
   'from kadius_clock.web import password_record; print("Moduł ustawienia hasła dostępny dla użytkownika kadius.")'
 )
}
if [[ "${1:-}" == "--check-setup" ]]; then
 prepare_password_setup
 exit 0
fi
IP=$(hostname -I | awk '{print $1}')
python3 - "$IP" <<'PY'
import ipaddress,sys
ip=ipaddress.ip_address(sys.argv[1])
assert ip.version==4 and ip.is_private and not ip.is_loopback, 'Wymagany adres IPv4 sieci lokalnej'
PY
apt-get update
apt-get install -y --no-install-recommends python3-aiohttp openssl
echo "Sprawdzanie testów przed podmianą kodu..."
PYTHONPATH="$ROOT" /usr/bin/python3 -m unittest discover -s "$ROOT/tests" -q
install -d -o kadius -g kadius -m 0700 /var/lib/kadius/web
if [[ ! -f /var/lib/kadius/web-auth.json && ! -f /var/lib/kadius/web-access.json ]]; then
 prepare_password_setup
 echo 'Ustaw własne hasło panelu. Nie będzie wyświetlane ani zapisywane w historii.'
 (
  cd "$SETUP_ROOT"
  sudo -u kadius env PYTHONPATH="$SETUP_ROOT" /usr/bin/python3 -m kadius_clock.web --set-password
 )
 rm -rf -- "$SETUP_ROOT"
 trap - EXIT
fi
BACKUP="/var/backups/kadius/web-$(date -u +%Y%m%dT%H%M%S)-$$"
install -d -m 0700 "$BACKUP"
cp -a /opt/kadius/kadius_clock "$BACKUP/"
for file in /etc/kadius/web.env /etc/systemd/system/kadius-web.service; do
 if [[ -e "$file" ]]; then cp -p "$file" "$BACKUP/$(basename "$file")"; fi
done
python3 -m py_compile "$ROOT/kadius_clock/web.py" "$ROOT/kadius_clock/preferences.py"
for file in app.py player.py net.py palettes.py radio_catalog.py stations.py preferences.py station_art.py wifi.py touchscreen_copy.py ota_client.py web_access.py playback_api.py web.py; do
 install -o root -g root -m 0644 "$ROOT/kadius_clock/$file" "/opt/kadius/kadius_clock/$file.new"
done
install -d -m 0755 /opt/kadius/kadius_clock/web_assets
for file in index.html app.js app.css; do
 install -o root -g root -m 0644 "$ROOT/kadius_clock/web_assets/$file" "/opt/kadius/kadius_clock/web_assets/$file"
done
for file in app.py player.py net.py palettes.py radio_catalog.py stations.py preferences.py station_art.py wifi.py touchscreen_copy.py ota_client.py web_access.py playback_api.py web.py; do mv "/opt/kadius/kadius_clock/$file.new" "/opt/kadius/kadius_clock/$file"; done
# Bind only to the Pi LAN interface; Host validation also allows its local DNS name.
printf 'KADIUS_WEB_BIND=%s\nKADIUS_WEB_IP_HOST=%s:8080\nKADIUS_WEB_PORT=8080\n' "$IP" "$IP" > /etc/kadius/web.env
chmod 0644 /etc/kadius/web.env
install -m 0644 "$ROOT/deploy/kadius-web.service" /etc/systemd/system/kadius-web.service
systemctl daemon-reload
if ! systemctl restart kadius-clock; then
 cp -a "$BACKUP/kadius_clock/." /opt/kadius/kadius_clock/
 systemctl restart kadius-clock
 echo "Interfejs przywrócony. Kopia: $BACKUP"; exit 1
fi
systemctl enable kadius-web
if ! systemctl restart kadius-web; then
 echo "Panel nie wystartował. Zegar pozostaje dostępny. Kopia: $BACKUP"; exit 1
fi
systemctl is-active --quiet kadius-clock
systemctl is-active --quiet kadius-web
echo "Panel: http://$IP:8080"
echo "Kopia poprzedniego kodu: $BACKUP"
