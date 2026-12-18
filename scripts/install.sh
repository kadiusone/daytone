#!/bin/bash
# Dedicated Raspberry Pi OS Lite appliance. Run from the repository root.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
ALSA_CARD=Headphones
DEB=""
DRY_RUN=0
USE_SOLOIST=0
while (($#)); do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        --soloist) USE_SOLOIST=1; shift ;;
        --alsa-card) ALSA_CARD=${2:?Missing ALSA card ID}; shift 2 ;;
        --raspotify-deb) DEB=${2:?Missing .deb path}; shift 2 ;;
        *) echo "Usage: sudo $0 [--dry-run] [--soloist] [--alsa-card Headphones] [--raspotify-deb /path/file.deb]"; exit 2 ;;
    esac
done
[[ "$ALSA_CARD" =~ ^[a-zA-Z0-9_]+$ ]] || { echo "Invalid ALSA card ID"; exit 2; }
if ((DRY_RUN)); then
    cat <<EOF
Install plan (no changes):
  Target: Raspberry Pi OS Lite, Debian 13/Trixie, armhf or arm64
  apt: python3, pygame, Pillow, EGL/GLES/Mesa DRI, mpd, mpc, ALSA, fonts, sudo, curl
  Raspotify: ${DEB:-official HTTPS .deb for dpkg architecture}
  ALSA named PCM kadius -> plug -> hw:CARD=$ALSA_CARD,DEV=0 (exclusive source switching)
  Back up managed files to /var/backups/kadius/<timestamp>
  Copy Python package to /opt/kadius, config to /etc/kadius
  Create kadius and raspotify system users; exact sudo rules for audio and local Daytone restart
  Bind MPD to loopback; disable mpd.socket and getty@tty1
  Enable MPD, Raspotify and KADIUS systemd units
  Preserve existing /etc/kadius/clock.json on repeat installs
  Migrate to official Soloist after base install: $USE_SOLOIST (1=yes)
EOF
    exit 0
fi
((EUID == 0)) || { echo "Run with sudo (or use --dry-run)"; exit 1; }
[[ ! -f /opt/daytone/state.json ]] || {
 echo 'OTA jest aktywne. Aktualizuj aplikację podpisaną paczką w panelu.' >&2; exit 1;
}
[[ -e /etc/os-release ]] || { echo "Raspberry Pi OS required"; exit 1; }
source /etc/os-release
[[ "${VERSION_CODENAME:-}" == trixie ]] || { echo "Use Raspberry Pi OS Lite Trixie; this installer targets Debian 13."; exit 1; }
[[ -r /proc/device-tree/model ]] && grep -aq 'Raspberry Pi 3 Model B Plus' /proc/device-tree/model || {
    echo "Installer targets Raspberry Pi 3B+; inspect/adapt it for other boards."; exit 1;
}
ARCH=$(dpkg --print-architecture)
[[ "$ARCH" == armhf || "$ARCH" == arm64 ]] || { echo "Unsupported architecture: $ARCH"; exit 1; }
[[ -z "$DEB" || -f "$DEB" ]] || { echo "Missing .deb"; exit 1; }
if [[ -f /etc/kadius/clock.json ]] && python3 -c 'import json; c=json.load(open("/etc/kadius/clock.json")); raise SystemExit(0 if c.get("spotify_backend") == "soloist" else 1)'; then
    USE_SOLOIST=1
fi
BACKUP="/var/backups/kadius/$(date -u +%Y%m%dT%H%M%S)-$$"
install -d -m 0700 "$BACKUP"
backup() {
    local file=$1
    if [[ -e "$file" ]]; then
        mkdir -p "$BACKUP$(dirname "$file")"
        cp -a "$file" "$BACKUP$file"
    fi
}
for file in /etc/mpd.conf /etc/raspotify/conf /etc/asound.conf /etc/kadius/clock.json \
    /etc/kadius/asound.conf /etc/systemd/system/kadius-clock.service \
    /etc/kadius/display.env \
    /etc/systemd/system/raspotify.service.d/kadius.conf /etc/sudoers.d/kadius-clock \
    /etc/sudoers.d/kadius-local-restart; do
    backup "$file"
done
systemctl is-enabled getty@tty1.service > "$BACKUP/getty-enabled.txt" 2>/dev/null || true
systemctl is-enabled mpd.socket > "$BACKUP/mpd-socket-enabled.txt" 2>/dev/null || true
apt-get update
apt-get install -y --no-install-recommends python3 python3-pygame python3-pil mpd mpc \
    alsa-utils fonts-dejavu-core sudo curl ca-certificates avahi-daemon \
    libegl1 libegl-mesa0 libgles2 libgl1-mesa-dri
TEMP_DIR=$(mktemp -d)
trap 'rm -rf -- "$TEMP_DIR"' EXIT
if [[ -z "$DEB" ]]; then
    DEB="$TEMP_DIR/raspotify.deb"
    curl --fail --location --proto '=https' --tlsv1.2 --connect-timeout 15 --max-time 180 \
        "https://dtcooper.github.io/raspotify/raspotify-latest_${ARCH}.deb" -o "$DEB"
fi
[[ "$(dpkg-deb -f "$DEB" Package)" == raspotify ]] || { echo "Not a Raspotify package"; exit 1; }
[[ "$(dpkg-deb -f "$DEB" Architecture)" == "$ARCH" ]] || { echo "Wrong .deb architecture"; exit 1; }
cp "$DEB" "$TEMP_DIR/package.deb"
chmod 0755 "$TEMP_DIR"
chmod 0644 "$TEMP_DIR/package.deb"
apt-get install -y "$TEMP_DIR/package.deb"
systemctl stop kadius-clock.service 2>/dev/null || true
systemctl stop mpd.service raspotify.service
# mpd.socket may otherwise expose MPD on non-loopback interfaces.
systemctl disable --now mpd.socket 2>/dev/null || true
systemctl mask mpd.socket
for group in audio video render input tty; do
    getent group "$group" >/dev/null || groupadd --system "$group"
done
id kadius >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/kadius --shell /usr/sbin/nologin kadius
id raspotify >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/raspotify --shell /usr/sbin/nologin raspotify
usermod -aG audio,video,render,input,tty kadius
usermod -aG audio raspotify
usermod -aG audio mpd
install -d -m 0755 /opt/kadius /etc/kadius /etc/raspotify /etc/systemd/system/raspotify.service.d
if [[ -d /sys/class/backlight/10-0045 ]]; then
    install -d -m 0755 /etc/udev/rules.d
    install -m 0644 "$ROOT/deploy/99-kadius-backlight.rules" /etc/udev/rules.d/99-kadius-backlight.rules
    udevadm control --reload-rules
    udevadm trigger --subsystem-match=backlight
    udevadm settle
fi
install -d -m 0700 -o kadius -g kadius /var/lib/kadius
install -d -m 0755 -o mpd -g audio /var/lib/mpd/music /var/lib/mpd/playlists
cp -r "$ROOT/kadius_clock" /opt/kadius/
chown -R root:root /opt/kadius
chmod -R go-w /opt/kadius
if [[ ! -f /etc/kadius/clock.json ]]; then
    install -m 0644 "$ROOT/config/clock.json" /etc/kadius/clock.json
fi
if [[ ! -f /etc/kadius/display.env ]]; then
    install -m 0644 "$ROOT/deploy/display.env" /etc/kadius/display.env
fi
sed "s/CARD=Headphones/CARD=$ALSA_CARD/" "$ROOT/deploy/asound.conf" > /etc/kadius/asound.conf
touch /etc/asound.conf
if ! grep -qF '</etc/kadius/asound.conf>' /etc/asound.conf; then
    printf '\n# KADIUS named PCM\n</etc/kadius/asound.conf>\n' >> /etc/asound.conf
fi
install -m 0644 "$ROOT/deploy/mpd.conf" /etc/mpd.conf
install -m 0644 "$ROOT/deploy/raspotify.conf" /etc/raspotify/conf
install -m 0644 "$ROOT/deploy/raspotify-override.conf" /etc/systemd/system/raspotify.service.d/kadius.conf
install -m 0644 "$ROOT/deploy/kadius-clock.service" /etc/systemd/system/kadius-clock.service
cat > "$TEMP_DIR/sudoers" <<'EOF'
kadius ALL=(root) NOPASSWD: /usr/bin/systemctl start raspotify.service, /usr/bin/systemctl stop raspotify.service
EOF
visudo -cf "$TEMP_DIR/sudoers"
install -m 0440 "$TEMP_DIR/sudoers" /etc/sudoers.d/kadius-clock
visudo -cf "$ROOT/deploy/kadius-local-restart.sudoers"
install -o root -g root -m 0440 "$ROOT/deploy/kadius-local-restart.sudoers" /etc/sudoers.d/kadius-local-restart
PYTHONPATH=/opt/kadius python3 -c 'from kadius_clock.core import load_config; load_config("/etc/kadius/clock.json")'
if ! aplay -l | grep -qF "[$ALSA_CARD]"; then
    echo "WARNING: ALSA card $ALSA_CARD not found. Run aplay -l, configure dtparam=audio=on and reboot."
fi
systemctl disable --now getty@tty1.service
systemctl daemon-reload
if ((USE_SOLOIST)); then
    systemctl enable --now mpd.service
    bash "$ROOT/scripts/install-soloist.sh"
else
    systemctl enable --now mpd.service raspotify.service kadius-clock.service
fi
dpkg-query -W python3-pygame python3-pil mpd raspotify > "$BACKUP/package-versions.txt"
echo "Installed. Backups: $BACKUP. Run scripts/doctor.sh, then hardware acceptance in README."
