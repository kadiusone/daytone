# LAN web panel

The web panel is an optional HTTP service on your trusted local network. It manages radio stations, the touchscreen and screensaver settings, panel access, and signed application updates. Install the touchscreen application first. Then run on the Pi:

```sh
sudo bash scripts/install-web.sh
sudo systemctl is-active kadius-web
```

The installer uses the Pi's LAN IPv4 address, prints the URL, and asks for an initial password (12–128 characters) if the device has no access settings. Connect from the same network. Open the address printed by the installer, generally `http://<pi-address>:8080`. Keep the service off the public internet and use a trusted LAN for HTTP.

On the touchscreen, open **Więcej** (More) and look under **Panel WWW** to find the current LAN URL and port.

## Language and access

Choose **PL** or **EN** on the sign-in screen or in the panel header. The preference belongs to the browser, so separate browsers can use different languages. Polish is the default. To change the touchscreen language, use **Więcej → Język odtwarzacza** (More → Player language) on the Pi, or **Display and night → Player language** in the web panel. Both control the same setting on the Pi. Station names and track metadata keep their original text.

Open **Device → Panel access** to change the password or disable sign-in. Disabling the password lets devices on the LAN use all panel functions, including uploading signed packages. Existing installations keep their access policy across updates. Changing the policy invalidates prior browser sessions.

For an installed panel where the password has been lost, run the command locally on the Pi and restart the service:

```sh
sudo -u kadius env PYTHONPATH=/opt/kadius /usr/bin/python3 -m kadius_clock.web --set-password
sudo systemctl restart kadius-web
```

Use SSH or a directly attached console for administration. The web service and MPD use separate interfaces. Spotify's local control API stays on loopback. See [signed updates](OTA.md) for OTA installation and recovery.
