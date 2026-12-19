"""Fail-closed guard for iPadOS 18 userland inputs and legacy injection hooks."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def validate():
    manifest = json.loads((HERE / 'first-boot.json').read_text())
    expected = sorted(p.name for p in (ROOT / 'userland/src').glob('inject*.c'))
    recorded = manifest['injection_source_files_disabled']
    if manifest.get('profile') != '22A3354-ipad7' or manifest.get('build') != '22A3354':
        raise ValueError('wrong iPadOS 18 userland profile')
    if sorted(recorded) != expected:
        raise ValueError('the disabled-hook inventory does not cover every inject*.c source')
    if (manifest.get('injection_libraries') != [] or manifest.get('mods') != [] or
            manifest.get('softpasscode') is not False or manifest.get('dynamic_island') is not False or
            manifest.get('camera_identity') is not False or manifest.get('haptics_identity') is not False or
            manifest.get('camera_and_torch_boot_args') is not False or
            manifest.get('offset_based_20F66_hooks') is not False or
            manifest.get('rootfs_and_cryptex_recipe_verified') is not False):
        raise ValueError('iPad7 first-boot manifest enables an unsupported or unverified component')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', required=True)
    parser.parse_args()
    manifest = validate()
    print('22A3354-ipad7 userland guard: PASS; disabled legacy hooks:',
          ', '.join(manifest['injection_source_files_disabled']))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f'iPad7 userland guard: {exc}', file=sys.stderr)
        raise SystemExit(1)
