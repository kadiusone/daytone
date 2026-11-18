#!/bin/bash
# Optional migration from Raspotify to the official Soloist client.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ "${1:-}" == --dry-run ]]; then
    echo "Install official Soloist for host architecture, private PulseAudio, local controls; disable Raspotify."
    echo "Preserve the private key and session. No credentials are generated or printed."
    exit 0
fi
((EUID == 0)) || { echo "Run with sudo"; exit 1; }
[[ -f /etc/kadius/clock.json ]] || { echo "Install the base project first"; exit 1; }
case "$(dpkg --print-architecture)" in
    armhf) SOLOIST_ARCH=arm32 ;;
    arm64) SOLOIST_ARCH=arm64 ;;
    amd64) SOLOIST_ARCH=x86_64 ;;
    *) echo "Unsupported Soloist architecture"; exit 1 ;;
esac
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT
apt-get update
apt-get install -y --no-install-recommends pulseaudio curl ca-certificates
# Only our private daemon may own the appliance's analogue output.
systemctl --global disable pulseaudio.service pulseaudio.socket
curl --fail --location --proto '=https' --connect-timeout 15 --max-time 180 \
    "https://soloist-builds.spotifycdn.com/soloist_release_${SOLOIST_ARCH}.tar.gz" -o "$WORK/soloist.tar.gz"
# Extract only the named executable, never arbitrary archive paths.
tar -xzf "$WORK/soloist.tar.gz" -C "$WORK" soloist
chmod 0755 "$WORK/soloist"
"$WORK/soloist" --version
systemctl stop kadius-clock.service raspotify.service
systemctl stop kadius-soloist.service kadius-pulse.service 2>/dev/null || true
systemctl disable raspotify.service
cp -a /etc/kadius/clock.json "$WORK/clock.json"
install -m 0600 "$WORK/clock.json" /etc/kadius/clock.json.before-soloist
if [[ -f /usr/local/bin/soloist ]]; then
    cp -a /usr/local/bin/soloist /usr/local/bin/soloist.previous
fi
install -m 0755 "$WORK/soloist" /usr/local/bin/soloist
id kadius-spotify >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/kadius-soloist --shell /usr/sbin/nologin kadius-spotify
usermod -aG audio kadius-spotify
install -d -m 0700 -o kadius-spotify -g kadius-spotify /var/lib/kadius-soloist /var/cache/kadius-soloist
cp -r "$ROOT/kadius_clock" /opt/kadius/
chown -R root:root /opt/kadius
chmod -R go-w /opt/kadius
install -m 0644 "$ROOT/deploy/pulse.pa" /etc/kadius/pulse.pa
install -m 0644 "$ROOT/deploy/kadius-pulse.service" /etc/systemd/system/kadius-pulse.service
install -m 0644 "$ROOT/deploy/kadius-soloist.service" /etc/systemd/system/kadius-soloist.service
cat > "$WORK/sudoers" <<'EOF'
kadius ALL=(root) NOPASSWD: /usr/bin/systemctl start kadius-soloist.service, /usr/bin/systemctl stop kadius-soloist.service
EOF
visudo -cf "$WORK/sudoers"
install -m 0440 "$WORK/sudoers" /etc/sudoers.d/kadius-clock
python3 - <<'PY'
import json
from pathlib import Path
path = Path('/etc/kadius/clock.json')
cfg = json.loads(path.read_text())
cfg['spotify_backend'] = 'soloist'
path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + '\n')
PY
systemctl daemon-reload
systemctl enable kadius-soloist.service
systemctl start kadius-clock.service
if [[ -s /etc/kadius/soloist.key ]]; then
    systemctl start kadius-soloist.service
else
    echo "Next, enter your key locally: sudo python3 $ROOT/scripts/set-soloist-key.py"
fi
echo "Soloist installed. Official builds expire after 90 days; rerun this script to update."
