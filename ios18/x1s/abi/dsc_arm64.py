"""Validate the iPadOS 18 arm64 split cache before using the legacy disassembler.

For address lookup this wrapper invokes tools/dsc.py only after validating the
primary/subcache UUID table, every mapped-with-slide record, and slide-info v2.
It deliberately requires the isolated 22A3354-ipad7 profile.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
from shared_region import inventory, mappings  # noqa: E402

EXPECTED_CACHE_FILES = 57
ARM64_MAGIC = b'dyld_v1   arm64\0'


def validate(base):
    result = inventory(base)
    if result['architecture'] != 'dyld_v1   arm64':
        raise ValueError(f"expected the plain arm64 iPadOS 18 cache, got {result['architecture']!r}")
    parts = [base] + sorted(p for p in base.parent.glob(base.name + '.*')
                            if not p.name.endswith('.symbols'))
    parts = [p for p in parts if p.is_file()]
    if len(parts) != EXPECTED_CACHE_FILES or result['cache_files'] != EXPECTED_CACHE_FILES:
        raise ValueError(f'expected {EXPECTED_CACHE_FILES} primary/subcache files, got {len(parts)}')
    versions = []
    for path in parts:
        with path.open('rb') as f:
            if f.read(16) != ARM64_MAGIC:
                raise ValueError(f'cache part is not arm64: {path.name}')
        for _, _, version in mappings(path):
            if version is not None:
                versions.append(version)
    if not versions or any(version != 2 for version in versions):
        raise ValueError(f'only slide info v2 is supported by this wrapper, found {sorted(set(versions))}')
    report = dict(result)
    report['profile'] = '22A3354-ipad7'
    report['slide_versions'] = {str(v): versions.count(v) for v in sorted(set(versions))}
    report['symbols_ignored'] = sum(1 for p in base.parent.glob(base.name + '.*') if p.name.endswith('.symbols'))
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--profile', required=True, choices=['22A3354-ipad7'])
    ap.add_argument('--cache', required=True, type=Path, help='primary dyld_shared_cache_arm64')
    ap.add_argument('--validate-only', action='store_true')
    ap.add_argument('--address', type=lambda s: int(s, 0))
    ap.add_argument('--before', type=int, default=24)
    ap.add_argument('--count', type=int, default=16)
    args = ap.parse_args()
    if args.before < 0 or args.count < 1:
        ap.error('--before must be nonnegative and --count positive')
    report = validate(args.cache)
    if args.validate_only:
        print(json.dumps(report, indent=2))
        return 0
    if args.address is None:
        ap.error('provide --address or --validate-only')
    print(json.dumps(report, indent=2))
    return subprocess.run([sys.executable, str(ROOT / 'tools/dsc.py'), hex(args.address),
                           '--before', str(args.before), '--count', str(args.count),
                           '--cache', str(args.cache)], check=False).returncode


if __name__ == '__main__':
    raise SystemExit(main())
