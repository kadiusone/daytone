#!/usr/bin/env python3
"""Optional live upstream probe. No credentials, playback or system changes."""
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kadius_clock.core import load_config
from kadius_clock.net import fetch_json


def main():
    cfg = load_config(Path(__file__).resolve().parents[1] / "config/clock.json")
    failures = 0
    for station in cfg["stations"]:
        try:
            with urlopen(Request(station["url"], headers={"User-Agent": "Daytone-Network-Check/1.0"}), timeout=8) as r:
                content_type = r.headers.get("Content-Type", "")
                body = r.read(2048)
                if not body or not content_type.startswith("audio/"):
                    raise ValueError("Empty or non-audio response")
                print(json.dumps({"station": station["name"], "status": r.status,
                                  "content_type": content_type, "bytes_read": len(body)}))
        except Exception as exc:
            failures += 1
            print(json.dumps({"station": station["name"], "error": type(exc).__name__}))
    try:
        value = fetch_json("https://api.open-meteo.com/v1/forecast?latitude=50.8661&longitude=20.6286"
                           "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m&timezone=Europe%2FWarsaw")
        print(json.dumps({"weather": "Kielce", "current": value["current"]}, ensure_ascii=False))
    except Exception as exc:
        failures += 1
        print(json.dumps({"weather": "Kielce", "error": type(exc).__name__}))
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
