#!/usr/bin/env python3
"""Build an application-only release using a signing key kept outside the repo."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from kadius_clock.ota import FILE, MAX_PACKAGE, REQUIRED, RUNTIME, TARGET, VERSION, verify_package


def build(version, key, public_key, output, openssl='openssl', root=ROOT):
    if not VERSION.fullmatch(version):
        raise ValueError('Wersja musi mieć format 1.2.3 lub 1.2.3-test.')
    key = Path(key).resolve()
    if key == root or root in key.parents:
        raise ValueError('Klucz podpisujący musi być przechowywany poza repozytorium.')
    if key.stat().st_mode & 0o077:
        raise ValueError('Klucz podpisujący wymaga uprawnień 0600 lub bardziej restrykcyjnych.')
    files = {}
    for path in sorted((root / 'kadius_clock').rglob('*')):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError('Dowiązania nie mogą należeć do wydania.')
        if path.is_file() and FILE.fullmatch(name):
            files[name] = path.read_bytes()
    if not REQUIRED <= set(files):
        raise ValueError('Brakuje wymaganych plików aplikacji.')
    manifest = dict(protocol=1, version=version, target=TARGET, runtime=RUNTIME, python='>=3.9',
                    files={name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    raw = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
    with tempfile.TemporaryDirectory(prefix='daytone-sign-') as directory:
        source, signature = Path(directory) / 'manifest.json', Path(directory) / 'manifest.sig'
        source.write_bytes(raw)
        subprocess.run([openssl, 'pkeyutl', '-sign', '-rawin', '-inkey', str(key),
                        '-in', str(source), '-out', str(signature)], check=True, timeout=15)
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode='w', format=tarfile.USTAR_FORMAT) as archive:
            for name, data in {'manifest.json': raw, 'manifest.sig': signature.read_bytes(), **files}.items():
                member = tarfile.TarInfo(name)
                member.size, member.mode = len(data), 0o644
                archive.addfile(member, io.BytesIO(data))
        package = stream.getvalue()
        if len(package) > MAX_PACKAGE:
            raise ValueError('Wydanie przekracza 16 MiB.')
        verify_package(package, public_key, openssl)
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('xb') as destination:
            destination.write(package)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--key', required=True, type=Path)
    parser.add_argument('--public-key', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--openssl', default='openssl')
    args = parser.parse_args()
    build(args.version, args.key, args.public_key, args.output, args.openssl)
    print('Zapisano podpisaną paczkę:', args.output)


if __name__ == '__main__':
    main()
