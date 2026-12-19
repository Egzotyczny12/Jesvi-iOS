"""Read-only inventory of ARM64 Mach-O slices, dependencies and dyld cache headers."""
import argparse
import json
import mmap
from pathlib import Path
import re
import struct
import subprocess


def thin(buf, start, size):
    if size < 32 or start + size > len(buf):
        raise ValueError('invalid slice bounds')
    magic, cpu, subtype, filetype, count, length, flags, reserved = struct.unpack_from('<8I', buf, start)
    if magic != 0xfeedfacf or cpu != 0x100000c or length > size - 32:
        raise ValueError('expected 64-bit ARM Mach-O')
    arch = {0: 'arm64', 1: 'arm64v8', 2: 'arm64e'}.get(subtype & 0xffffff, 'unknown')
    pos = start + 32
    end = pos + length
    libraries = []
    for _ in range(count):
        if pos + 8 > end:
            raise ValueError('truncated load command')
        cmd, n = struct.unpack_from('<II', buf, pos)
        if n < 8 or pos + n > end:
            raise ValueError('invalid command size')
        if cmd in (0xc, 0x80000018, 0x8000001f, 0x80000023):
            if n < 24:
                raise ValueError('short dylib command')
            offset, = struct.unpack_from('<I', buf, pos + 8)
            if not 24 <= offset < n:
                raise ValueError('invalid dylib name')
            libraries.append(buf[pos + offset:pos + n].split(b'\0')[0].decode())
        pos += n
    if pos != end:
        raise ValueError('inconsistent command count')
    return dict(arch=arch, subtype=f'0x{subtype:08x}', filetype=filetype,
                flags=f'0x{flags:08x}', libraries=libraries)


def inspect(buf):
    if buf[:7] == b'dyld_v1' and len(buf) >= 16:
        return dict(cache=buf[:16].rstrip(b'\0 ').decode())
    if buf[:4] not in (b'\xca\xfe\xba\xbe', b'\xca\xfe\xba\xbf'):
        return dict(slices=[thin(buf, 0, len(buf))])
    fmt = '>IIQQII' if buf[3] == 191 else '>IIIII'
    stride = struct.calcsize(fmt)
    count, = struct.unpack_from('>I', buf, 4)
    if not count or 8 + count * stride > len(buf):
        raise ValueError('invalid FAT table')
    result = []
    for i in range(count):
        cpu, sub, start, size, *_ = struct.unpack_from(fmt, buf, 8 + i * stride)
        item = thin(buf, start, size)
        if cpu != 0x100000c or int(item['subtype'], 16) != sub:
            raise ValueError('FAT identity mismatch')
        result.append(item)
    return dict(slices=result)


def direct_svc(lines):
    """Only immediate x16 loads directly preceding svc. Excludes indirect calls."""
    last = None
    ids = set()
    for line in lines:
        if last and re.search(r'\bsvc\s+#(?:0x80|128)\b', line):
            ids.add(int(last[1], 0))
        last = re.search(r'\bmov\s+x16,\s*#(-?(?:0x[0-9a-f]+|[0-9]+))\b', line)
    return sorted(ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', type=Path, nargs='+')
    parser.add_argument('--imports', action='store_true')
    parser.add_argument('--svc', action='store_true')
    args = parser.parse_args()
    for path in args.paths:
        with path.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
            record = inspect(buf)
        if args.imports and 'slices' in record:
            for item in record['slices']:
                symbols = subprocess.check_output(
                    ['llvm-nm', '--arch=' + item['arch'], '-uj', str(path.resolve())], text=True)
                item['undefined'] = sorted(set(symbols.splitlines()))
        if args.svc:
            for item in record.get('slices', []):
                asm = subprocess.check_output(
                    ['llvm-objdump', '--macho', '--arch=' + item['arch'], '-d', str(path.resolve())],
                    text=True)
                item['direct_svc_x16'] = direct_svc(asm.splitlines())
        print(json.dumps(dict(path=str(path), **record)))


if __name__ == '__main__':
    main()
