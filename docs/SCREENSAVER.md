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
- The idle display shows the clock when nothing is playing, and artwork during playback. The first tap restores the controls without triggering the underlying action.
- Display protection can shift the image and turn off the screen while playback is idle. Music keeps playing during screen changes. Image shifting reduces the risk of image retention.
- Under **Screensaver clock**, choose Classic, Large, With weather, or Retro LED. Night mode can use an amber clock. Use the live controls on your display to check that brightness and wake behavior suit the panel.
