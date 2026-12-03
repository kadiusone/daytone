# Daytone in Home Assistant

The Daytone integration adds one `media_player` per Raspberry Pi. You can play a saved station, stop playback, and adjust volume when the source supports it. When Spotify Connect is playing on Daytone, the player shows the track and artwork. If Spotify sends timing data, the progress bar shows the position and duration, and the entity exposes the estimated end time in `track_ends_at` while playing. Live radio has no duration.

## Connect a player

1. Install [Daytone 1.8.5 or later](https://github.com/kadiusone/daytone/releases) on the Pi and enable its [LAN panel](WEB-ACCESS.md). For self-managed OTA installations, follow the [signed package guide](OTA.md#build-packages-for-a-self-managed-device) to build the package with your configured key. Run both the Daytone player and panel services from that build. Use a trusted private network for HTTP. If you have configured HTTPS, use a certificate that Home Assistant trusts.
2. On the Pi, create a playback token as the Daytone service user. Copy the token from your terminal into Home Assistant.

   ```sh
   sudo -u kadius env PYTHONPATH=/opt/kadius /usr/bin/python3 -m kadius_clock.web --create-playback-token
   ```

3. Copy `custom_components/daytone` from the same Daytone source checkout into the Home Assistant configuration directory so it contains `custom_components/daytone/manifest.json`. Restart Home Assistant. The component uses Home Assistant's 2026.11 config flow API and was tested with Core 2026.11.3.
4. In Home Assistant, open **Settings → Devices & services → Add integration → Daytone**. Enter the base LAN panel URL shown on the Daytone screen, including the scheme and port. Enter the playback token.
5. Open the Daytone entity or add a Media Control card for it. In the entity controls, choosing a saved station starts it on the Pi. To see Spotify metadata, start playback in the Spotify app and select Daytone as the Connect device. Pause and resume use Spotify transport controls. If you stop the Spotify source, select Spotify on the Daytone screen to make it available for Connect again.

## Play a station from an automation

Use the station's name as it appears in the source list. This example assumes the generated entity ID is `media_player.daytone`.

```yaml
action: media_player.select_source
target:
  entity_id: media_player.daytone
data:
  source: Radio Paradise
```

To make an automation survive a station rename, use `media_player.play_media` with `media_content_type: channel` and the station's stable ID as `media_content_id`. The ID is in the station list returned by `GET /api/playback/v1/status` using the playback token.

## Replace or revoke access

Run the token creation command again to replace the token. Use **Reconfigure** on the Daytone integration in Home Assistant to enter the replacement. The registered entity keeps its identity. To revoke access, run this command on the Pi.

```sh
sudo -u kadius env PYTHONPATH=/opt/kadius /usr/bin/python3 -m kadius_clock.web --revoke-playback-token
```

To uninstall, remove Daytone under **Settings → Devices & services**, remove the copied `custom_components/daytone` directory, and restart Home Assistant. Revoke the playback token if this was the only client.
