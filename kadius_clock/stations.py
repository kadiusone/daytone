"""Versioned station storage shared by the player, CLI and future web panel."""
import argparse
import copy
import fcntl
import json
import os
import re
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from .core import atomic_json, http_url, load_config


class StationError(ValueError):
    pass


class StationConflict(StationError):
    pass


def station_record(value):
    if not isinstance(value, dict):
        raise StationError("Nieprawidłowy wpis stacji")
    result = {}
    for key, limit in (("name", 100), ("url", 2048), ("cover", 2048)):
        text = value.get(key, "")
        if not isinstance(text, str) or any(ord(c) < 32 for c in text):
            raise StationError("Nieprawidłowe pole: " + key)
        result[key] = text.strip()
        if len(result[key]) > limit:
            raise StationError("Zbyt długie pole: " + key)
    if not result["name"]:
        raise StationError("Stacja musi mieć nazwę")
    http_url(result["url"])
    if result["cover"]:
        http_url(result["cover"], https_only=True)
    identifier = value.get("id", "")
    if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise StationError("Nieprawidłowy identyfikator stacji")
    result["id"] = identifier
    return result


def seed_stations(stations):
    return [station_record(dict(s, id=s.get("id") or uuid5(NAMESPACE_URL, s["url"]).hex)) for s in stations]


def validate_document(value):
    if (not isinstance(value, dict) or value.get("version") != 1
            or type(value.get("revision")) is not int or value["revision"] < 1
            or not isinstance(value.get("stations"), list) or len(value["stations"]) > 100):
        raise StationError("Nieprawidłowy plik listy stacji")
    stations = [station_record(s) for s in value["stations"]]
    if len({s["id"] for s in stations}) != len(stations):
        raise StationError("Powtórzony identyfikator stacji")
    if len({s["url"] for s in stations}) != len(stations):
        raise StationError("Ten adres strumienia już istnieje")
    return dict(version=1, revision=value["revision"], stations=stations)


class StationStore:
    def __init__(self, path, seed=()):
        self.path = Path(path)
        self.seed = seed_stations(seed)
        self.favorites_path = self.path.with_suffix(".favorites.json")

    @contextmanager
    def locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.path) + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _read(self):
        if self.path.stat().st_size > 512 * 1024:
            raise StationError("Plik listy stacji jest zbyt duży")
        try:
            return validate_document(json.loads(self.path.read_text(encoding="utf-8")))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise StationError("Nie można odczytać listy stacji; zachowano plik") from exc

    def _favorite_ids(self):
        try:
            with self.favorites_path.open(encoding="utf-8") as stream:
                values = json.loads(stream.read(4096))
            if not isinstance(values, list) or len(values) > 100 or any(
                    not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value) for value in values):
                raise StationError("Nieprawidłowy plik ulubionych")
            return set(values)
        except FileNotFoundError:
            return set()

    def _with_favorites(self, document):
        try:
            favorites = self._favorite_ids()
        except (OSError, ValueError):
            # A damaged favorites file must not hide the radio station list.
            return document
        for station in document["stations"]:
            if station["id"] in favorites:
                station["favorite"] = True
        return document

    def read(self):
        # The initial migration is locked; subsequent atomic replacements need no read lock.
        if not self.path.exists():
            with self.locked():
                if not self.path.exists():
                    atomic_json(self.path, validate_document(dict(version=1, revision=1, stations=self.seed)))
        return self._with_favorites(self._read())

    def change(self, operation, expected_revision=None):
        if expected_revision is not None and (type(expected_revision) is not int or expected_revision < 1):
            raise StationError("Nieprawidłowa wersja listy stacji")
        with self.locked():
            if not self.path.exists():
                atomic_json(self.path, validate_document(dict(version=1, revision=1, stations=self.seed)))
            before = self._read()
            if expected_revision is not None and before["revision"] != expected_revision:
                raise StationConflict("Lista stacji zmieniła się. Odczytaj ją ponownie.")
            after = copy.deepcopy(before)
            operation(after["stations"])
            after["revision"] += 1
            after = validate_document(after)
            atomic_json(str(self.path) + ".previous", before)
            atomic_json(self.path, after)
            return self._with_favorites(after)

    def add(self, name, url, cover="", expected_revision=None):
        record = station_record(dict(id=uuid4().hex, name=name, url=url, cover=cover))
        return self.change(lambda stations: stations.append(record), expected_revision)

    def reorder(self, ids, expected_revision):
        if type(expected_revision) is not int or expected_revision < 1:
            raise StationError("Nieprawidłowa wersja listy stacji")
        if not isinstance(ids, list) or any(not isinstance(identifier, str) for identifier in ids):
            raise StationError("Wymagana pełna lista identyfikatorów stacji")
        def reorder(stations):
            by_id = {station["id"]: station for station in stations}
            if len(ids) != len(by_id) or set(ids) != set(by_id):
                raise StationError("Kolejność musi zawierać każdą stację dokładnie raz")
            stations[:] = [by_id[identifier] for identifier in ids]
        return self.change(reorder, expected_revision)

    def edit(self, identifier, fields, expected_revision=None):
        if not fields or set(fields) - {"name", "url", "cover"}:
            raise StationError("Wybierz nazwę, adres lub logo do edycji")
        def edit(stations):
            for index, station in enumerate(stations):
                if station["id"] == identifier:
                    stations[index] = station_record(dict(station, **fields))
                    return
            raise StationError("Stacja nie istnieje")
        return self.change(edit, expected_revision)

    def set_favorite(self, identifier, enabled, expected_revision):
        if type(enabled) is not bool or type(expected_revision) is not int or expected_revision < 1:
            raise StationError("Nieprawidłowe oznaczenie ulubionej stacji")
        self.read()
        with self.locked():
            document = self._read()
            if document["revision"] != expected_revision:
                raise StationConflict("Lista stacji zmieniła się. Odczytaj ją ponownie.")
            identifiers = {station["id"] for station in document["stations"]}
            if identifier not in identifiers:
                raise StationError("Stacja nie istnieje")
            favorites = self._favorite_ids() & identifiers
            if enabled:
                favorites.add(identifier)
            else:
                favorites.discard(identifier)
            atomic_json(self.favorites_path, sorted(favorites))
            return self._with_favorites(document)

    def delete(self, identifier, confirmed=False, expected_revision=None):
        if not confirmed:
            raise StationError("Usunięcie wymaga potwierdzenia identyfikatora stacji")
        def delete(stations):
            for index, station in enumerate(stations):
                if station["id"] == identifier:
                    del stations[index]
                    return
            raise StationError("Stacja nie istnieje")
        return self.change(delete, expected_revision)


def main():
    parser = argparse.ArgumentParser(description="Zarządzanie stacjami Daytone")
    parser.add_argument("--config", default="/etc/kadius/clock.json")
    parser.add_argument("--expected-revision", type=int)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    add = sub.add_parser("add")
    add.add_argument("--name", required=True)
    add.add_argument("--url", required=True)
    add.add_argument("--cover", default="")
    edit = sub.add_parser("edit")
    edit.add_argument("id")
    for key in ("name", "url", "cover"):
        edit.add_argument("--" + key)
    delete = sub.add_parser("delete")
    delete.add_argument("id")
    delete.add_argument("--confirm", required=True, help="Powtórz identyfikator usuwanej stacji")
    args = parser.parse_args()
    try:
        cfg = load_config(args.config)
        store = StationStore(Path(cfg["state_dir"]) / "stations.json", cfg["stations"])
        revision = args.expected_revision
        if args.command == "list":
            result = store.read()
        elif args.command == "add":
            result = store.add(args.name, args.url, args.cover, revision)
        elif args.command == "edit":
            fields = {key: getattr(args, key) for key in ("name", "url", "cover") if getattr(args, key) is not None}
            result = store.edit(args.id, fields, revision)
        else:
            result = store.delete(args.id, confirmed=args.confirm == args.id, expected_revision=revision)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError) as exc:
        # Never echo a supplied URL: it may have rejected embedded credentials.
        print("Nie wykonano operacji na liście stacji: " +
              (str(exc) if isinstance(exc, StationError) else "sprawdź dane i uprawnienia"), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
