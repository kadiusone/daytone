# Wi-Fi Always-On Configuration

This document describes the `configure-wifi-always-on.sh` script for disabling Wi-Fi power saving on the active wireless profile. The goal is to maintain a stable Wi-Fi link when the display blanks or the system idles, without disrupting existing connections or requiring a reboot.

> **Note:** This helper is a prepared option for post-diagnosis use. It is **not a confirmed fix** for any specific hardware issue. Run it only after confirming Wi-Fi instability correlates with display blanking/idle periods and power saving is identified as the cause.

## Why This Exists

Some Wi-Fi drivers enable aggressive power saving by default. This can cause:
- Latency spikes when the radio wakes up
- Dropped packets during screensaver/blanking periods
- Intermittent MPD/Spotify Connect playback stuttering

Disabling power saving per-profile is safer than global kernel parameters because it:
- Affects only the active connection
- Persists across reboots via NetworkManager
- Requires no kernel module changes or initramfs regeneration
- Can be rolled back instantly

## Supported Backends

| Backend | Support | Method |
|---------|---------|--------|
| **NetworkManager** (active + managing device) | ✅ Full | Per-profile `802-11-wireless.powersave=2` (disable) |
| **wpa_supplicant** | ❌ Refused | Requires driver module params or `iw` (risky) |
| **systemd-networkd** | ❌ Refused | No standard per-profile power save API |
| **iwd** | ❌ Refused | No standard per-profile power save API |
| **Static `/etc/network/interfaces`** | ❌ Refused | No standard power save control |

The script **refuses to apply** changes on unsupported backends and prints a clear diagnosis.

## Usage

```bash
# Dry-run (default) — show what would be done, no root needed
scripts/configure-wifi-always-on.sh --dry-run
# or just
scripts/configure-wifi-always-on.sh

# Apply changes (requires root)
sudo scripts/configure-wifi-always-on.sh --apply

# Rollback to previous settings (requires root)
sudo scripts/configure-wifi-always-on.sh --rollback

# Verbose diagnostics
scripts/configure-wifi-always-on.sh --dry-run --verbose
```

## What the Script Does

### NetworkManager (Supported)

1. **Detects** the active wireless interface via `/sys/class/net/*/wireless` and carrier state
2. **Verifies** NetworkManager is active AND managing the device (not just installed)
3. **Finds** the active NetworkManager connection **UUID** for that interface via `nmcli`
4. **Reads** current `802-11-wireless.powersave` value
5. **Backs up** UUID + powersave value to `/var/backups/kadius/wifi-always-on/<UUID>.powersave` (root-only, mode 0600)
6. **Sets** `802-11-wireless.powersave=2` (disable power saving) on that profile
7. **Reports** that the change takes effect on next reconnection (no Wi-Fi restart)

### Unsupported Backends (Refused)

1. **Detects** backend via `systemctl is-active NetworkManager` + `nmcli` + device managed check
2. **Prints** a clear diagnosis explaining why per-profile modification isn't supported
3. **Exits** with code 1 — no changes made

## Backup & Rollback

- Backups stored in `/var/backups/kadius/wifi-always-on/` (root-only, mode 0700)
- Each backup is a single line: `UUID:previous_powersave_value`
- Rollback reads the backup and restores the **exact previous value** (0, 1, 2, or 3)
- Backup is created **only once** — subsequent runs preserve the original value
- No Wi-Fi restart during rollback either

## Safety Guarantees

| Guarantee | How |
|-----------|-----|
| **No package installs** | Uses only `nmcli`, `systemctl`, standard sysfs |
| **No Wi-Fi restart** | NM profile change applies on next reconnect; `iw`/`ip link set down` never used |
| **No SSH disruption** | Wireless link stays up; only power save policy changes |
| **Per-profile only** | Global NetworkManager config untouched; other profiles unaffected |
| **Exact rollback** | Restores the exact previous powersave value, not a default |
| **Dry-run default, no root** | Must explicitly pass `--apply` to write; dry-run works as non-root |
| **UUID-based** | Uses connection UUID (stable), not SSID/name (may contain special chars) |
| **Backup once** | First run saves original; later runs don't overwrite |

## NetworkManager Powersave Values

| Value | Meaning |
|-------|---------|
| 0 | Use global default (usually enabled) |
| 1 | Ignore / don't touch |
| 2 | **Disable power saving** (what we set) |
| 3 | Enable power saving |

This corresponds to the `wifi.powersave` property in NetworkManager (values 0-3). The per-profile `802-11-wireless.powersave` overrides the global `wifi.powersave` setting for that connection. Reference: [NetworkManager 802-11-wireless settings](https://www.networkmanager.dev/docs/api/latest/settings-802-11-wireless.html).

## Verifying the Change

After `--apply`, verify on the Pi:

```bash
# Check the profile setting
nmcli connection show <UUID> | grep 802-11-wireless.powersave

# Check active interface power save status (requires link up)
iw dev wlan0 get power_save
# Should show "Power save: off" after reconnection
```

## Troubleshooting

### "No wireless interface found"
- Check `ls /sys/class/net/` for wireless interfaces
- Ensure kernel module loaded: `lsmod | grep -E 'brcmfmac|iwlwifi|rtl8xxx'`

### "No active NetworkManager connection found"
- Run `nmcli connection show --active` to see active connections
- Ensure Wi-Fi is connected via NetworkManager (not wpa_supplicant directly)
- Check device is managed: `nmcli device status` — should show "connected" under NM

### "Backend: not NetworkManager — REFUSING"
- This means NetworkManager is not managing Wi-Fi
- Check: `systemctl status NetworkManager` and `nmcli device status`
- If using `wpa_supplicant` directly, this script cannot safely modify power save
- Manual option (not tested by this script): driver module parameter in `/etc/modprobe.d/`

### Change doesn't persist after reboot
- Ensure NetworkManager service is enabled: `systemctl is-enabled NetworkManager`
- Check the profile wasn't overridden by another tool

## Integration with Installer

This script is **not** run automatically by `install.sh`. It is a standalone diagnostic and remediation tool for confirmed power-save-related instability. Run it manually after installation if Wi-Fi stability issues are observed and correlated with display blanking/idle periods.

## Testing

Run the script in dry-run mode on a Raspberry Pi with NetworkManager:

```bash
scripts/configure-wifi-always-on.sh --dry-run --verbose
```

Expected output:
```
[HH:MM:SS] Wi-Fi Always-On Configuration Tool
[HH:MM:SS] Mode: dry-run=1 apply=0 rollback=0
[HH:MM:SS] Active wireless interface: wlan0
[HH:MM:SS] Backend: NetworkManager (active + managing device)
[HH:MM:SS] Active connection UUID: a1b2c3d4-e5f6-7890-abcd-ef1234567890
[HH:MM:SS] Current powersave value: 0
[HH:MM:SS] Creating backup (simulated)...
[HH:MM:SS] [DRY-RUN] Would save: a1b2c3d4-e5f6-7890-abcd-ef1234567890:0
[HH:MM:SS] [DRY-RUN] Would run: nmcli connection modify "a1b2c3d4-e5f6-7890-abcd-ef1234567890" 802-11-wireless.powersave 2

[HH:MM:SS] DRY-RUN complete. No changes made. No root required.
[HH:MM:SS] Run with --apply (as root) to disable Wi-Fi power saving for the active profile.
[HH:MM:SS] Run with --rollback (as root) to restore previous settings.
```

## Files

- `scripts/configure-wifi-always-on.sh` — Main script
- `docs/WIFI-ALWAYS-ON.md` — This documentation
- Backups: `/var/backups/kadius/wifi-always-on/*.powersave` (root-only, mode 0600)
- Test fixture: `tests/fixtures/wifi-always-on-test.sh`