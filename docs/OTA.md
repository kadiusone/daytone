# Signed application updates

Daytone applies signed application packages through the LAN web panel. The updater verifies the package before switching to a new release. Updates keep stations, preferences, login settings, Spotify credentials, and system configuration in their existing locations. OS packages, MPD, Soloist, and the privileged updater have their own installation paths.

## Enable the updater

The supplied OTA installer requires a working Daytone touchscreen and web panel, a 32-bit ARMv7 Raspberry Pi installation, OpenSSL 3, and at least 128 MiB free under `/opt`. For a first installation, obtain a signed `.daytone` package and its trusted public key from the same publisher. For self-managed installations, use your own pair as described below.

Run from a Daytone source checkout on the Pi:

```sh
sudo bash scripts/install-ota.sh /path/to/ota-public.pem /path/to/release.daytone
```

The installer makes a backup under `/var/backups/kadius/`, sets up the systemd units, and installs the first package. Run it once. Use the panel for later application updates.

## Install or restore a release

1. In the panel, open **Device → App updates**.
2. When Daytone finds a newer stable release in the official GitHub repository, choose **Download and install** and confirm the restart. Daytone checks at web service startup and every six hours, with a retry after 15 minutes if GitHub is unreachable. The Pi touchscreen shows available updates under **More options**. You can also select a local `.daytone` package of up to 16 MiB and choose **Upload and install**.
3. Once the panel returns, sign in if required and check the update status.
4. To revert a working update, choose **Restore previous release** and confirm the displayed release. Restoring the original installation from before OTA can remove the update controls from the panel.

The updater verifies the Ed25519 signature and payload hashes and checks the screen and web service after restart. It returns to the previous release if the new one fails the startup check. A systemd recovery unit restores the previous release after an interrupted transition. Hardware touch and playback should be checked separately.

### Enable the local restart control on an existing OTA installation

The legacy policy below applies to **1.8.14** only. For **1.8.15**, use the [separate recovery installer and updater migration](LOCAL-RECOVERY.md) instead.

The signed application package cannot change sudoers. If your original base installer predates the local restart control, install its separate policy once from the trusted source checkout matching the new release. Run as the Pi administrator from that checkout, when no OTA operation is running:

```sh
sudo visudo -cf deploy/kadius-local-restart.sudoers &&
  sudo install -o root -g root -m 0440 deploy/kadius-local-restart.sudoers /etc/sudoers.d/kadius-local-restart
```

Then install the signed application package through **Device → App updates** with both services reachable. Do not rerun the base or OTA installer on an installation already using OTA. The policy does not replace the existing audio rules or change the service units. If the application has already been updated, the policy takes effect immediately; a reinstall is not needed. See [the local console fallback](../README.md#restart-daytone-locally) if the touchscreen is unavailable.

## Build packages for a self-managed device

Use OpenSSL 3 and keep the private signing key outside the repository with mode 0600. Make a private backup. Only the public key goes to the Pi. A self-managed device will accept updates signed by its configured key.

```sh
key_dir="$HOME/.config/daytone"
mkdir -p "$key_dir"
chmod 700 "$key_dir"
# Run the key generation only once, using unused output paths.
(umask 077 && openssl genpkey -algorithm ED25519 -out "$key_dir/ota-private.pem")
openssl pkey -in "$key_dir/ota-private.pem" -pubout -out "$key_dir/ota-public.pem"

version=1.8.0
python3 scripts/build-release.py --version "$version" \
  --key "$key_dir/ota-private.pem" --public-key "$key_dir/ota-public.pem" \
  --output "dist/daytone-$version.daytone"
```

The builder packages paths from `kadius_clock/` that match the application runtime allowlist. Each release contains a manifest and an Ed25519 signature. Use a clean checkout of the source you intend to ship and replace the example `version` with the release you are building.

## Recover through SSH

If the panel is down, inspect `/opt/daytone/state.json` and the updater logs first. `recover` completes recovery of an interrupted transition. `rollback` deliberately restores the saved previous release. Running rollback after successful automatic recovery can switch back to the release you just left.

If the updater reports an unconfirmed operation, do not bypass the lock. See [local recovery](LOCAL-RECOVERY.md); reboot from the local console to let boot recovery run.

```sh
sudo journalctl -b -u daytone-ota -u daytone-ota-recover
sudo systemctl stop daytone-ota
sudo python3 -I /usr/local/lib/daytone-ota/ota.py recover
# Run only for an intentional restore.
# sudo python3 -I /usr/local/lib/daytone-ota/ota.py rollback
sudo systemctl start daytone-ota
```

The active release is selected by `/opt/daytone/current`. Application services continue to use `/opt/kadius/kadius_clock`. The public verification key is installed at `/etc/kadius/ota-public.pem`. Configuration and runtime data are under `/etc/kadius/` and `/var/lib/kadius/`.
