#!/usr/bin/env python3
"""Run locally on Pi with sudo; the key is never echoed or passed in shell history."""
import getpass
import os
import subprocess
import tempfile
from pathlib import Path


def main():
    if os.geteuid() != 0:
        raise SystemExit("Uruchom przez sudo")
    key = getpass.getpass("Klucz Spotify Soloist (wpisywanie ukryte): ").strip()
    if not 8 <= len(key) <= 8192 or "\n" in key or "\r" in key:
        raise SystemExit("Nieprawidłowy klucz")
    path = Path("/etc/kadius/soloist.key")
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        os.chmod(file.name, 0o600)
        file.write(key + "\n")
    os.replace(file.name, path)
    subprocess.run(["systemctl", "reset-failed", "kadius-soloist", "kadius-pulse"], check=True)
    subprocess.run(["systemctl", "restart", "kadius-soloist"], check=True)
    print("Klucz zapisany prywatnie. Wybierz KADIUS Music Clock w Spotify.")


if __name__ == "__main__":
    main()
