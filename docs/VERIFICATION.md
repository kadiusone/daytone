# Verification

## Hardware baseline

Daytone was deployed on a Raspberry Pi 3 Model B+ with 1 GB of RAM, 32-bit Raspberry Pi OS Lite (Debian 13 Trixie, armhf), and a DSI touchscreen at 800 × 480. The framebuffer used RGB565. Audio used the Pi's 3.5 mm analog output. The initial deployment used Python 3.13.5, Pygame 2.6.1, and SDL 2.32.4 from the operating system.

The device was used to verify the display, touch, internet radio, and Spotify playback through Soloist, including artwork and local controls. The touchscreen redesign was accepted on 1.7.9. The next deployment, 1.7.10, tested the Radio Browser search, station data retention, service availability, and the expected installed application files. Spotify playback was checked in earlier device sessions and was outside that particular deployment check.

The 1.7.10 source was reconstructed and compared byte for byte with the signed deployment for all 23 release runtime files. The manifest was reproduced from a clean clone. The baseline passed 234 Python tests, the JavaScript station-order test, the installer dry run, and a headless 800 × 480 demo. These results describe the baseline. Check candidate results separately.

## Daytone 1.8.0 release verification

The 1.8.0 release candidate completed a signed OTA installation and rollback on the target Raspberry Pi 3B+. The display and web service passed the updater's readiness checks. The panel served both language options, Radio Browser returned search results, and saved stations, display preferences, and access settings survived the update and rollback. The device returned to 1.7.10 with 1.7.9 available as its previous release.

The initial-install procedure remains in the README. A clean installation on spare media, hands-on touch checks, and an audio playback check on the candidate are still unverified.

## Release checklist

From the intended tag or candidate commit, record the commit, Pi model, OS and architecture, display, and audio backend. Run the automated checks in the README, then validate on the device:

- Install from the documented steps on a clean OS or spare media. Check cold boot, service startup, display, all touch corners, audio device, and login.
- Play a radio station, change stations, and check the stop and volume controls. Use the catalog to search and add a station without interrupting playback.
- Choose Daytone in Spotify on the same network. Check artwork, playback controls, seek availability, and switching between Spotify and radio.
- Change the panel language before and after login. Check labels, a validation error, live status, and persistence after reloading. Confirm station names and song metadata keep their original text.
- Verify night mode, idle behavior, physical lighting, and waking the display by touch.
- On the Pi 3B+ with the 800 × 480 framebuffer, set the photo interval to 15 seconds and load at least three photos with different aspect ratios. For each touchscreen option (**None** and **Crossfade**), watch a full round and the next transition with shuffle off and with shuffle on. Check for an immediate change with **None**, a smooth fade without black frames or edges with **Crossfade**, and unchanged framing, cadence, and no visible stutter in either mode. Restart and confirm the last selected option persists. Record the candidate commit and hardware result separately from the automated tests.
- Update an existing installation with a signed candidate package. Confirm the expected release is active and existing stations and settings are preserved. Restore the previous saved release and verify the display and panel after restart.

Useful commands on a Pi:

```sh
sudo bash scripts/doctor.sh
systemctl is-active kadius-clock kadius-web mpd
systemctl show kadius-soloist -p ActiveState -p Result
sudo journalctl -b -u kadius-clock -u kadius-web -u mpd -u daytone-ota
```

Check logs locally before sharing them. Spotify process arguments and service logs may carry private credentials or account data.
