#!/usr/bin/env python3
"""Check a production Mu-x1s boot image and its build provenance."""
import hashlib
import json
from pathlib import Path
import struct
import sys

PIN = '08427148f2f344615b0106922aefdfaea6f1269c'
SLOT = 0x100870
SLOT_SIZE = 0x80000
DIAGNOSTIC_MARKERS = (b'X1S UEFI GetMemoryMap diagnostic', b'X1SMemoryProbeMain')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def verify(path):
    path = Path(path)
    data = path.read_bytes()
    if len(data) < 2048 or data[:8] != b'ANDROID!':
        raise ValueError('not an Android boot image')
    page, version = struct.unpack_from('<II', data, 36)
    if page != 2048 or version != 2:
        raise ValueError('Mu-x1s must use a page-2048 Android boot image v2 header')
    if SLOT + SLOT_SIZE > len(data) or data[SLOT:SLOT + SLOT_SIZE] != b'\xff' * SLOT_SIZE:
        raise ValueError('Mu-x1s does not have the erased 512 KiB XNUP slot at FD+1 MiB')
    if any(marker in data for marker in DIAGNOSTIC_MARKERS):
        raise ValueError('diagnostic memory-probe code is present in Mu-x1s')
    meta_path = Path(str(path) + '.build.json')
    if not meta_path.is_file():
        raise ValueError('Mu-x1s build provenance file is missing')
    meta = json.loads(meta_path.read_text())
    if meta.get('source_commit') != PIN or meta.get('diagnostic_probe') is not False:
        raise ValueError('Mu-x1s is not the pinned probe-free production build')
    if meta.get('image_sha256') != sha(path):
        raise ValueError('Mu-x1s image hash does not match its provenance')
    print(f'production Mu-x1s verified: {path} sha256={meta["image_sha256"]}')


if __name__ == '__main__':
    try:
        verify(sys.argv[1])
    except (OSError, ValueError, KeyError, IndexError, json.JSONDecodeError) as exc:
        sys.exit(f'x1s UEFI verification: {exc}')
