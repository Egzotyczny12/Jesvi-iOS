#!/usr/bin/env python3
"""Hash locally supplied inputs; a lock records identity, not redistribution rights."""
import json
from pathlib import Path
from cache import fingerprint
from manage import ROOT


Y2S_BOARD_INPUTS = ('inputs/y2s/Mu-y2s.img', 'inputs/y2s/stock-boot-dtbh.img')


def inventory():
    paths = ['inputs/tools', 'inputs/toolchain.json',
             'sysimage/rootfs', 'sysimage/cryptex', 'sysimage/cryptex-app',
             'sysimage/20F66__iPhone10,3_6', 'sysimage/system.manifest',
             'sysimage/var.skel', 'sysimage/DeviceTree.d22ap.im4p', 'sysimage/extraction.json', 'userland/hfs-kit.bin']
    if (ROOT / 'inputs/x1slte').exists():
        paths.append('inputs/x1slte')
    paths += [str(p.relative_to(ROOT)) for p in sorted(ROOT.glob('userland/hfs-kit-*.bin'))]  # IOS_DATA_GB sizes
    paths += [str(p.relative_to(ROOT)) for p in sorted(ROOT.glob('fw-*')) if p.is_dir()]
    if any((ROOT / path).exists() for path in Y2S_BOARD_INPUTS):
        paths.extend(Y2S_BOARD_INPUTS)
    # Only the boot DT table is needed for hosted x1s builds. Keep the much
    # larger stock AP/PIT/super dumps local and out of the CI input bundle.
    if (ROOT / 'inputs/x1s/boot-dtb.img').is_file():
        paths.append('inputs/x1s/boot-dtb.img')
    if (ROOT / 'jb').exists():
        paths.append('jb')
    result = {}
    for name in paths:
        p = ROOT / name
        if p.is_symlink():
            raise ValueError(f'private input must be isolated, not a shared symlink: {name}')
        if name.startswith(('fw-', 'inputs/')) and p.is_dir() and any(x.is_symlink() for x in p.rglob('*')):
            raise ValueError(f'firmware/tool inputs must not contain symlinks: {name}')
        result[name] = fingerprint({name: p}, {})
    return result


def write():
    lock = {'schema': 1, 'device': 'x1slte', 'inputs': inventory(),
            'notice': 'Locally supplied inputs. Hashes do not grant redistribution permission.'}
    dest = ROOT / 'inputs/private-inputs.lock.json'
    dest.write_text(json.dumps(lock, indent=2) + '\n')
    print(f'Wrote {dest}')


def verify():
    lock = json.loads((ROOT / 'inputs/private-inputs.lock.json').read_text())
    if lock.get('schema') != 1 or lock.get('device') != 'x1slte' or lock.get('inputs') != inventory():
        raise ValueError('private inputs changed; review and regenerate their lock before building')
