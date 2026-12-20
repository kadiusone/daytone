# Daytone

Daytone turns a **Raspberry Pi 3B+ and an 800 × 480 touchscreen** into a standalone music clock. It plays internet radio and receives Spotify Connect streams, shows the time and weather, and dims the screen at night. A separate web panel lets you manage stations and device settings from a browser on the same network.

![Daytone touchscreen preview](docs/preview.png)

## What it does

- Play radio streams through MPD. Reorder and favorite stations on the touchscreen or in the web panel. Use the panel to manage the list or find new stations through Radio Browser.
- Pick Daytone in the Spotify app with Spotify Connect. The Soloist integration supplies artwork, playback controls, and track position when available.
- Set display brightness, a night schedule, and an idle screensaver. The first tap wakes the screen without triggering a control.
- Use the web panel in English or Polish. Select **PL** or **EN** on the sign-in screen or in the header. The choice is stored in that browser. A fresh browser starts in Polish. The Raspberry Pi touchscreen currently uses Polish.

## Hardware and testing

Daytone was deployed on a Raspberry Pi 3 Model B+ with 1 GB of RAM, an 800 × 480 DSI touchscreen, and powered speakers connected to the 3.5 mm output. The tested system was 32-bit Raspberry Pi OS Lite (Debian 13 Trixie, armhf). The base installer accepts armhf and arm64 on the Pi 3B+. The signed in-panel updater targets 32-bit ARMv7. Other boards and display combinations need their own validation. See [verification and limitations](docs/VERIFICATION.md).

## Why these technologies

| Technology | Role |
| --- | --- |
| Python, Pygame, and Pillow | Draw the touchscreen and resize cover art. Pygame can render to memory and write through the Linux framebuffer, so the Pi can run Raspberry Pi OS Lite without a desktop. The framebuffer path also worked around a blank display seen with SDL KMSDRM on the target Pi. |
| MPD and ALSA | MPD handles radio streams and metadata. Both radio and Spotify use the same ALSA output, with one player owning it at a time. |
| Spotify Soloist | Provides Spotify Connect playback and local controls. Daytone keeps the control interface on loopback. The legacy Raspotify backend uses a separate optional Spotify Web API integration. |
| aiohttp, HTML, CSS, and JavaScript | Run a small LAN panel as a separate service. Restarting the panel leaves the touchscreen and playback services running. |
| systemd | Starts the app and audio services at boot and manages restarts. |
| Open-Meteo and Radio Browser | Provide weather and station discovery. Daytone uses their public endpoints in its default configuration. |

## Try the desktop demo

Use Python 3.9 or later. The demo uses sample data and works without a Pi, Spotify account, or radio server.

```sh
git clone https://github.com/kadiusone/daytone.git
cd daytone
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m kadius_clock.app --config config/clock.json --demo --windowed
```

## Install on a Raspberry Pi

Use a dedicated Pi. The installer configures MPD and the Spotify receiver, takes over the first virtual console, and starts the touchscreen at boot. Keep SSH available for administration.

1. Use Raspberry Pi Imager to install **Raspberry Pi OS Lite (32-bit)**. Set up Wi-Fi, an administrator, and SSH. Connect the display, touch input, and powered speakers. Keep the `vc4-kms-v3d` overlay enabled. For the analog output, check that `dtparam=audio=on` is present in `/boot/firmware/config.txt`, and use `aplay -l` to verify the ALSA card.
2. On the Pi, clone the repository and check out the intended release tag. Replace `<release-tag>` with a tag from [GitHub Releases](https://github.com/kadiusone/daytone/releases). For a development install, use a known commit.

   ```sh
   git clone https://github.com/kadiusone/daytone.git
   cd daytone
   git switch --detach <release-tag>
   ```
3. Preview the install, then run it with the recommended Soloist backend.

   ```sh
   bash scripts/install.sh --dry-run --soloist
   sudo bash scripts/install.sh --soloist
   sudo python3 scripts/set-soloist-key.py
   sudo reboot
   ```

   Enter your own Spotify Soloist key at the local prompt. A Spotify Premium account is used for playback. On the same network, open Spotify, choose **Connect to a device**, and select **Daytone**. Soloist is downloaded from Spotify. Obtain the key and check compatibility in the [Spotify Soloist documentation](https://developer.spotify.com/documentation/soloist).

4. Set your time zone, weather location, and initial stations in `/etc/kadius/clock.json`. Set display and touch device paths in `/etc/kadius/display.env` if the defaults do not match your hardware. Restart the clock after changing these files.

   ```sh
   sudo systemctl restart kadius-clock
   sudo systemctl is-active kadius-clock mpd
   ```

5. Install the optional LAN panel, set its password at the prompt, then open the URL printed by the installer from another device on the same network.

   ```sh
   sudo bash scripts/install-web.sh
   sudo systemctl is-active kadius-web
   ```

See [LAN panel setup](docs/WEB-ACCESS.md) for the access settings and [screensaver and display settings](docs/SCREENSAVER.md) for configuring the backlight and touch devices.

To control Daytone from Home Assistant, follow the [Home Assistant integration guide](docs/HOME-ASSISTANT.md).

### Update or restore

Use **Device → App updates** with a signed `.daytone` package after the one-time OTA setup. The package updates application files and retains local station and settings data. The panel offers restoration of the previous saved release. Follow the [OTA setup, signing, and recovery guide](docs/OTA.md).

For installs without OTA, back up your configuration and data before rerunning the base and web installers from the intended tag. Installer backups live in `/var/backups/kadius/`. The [verification guide](docs/VERIFICATION.md) lists checks to perform after a release or a restore.

### Restart Daytone locally

On the touchscreen, open **Display → Service → Restart Daytone** (**Ekran → Serwis → Uruchom ponownie Daytone**) and confirm. This requests a display restart without rebooting the Pi. If the optional web panel is installed, Daytone also requests its restart; the display does not depend on the panel starting. Restart acknowledgement does not verify web access. In 1.8.15, **Restart Daytone** and **Reconnect Wi-Fi** require the [separate host setup](docs/LOCAL-RECOVERY.md) and cannot run during an OTA operation.

If touch is frozen, attach a USB keyboard, switch to the second console with **Ctrl+Alt+F2** and sign in as the Pi administrator. Restart just the display first:

```sh
sudo systemctl restart kadius-clock.service
```

Switch back to the display with **Ctrl+Alt+F1**. If the optional panel is installed, run `sudo systemctl restart kadius-web.service` separately, after its network address is available. If either unit fails, inspect `sudo journalctl -b -u kadius-clock.service` or `sudo journalctl -b -u kadius-web.service`. If systemd reports `start-limit-hit`, wait for the start-limit interval to pass and retry; after resolving the cause, an administrator can also clear the limit for the affected unit only (e.g. `sudo systemctl reset-failed kadius-clock.service`) and retry. Do not restart during an OTA transition; see the [OTA recovery guide](docs/OTA.md#recover-through-ssh) if an update was interrupted.

### Configuration notes

- The default audio card is `Headphones`. Use `--alsa-card CARD_ID` with the installer if your analog card reports a different ID.
- Use a direct HTTP(S) stream URL for manual radio entries. Station changes in the panel are stored in the runtime station list. Entries in `clock.json` seed a new installation.
- Spotify is optional for radio playback. Update Soloist separately by rerunning `sudo bash scripts/install-soloist.sh` when Spotify publishes a replacement build. The base installer also supports legacy Raspotify. Device controls and playback capabilities depend on the backend and Spotify account. [Raspotify documentation](https://github.com/dtcooper/raspotify)
- The CLI uses the `daytone` package and commands. Service names and on-device paths retain the `kadius` prefix for compatibility.

## Tests

### Quick local check for developers

From the repository root, run the installer in dry-run mode:

```sh
bash scripts/install.sh --dry-run --soloist
```

This prints the installation plan without changing the system. It needs Bash,
but no Raspberry Pi, `sudo`, or Python environment. It does not run the unit tests.

### Test suite

```sh
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  .venv/bin/python -m unittest discover -s tests -v
node tests/station_reorder_web.cjs
```

See the [changelog](CHANGELOG.md) for release changes and the [MIT license](LICENSE) for the application source. Music services and broadcast streams have their own terms. Weather data is from [Open-Meteo](https://open-meteo.com/en/docs) and station search is provided by [Radio Browser](https://www.radio-browser.info/).
