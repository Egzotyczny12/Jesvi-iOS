"""Read-only inventory of dyld_cache_header and mapping tables for iOS 18 caches."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct

MAGIC = b'dyld_v1  arm64e\0'
SHARED_REGION_8796 = 0x100000000
ENTRY = struct.Struct('<6Q2I')
IMAGE_INFO = struct.Struct('<QQQII')


def mappings(path):
    with path.open('rb') as f:
        header = f.read(0x190)
        if len(header) < 0x190 or not header[:8].startswith(b'dyld_v1'):
            raise ValueError(f'not a dyld cache: {path.name}')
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
        header = f.read(0x1c8)
    if len(header) != 0x1c8 or not header[:8].startswith(b'dyld_v1'):
        raise ValueError('invalid primary cache')
    start, size, max_slide = struct.unpack_from('<QQQ', header, 0xe0)
    offset, count = struct.unpack_from('<II', header, 0x188)
    image_offset, image_count = struct.unpack_from('<II', header, 0x1c0)
    if offset + count * 56 > base.stat().st_size:
        raise ValueError('invalid subcache table')
    if not image_count or image_offset + image_count * IMAGE_INFO.size > base.stat().st_size:
        raise ValueError('invalid image table')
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
    if not rows or rows[0][0] < start or max(row[1] for row in rows) > start + size:
        raise ValueError('mapping outside declared region')
    architecture = header[:16].rstrip(b'\0 ').decode('ascii')
    last_mapping_end = max(row[1] for row in rows)
    return dict(architecture=architecture, mapped_files=image_count, cache_files=len(files),
                mappings=len(rows), start=hex(start), size=hex(size), max_slide=hex(max_slide),
                end_exclusive=hex(start + size), last_mapping_end_exclusive=hex(last_mapping_end),
                max_end_exclusive=hex(last_mapping_end + max_slide),
                shared_region_8796=hex(SHARED_REGION_8796),
                size_plus_max_slide=hex(size + max_slide),
                fits_shared_region_8796=size + max_slide <= SHARED_REGION_8796,
                slide_versions=dict(Counter(v for _, _, v in rows if v is not None)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('primary', type=Path)
    print(json.dumps(inventory(parser.parse_args().primary), indent=2))
