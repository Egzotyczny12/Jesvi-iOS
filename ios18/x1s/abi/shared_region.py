"""Read-only inventory of dyld_cache_header and mapping tables for XR 22A3354."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct

MAGIC = b'dyld_v1  arm64e\0'
ENTRY = struct.Struct('<6Q2I')


def mappings(path):
    with path.open('rb') as f:
        header = f.read(0x190)
        if len(header) < 0x190 or header[:16] != MAGIC:
            raise ValueError(f'not an XR dyld cache: {path.name}')
        length = path.stat().st_size
        offset, count = struct.unpack_from('<II', header, 0x138)
        if not count or offset + count * ENTRY.size > length:
            raise ValueError('invalid mapping table')
        for index in range(count):
            f.seek(offset + index * ENTRY.size)
            addr, size, data, slide, n, *_ = ENTRY.unpack(f.read(ENTRY.size))
            if data + size > length or not size:
                raise ValueError('invalid mapped range')
            version = None
            if n:
                if n < 4 or slide + n > length:
                    raise ValueError('invalid slide metadata')
                f.seek(slide)
                version, = struct.unpack('<I', f.read(4))
            yield addr, addr + size, version


def inventory(base):
    with base.open('rb') as f:
        header = f.read(0x190)
    if len(header) != 0x190 or header[:16] != MAGIC:
        raise ValueError('invalid primary cache')
    start, size, max_slide = struct.unpack_from('<QQQ', header, 0xe0)
    offset, count = struct.unpack_from('<II', header, 0x188)
    # XR 22A3354 uses dyld_subcache_entry with a 32-byte filename suffix.
    if count != 60 or offset + count * 56 > base.stat().st_size:
        raise ValueError('unexpected XR subcache table')
    files = [base]
    with base.open('rb') as f:
        f.seek(offset)
        for _ in range(count):
            uuid, _, suffix = struct.unpack('<16sQ32s', f.read(56))
            name = suffix.split(b'\0')[0].decode('ascii')
            if not name.startswith('.') or '/' in name:
                raise ValueError('invalid subcache suffix')
            part = base.with_name(base.name + name)
            with part.open('rb') as sub:
                sub.seek(0x58)
                if sub.read(16) != uuid:
                    raise ValueError('subcache UUID mismatch: ' + part.name)
            files.append(part)
    rows = sorted(row for path in files for row in mappings(path))
    if rows[0][0] < start or rows[-1][1] > start + size:
        raise ValueError('mapping outside declared region')
    return dict(mapped_files=len(files), mappings=len(rows), start=hex(start),
                size=hex(size), max_slide=hex(max_slide), end_exclusive=hex(rows[-1][1]),
                slide_versions=dict(Counter(v for _, _, v in rows if v is not None)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('primary', type=Path)
    print(json.dumps(inventory(parser.parse_args().primary), indent=2))
