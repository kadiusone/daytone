"""Read the private systemd credential, wait for PulseAudio, then exec Soloist.

The official daemon accepts its API key as an argument. Never print argv or use
systemctl status / ps args for this process in diagnostics shared outside Pi.
"""
import json
import os
import time
from pathlib import Path


def main():
    directory = Path(os.environ["CREDENTIALS_DIRECTORY"])
    key = (directory / "spotify-key").read_text().strip()
    if not key or len(key) > 8192 or "\n" in key:
        raise SystemExit("Invalid Soloist credential; set it again locally")
    cfg = json.loads(Path("/etc/kadius/clock.json").read_text())
    for _ in range(100):
        if Path("/run/kadius-soloist/pulse.sock").exists():
            break
        time.sleep(0.1)
    else:
        raise SystemExit("Private PulseAudio socket unavailable")
    os.execv("/usr/local/bin/soloist", ["soloist", "--device-name", cfg["spotify_device_name"],
             "--api-key", key, "--data-dir", "/var/lib/kadius-soloist",
             "--cache-dir", "/var/cache/kadius-soloist", "--cache-size", "100",
             "--initial-volume", "40", "--ws", "127.0.0.1:9090"])


if __name__ == "__main__":
    main()
