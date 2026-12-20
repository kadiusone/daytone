# Changelog

## 1.8.15 — 2026-12-20

- Add manual `wlan0` recovery and local outage diagnostics on Raspberry Pi.
- Coordinate touchscreen recovery actions with the host OTA updater. Existing installations require the separate host migration before enabling these actions.

## 1.8.14 — 2026-12-18

- Restart Daytone from **Display → Service** on the touchscreen without rebooting the Raspberry Pi. The optional web panel is restarted separately.
- Document local console recovery and the [one-time restart permission for existing OTA installations](docs/OTA.md#enable-the-local-restart-control-on-an-existing-ota-installation).
- Add a light blue touchscreen theme.

## 1.8.13 — 2026-12-16

- Harden player and station artwork downloads with public HTTPS checks, a shared deadline, and response size limits. Track player artwork retries per URL.
- Report the running Daytone version in player status.
- Fix the station reorder test harness to provide the browser's `Blob` global.

## 1.8.12 — 2026-12-13

- Choose no transition or crossfade for slideshow photos from the touchscreen or web panel.
- Set the crossfade duration in the web panel, from 0.1 to 5 seconds. The default remains 0.6 seconds.

## 1.8.11 — 2026-12-12

- Make photo slideshow crossfades smoother by rendering more frequently during the transition.

## 1.8.10 — 2026-12-12

- Add a soft crossfade between photo slideshow images while preserving the configured interval and image framing.

## 1.8.9 — 2026-12-11

- Check the official Daytone GitHub repository for stable updates when the web service starts and every six hours.
- Download and install an available update from **Device → App updates** after confirming in the web panel. The existing updater verifies the package signature.
- Show available updates next to the installed version under **More options** on the touchscreen.

## 1.8.8 — 2026-12-10

- Add red, purple, and gold touchscreen themes. Preview them on the device or select them from the LAN panel.

## 1.8.7 — 2026-12-05

- Select and upload multiple photos in the LAN panel, with progress and a retry path for files that could not be added.
- Shuffle the screensaver album at the start of the slideshow and after each round. Each photo appears once per round, with no immediate repeat between rounds when the album has at least two photos.

## 1.8.6 — 2026-12-04

- Add a full-screen photo album that works offline after upload through the LAN panel.
- Show the current radio or Spotify track on a translucent strip at the bottom of the photo.
- Choose a 15, 30, or 60 second interval. Keep the whole photo on a blurred background or center-crop it to fill the display.
- Preserve night brightness, display protection, and tap-to-wake in photo mode.

## 1.8.5 — 2026-12-03

- Add a Home Assistant media player for Daytone with station selection, playback controls, and status.
- Show Spotify Connect track details, artwork, and playback progress in Home Assistant when available.
- Add [installation and automation instructions](docs/HOME-ASSISTANT.md) for the optional integration.

## 1.8.4 — 2026-12-01

- Add dark, amber, blue, and light themes for the touchscreen. Preview a theme on the device or save it from the web panel.
- Keep the screensaver appearance and brightness independent of the selected theme.

## 1.8.3 — 2026-11-30

- Group touchscreen settings in the web panel and place their save and reload controls inside the same card.
- Reloading touchscreen settings preserves unsaved edits to the player language and clock appearance.
- Improve spacing between fields and actions in the player language, clock appearance, panel access, and update forms.

## 1.8.2 — 2026-11-30

- Switch the touchscreen player between Polish and English under **More → Player language** or in the web panel under **Display and night → Player language**.
- Both controls save the same setting on the Pi. The web panel retains its own per-browser language preference.

## 1.8.1 — 2026-11-30

- Find the web panel's current LAN address and port under **More → Web panel** on the touchscreen, in both Radio and Spotify modes.
- Show when the web panel is unavailable on the local network.

## 1.8.0

- Added a Polish and English language switch to the LAN web panel, including the sign-in screen, settings, device status, and update messages. The choice is saved per browser.
- Rewrote the project overview, setup instructions, and release documentation in English.
- Fixed the web installer’s password setup to include the station directory module.

## 1.7.10 — 2026-11-29

- Added Radio Browser search to the web panel. Search by station name, filter by country, and review the result before saving it to your list.

## 1.7.9 — 2026-11-28

- Completed and tested the touchscreen redesign on Raspberry Pi. The redesign includes station favorites and swipe navigation, a larger full-screen player, display settings with previews, and selectable screensaver clock styles.

## 1.7.4 — 2026-11-28

- Tap the Spotify timeline on the dashboard or full-screen player to seek. The position marker shows progress through the track.
- Seeking uses Soloist or the Spotify Web API. Daytone verifies that seeking is allowed and that the track and device still match before sending the command.

## 1.7.3 — 2026-11-28

- The full-screen player has 328 × 328 px artwork, a larger title, and a background matched to the cover. The title and artist each use up to two lines.

## 1.7.2 — 2026-11-28

- Play/Pause matches the size of Previous and Next. Changing volume keeps the player layout stable.
- The Radio button opens the station list. Spotify keeps playing until you select a station.

## 1.7.1 — 2026-11-27

- Spotify shows playback progress and available actions based on the current device state.

## 1.7.0 — 2026-11-27

- Updated the dashboard, typography, player controls, and error and retry messages.
