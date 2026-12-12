# Touchscreen and screensaver

Daytone renders to an 800 × 480 canvas. The Pi profile uses Pygame with the SDL dummy driver for rendering, the Linux framebuffer for output, and evdev for touch. This path worked on the tested DSI screen when SDL KMSDRM produced a black display.

## Match the hardware

The installer seeds `/etc/kadius/display.env` from `deploy/display.env`. The default is the framebuffer on `/dev/fb0` with touch input on `/dev/input/event0`. Use `/proc/bus/input/devices` to verify the actual touch input path. If the device order changes, use a stable input symlink where available. Set `KADIUS_DISPLAY=sdl` only when using the optional SDL display backend. Keep the console available to the clock service.

Set `backlight.path` in `/etc/kadius/clock.json` to the `brightness` file under your display's `/sys/class/backlight/` entry. The clock service needs access to that file. The installer supplies an optional udev rule for drivers that expose backlight control through sysfs. Panels without such a driver need the vendor's brightness controls.

```sh
ls /sys/class/backlight
sudo systemctl restart kadius-clock
```

## Adjust the screensaver

- **Display and night** in the web panel contains the same brightness, schedule, and screen protection settings available on the device. Day and night levels are separate.
- In **Clock or artwork** mode, the idle display shows the clock and switches to artwork during playback. The first tap restores the controls without triggering the underlying action.
- Display protection can shift the image and turn off the screen while playback is idle. Music keeps playing during screen changes. Image shifting reduces the risk of image retention.
- Under **Screensaver clock**, choose Classic, Large, With weather, or Retro LED. Night mode can use an amber clock. Use the live controls on your display to check that brightness and wake behavior suit the panel.

## Use your own photos

1. Open **Display and night → Screensaver album** in the LAN panel. Select one or more JPEG or PNG files up to 8 MiB and 16 megapixels each. The album holds up to 50 photos.
2. Choose **Fill the screen** to crop from the center, or **Keep the whole photo** to fill the remaining space with a blurred copy.
3. Under **Touchscreen settings**, enable the screensaver, choose **Photos** as the screensaver view, and save. Choose a 15, 30, or 60 second photo interval. You can also select the view and interval under **Display → General** on the touchscreen.

On the touchscreen, under **Display → General → Photo transition**, choose **None** for an immediate photo change or **Crossfade** (the default) for a short blend. Neither option extends the selected interval. Turn on **Shuffle photos** to show every photo once per round in a fresh order. Daytone reshuffles when the slideshow starts and at the end of each round. With two or more photos, the same photo cannot appear twice in a row at a reshuffle.

The photos stay on the Pi and the slideshow works offline. During playback, the current title, artist, and source appear on a translucent strip at the bottom. When the album is empty, the normal clock or artwork view appears.
