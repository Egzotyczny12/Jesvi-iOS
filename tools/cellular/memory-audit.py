#!/usr/bin/env python3
"""Check S20 CP reserved memory against loader/audio sources and a saved boot log.

Offline only. A clean report is necessary, not sufficient, for modem DMA safety.
Unknown dynamic allocations keep the report unverified (exit 2). Conflicts exit 1.
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CP = [('cp_rmem', 0xf0000000, 0x800000),
      ('cp_msi_rmem', 0xf6200000, 0x1000),
      ('cp_rmem_2', 0xd0000000, 0x4000000)]
X1S_CP_NAMES = ('cp_rmem', 'cp_msi_rmem', 'cp_rmem_2')


def overlaps(first, second):
    return first[1] < second[1] + second[2] and second[1] < first[1] + first[2]


def literal_define(source, name):
    match = re.search(r'^#define\s+' + re.escape(name) +
                      r'\s+(0[xX][0-9a-fA-F]+|[0-9]+)(?:[uUlL]*)\b', source, re.M)
    if not match:
        raise ValueError(f'cannot resolve literal {name}; audit source manually')
    return int(match[1], 0)


def cp_regions(root, device):
    if device != 'x1s':
        return CP
    memory = json.loads((root / 'devices/exynos990/x1s/memory.json').read_text())
    observed = {item['name']: (item['name'], int(item['start'], 16), int(item['size'], 16))
                for item in memory['reserved_memory']}
    if any(name not in observed for name in X1S_CP_NAMES):
        raise ValueError('x1s memory profile is missing a CP reservation')
    return [observed[name] for name in X1S_CP_NAMES]


def audit(root, log_text, device='x1slte'):
    # Never combine an earlier boot's pool addresses with a later boot's
    # reservation marker when the later run is incomplete.
    markers = list(re.finditer(r'^== XNULOADER (?:run \((?:menu|usb)\)|v3) ==', log_text, re.M))
    if markers:
        log_text = log_text[markers[-1].start():]
    loader = (root / 'xnuloader/loader.c').read_text()
    regions = cp_regions(root, device)
    sound = (root / 'xnu/files/bsd/dev/redwood_exynos_sound.c').read_text()
    allocations = []
    unknown = []
    if device == 'x1s':
        memory_header = (root / 'xnuloader/s20_memory.h').read_text()
        x1s_table = re.search(r'#ifdef X1S_CP_LAYOUT\s*(.*?)#else', memory_header, re.S)
        if not x1s_table or not re.search(r'0xf6200000ULL,\s*0x100000ULL', x1s_table[1]):
            unknown.append('x1s loader CP MSI reservation size')
    # Old loaders use a literal CP-conflicting address. New loaders allocate
    # staging; require a saved boot's allocation instead of inferring its base.
    if re.search(r'^#define\s+DOWNLOAD_BASE\s+', loader, re.M):
        allocations.append(('loader DOWNLOAD', literal_define(loader, 'DOWNLOAD_BASE'),
                            literal_define(loader, 'DOWNLOAD_MAX_SIZE')))
    else:
        matches = re.findall(r'download buffer:\s*([0-9a-fA-F]+)\s+size\s+([0-9a-fA-F]+)', log_text)
        if matches:
            allocations.append(('loader DOWNLOAD', int(matches[-1][0], 16), int(matches[-1][1], 16)))
        else:
            unknown.append('loader DOWNLOAD')
    for stem in ('DRAM', 'SLOG', 'DUMP', 'PCI'):
        allocations.append(('Calliope ' + stem, literal_define(sound, 'CAL_' + stem + '_PHYS'),
                            literal_define(sound, 'CAL_' + stem + '_SIZE')))
    allocations.append(('Calliope VSS spare', literal_define(sound, 'CAL_VSS_SPARE_PHYS'), 1 << 20))
    reserved = re.findall(r'cellular memory: reserved (\d+)/3', log_text)
    if not reserved or reserved[-1] != '3':
        unknown.append('deployed UEFI CP reservations')
    uncached = re.findall(r'cellular memory: normal-nc (\d+)/3', log_text)
    if not uncached or uncached[-1] != '3':
        unknown.append('deployed UEFI CP cache policy')
    # Most recent occurrence within this boot (for repeated diagnostics).
    for label, pattern in (
        ('display pool', r'display pool:\s*([0-9a-fA-F]+)\s+size\s+([0-9a-fA-F]+)'),
        ('wifi dma', r'wifi dma:\s*([0-9a-fA-F]+)\s+size\s+([0-9a-fA-F]+)'),
        ('XNU window', r'phys window\s+([0-9a-fA-F]+)\s+size\s+([0-9a-fA-F]+)'),
    ):
        matches = re.findall(pattern, log_text)
        if matches:
            allocations.append((label, int(matches[-1][0], 16), int(matches[-1][1], 16)))
        else:
            unknown.append(label)
    conflicts = []
    for cp in regions:
        for allocation in allocations:
            if overlaps(cp, allocation):
                start = max(cp[1], allocation[1])
                end = min(cp[1] + cp[2], allocation[1] + allocation[2])
                conflicts.append(dict(cp=cp[0], owner=allocation[0],
                                      overlap_start=hex(start), overlap_size=hex(end - start)))
    return dict(scope='source candidates and saved-log allocations; not a hardware access grant',
                device=device,
                conflicts=conflicts, unknown=unknown,
                cp_regions=[dict(name=n, base=hex(b), size=hex(s)) for n, b, s in regions],
                allocations=[dict(name=n, base=hex(b), size=hex(s)) for n, b, s in allocations])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--device', choices=('x1slte', 'x1s', 'y2s'), default='x1slte')
    parser.add_argument('--boot-log', type=Path, help='saved loader/kernel log; never contacts phone')
    args = parser.parse_args()
    try:
        report = audit(args.root, args.boot_log.read_text(errors='replace') if args.boot_log else '', args.device)
    except (OSError, ValueError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps(report, indent=2))
    return 1 if report['conflicts'] else 2 if report['unknown'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
