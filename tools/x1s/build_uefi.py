#!/usr/bin/env python3
"""Reproducibly build probe-free Mu-x1s at the pinned upstream commit."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PIN = '08427148f2f344615b0106922aefdfaea6f1269c'
OVERLAY = ROOT / 'devices/exynos990/x1s/uefi'
BOOT_DTBH = ROOT / 'inputs/x1s/boot-dtb.img'
OUTPUT = ROOT / 'out/x1s/Mu-x1s.img'


def run(args, cwd=None, env=None):
    subprocess.run(args, cwd=cwd, env=env, check=True)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def check_dtbh():
    import struct
    data = BOOT_DTBH.read_bytes()
    if len(data) < 64 or data[:4] != bytes.fromhex('d7b7ab1e'):
        raise ValueError('x1s/boot-dtb.img must be a complete Samsung DTBH')
    words = struct.unpack_from('>8I', data, 0)
    total, entry_size, count, entries_off = words[1], words[3], words[4], words[5]
    if total != len(data) or count != 1 or entry_size < 32 or entries_off + entry_size > total:
        raise ValueError('stock x1s DTBH table bounds are unexpected')
    size, offset = struct.unpack_from('>II', data, entries_off)
    if offset + size > total or data[offset:offset + 4] != bytes.fromhex('d00dfeed'):
        raise ValueError('stock x1s DTBH contains no complete FDT')


def build(mu_source=None):
    if not BOOT_DTBH.is_file():
        raise ValueError(f'missing owner-supplied stock DTBH: {BOOT_DTBH}')
    check_dtbh()
    owned = mu_source is None
    if owned:
        work = Path(tempfile.mkdtemp(prefix='mu-x1s-', dir=os.environ.get('RUNNER_TEMP') or None))
        mu = work / 'source'
        try:
            run(['git', 'clone', '--filter=blob:none', '--no-checkout',
                 'https://github.com/Project-Silicium/Mu-Silicium.git', str(mu)])
            run(['git', 'fetch', '--depth=1', 'origin', PIN], cwd=mu)
            run(['git', 'checkout', '--detach', PIN], cwd=mu)
            run(['git', 'submodule', 'update', '--init', '--depth', '1'], cwd=mu)
            _build_source(mu)
        finally:
            shutil.rmtree(work)
    else:
        _build_source(Path(mu_source).resolve())
    print(f'Built production Mu-x1s.img: {OUTPUT}')


def _build_source(mu):
    if not mu.is_dir() or subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=mu, text=True).strip() != PIN:
        raise ValueError(f'Mu-Silicium source must be checked out at {PIN}')
    dirty = subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=mu, text=True)
    if dirty:
        raise ValueError('Mu-Silicium checkout has tracked modifications')
    boot_manager = mu / 'Silicon/Silicium/SiliciumPkg/Library/BootManagerLib'
    shutil.copyfile(BOOT_DTBH, mu / 'Resources/DTBs/x1s.dtb')
    shutil.copyfile(OVERLAY / 'production/X1SLoader.c', boot_manager / 'X1SLoader.c')
    shutil.copyfile(OVERLAY / 'production/X1SLoader.h', boot_manager / 'X1SLoader.h')
    patch = OVERLAY / 'x1s-production.patch'
    # The pinned Mu tree has CRLF in its BootManager files; ignore line-ending
    # whitespace while still requiring every patch hunk to match exactly.
    run(['git', 'apply', '--ignore-space-change', '--check', str(patch)], cwd=mu)
    run(['git', 'apply', '--ignore-space-change', str(patch)], cwd=mu)
    if any((boot_manager / p).is_file() for p in ('X1SMemoryProbe.c', 'X1SMemoryProbe.h')):
        raise ValueError('diagnostic memory-probe source exists in production Mu checkout')
    if 'X1SMemoryProbe' in (boot_manager / 'BootManager.c').read_text():
        raise ValueError('diagnostic memory-probe hook exists in production Mu checkout')

    venv = mu / '.venv'
    run([sys.executable, '-m', 'venv', str(venv)])
    python = venv / 'bin/python'
    run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check',
         '-r', str(mu / 'pip-requirements.txt')])
    env = dict(os.environ)
    env['PATH'] = str(venv / 'bin') + os.pathsep + env.get('PATH', '')
    env.setdefault('CLANGPDB_AARCH64_PREFIX', 'aarch64-linux-gnu-')
    run([str(python), 'build_uefi.py', '-d', 'x1s', '-r', 'RELEASE'], cwd=mu, env=env)
    image = mu / 'Mu-x1s.img'
    if not image.is_file():
        raise ValueError('Mu build completed without Mu-x1s.img')
    data = image.read_bytes()
    if data[:8] != b'ANDROID!' or data[0x100870:0x180870] != b'\xff' * 0x80000:
        raise ValueError('built Mu image has an unexpected header or erased XNUP slot')
    for marker in (b'X1S UEFI GetMemoryMap diagnostic', b'X1SMemoryProbeMain'):
        if marker in data:
            raise ValueError('diagnostic probe marker found in production Mu image')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(image, OUTPUT)
    metadata = {
        'schema': 1,
        'source_repository': 'Project-Silicium/Mu-Silicium',
        'source_commit': PIN,
        'dtbh_sha256': digest(BOOT_DTBH),
        'production_patch_sha256': digest(patch),
        'image_sha256': digest(OUTPUT),
        'diagnostic_probe': False,
        'uefi_memory_policy': {
            'cp_rmem': ['0xF0000000', '0x00800000'],
            'cp_rmem_2': ['0xD0000000', '0x04000000'],
            'cp_msi_rmem': ['0xF6200000', '0x00100000'],
            'staging': ['0xE2000000', '0x01000000', 'EfiBootServicesData'],
        },
    }
    Path(str(OUTPUT) + '.build.json').write_text(json.dumps(metadata, indent=2) + '\n')
    shasum = shutil.which('shasum')
    if shasum:
        checksum = subprocess.check_output([shasum, '-a', '256', str(OUTPUT)], text=True)
    else:
        checksum = f'{metadata["image_sha256"]}  {OUTPUT}\n'
    Path(str(OUTPUT) + '.sha256').write_text(checksum)
    run([sys.executable, str(ROOT / 'tools/x1s/verify-uefi.py'), str(OUTPUT)])


if __name__ == '__main__':
    try:
        build(sys.argv[1] if len(sys.argv) > 1 else None)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f'x1s UEFI build: {exc}')
