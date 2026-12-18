#!/usr/bin/env python3
"""Reproducibly build probe-free Mu-x1s at the pinned upstream commit."""
import hashlib
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PIN = '08427148f2f344615b0106922aefdfaea6f1269c'
NASM_PACKAGE_URL = (
    'https://pkgs.dev.azure.com/projectmu/622a787f-4403-4c43-b89f-e6634fa4b4a3/'
    '_packaging/d63724fd-115e-4847-b165-b57320974fce/nuget/v3/flat2/'
    'mu_nasm/20016.1.1/mu_nasm.20016.1.1.nupkg'
)
NASM_PACKAGE_SHA256 = '534b21331f70f13c14c03e08bc29968fbe4c5b1219bbcf4b777c4ff158b9e584'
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


def _prepare_macos_tools(mu, python, env):
    """Use Mu's source BaseTools and pinned NASM on macOS hosts.

    The pinned Mu checkout has no Mu-Basetools macOS package. Its NASM NuGet
    package contains the required MacOs-x86-64 binary, but Stuart normally
    needs Mono just to download and unpack it. Fetch the pinned package directly
    and use Rosetta on Apple Silicon, retaining Mu's NASM 2.16 on both hosts.
    """
    machine = platform.machine().lower()
    if sys.platform != 'darwin' or machine not in ('x86_64', 'amd64', 'arm64', 'aarch64'):
        return env

    base_tools = mu / 'Mu_Basecore/BaseTools'
    c_tools = base_tools / 'Source/C'
    wrappers = base_tools / 'BinWrappers/PosixLike'
    host_tools = mu / '.x1s-host-tools'
    package = host_tools / 'mu_nasm.20016.1.1.nupkg'
    host_tools.mkdir(parents=True, exist_ok=True)

    # The normal shallow Mu checkout does not recurse into Mu_Basecore's
    # submodules; the BaseTools source build needs its pinned Brotli sources.
    run(['git', 'submodule', 'update', '--init', '--depth', '1', '--',
         'BaseTools/Source/C/BrotliCompress/brotli'], cwd=mu / 'Mu_Basecore')

    with urllib.request.urlopen(NASM_PACKAGE_URL, timeout=90) as response:
        package.write_bytes(response.read())
    if digest(package) != NASM_PACKAGE_SHA256:
        raise ValueError('pinned Mu NASM NuGet package SHA-256 mismatch')

    with zipfile.ZipFile(package) as archive:
        for name in ('mu_nasm/MacOs-x86-64/nasm', 'mu_nasm/MacOs-x86-64/ndisasm'):
            target = host_tools / Path(name).name
            target.write_bytes(archive.read(name))
            target.chmod(0o755)
    nasm = host_tools / 'nasm'
    if not nasm.is_file():
        raise ValueError('pinned Mu NASM package has no MacOs-x86-64/nasm')

    nasm_command = [str(nasm), '-v']
    if machine in ('arm64', 'aarch64'):
        arch = shutil.which('arch', path=env.get('PATH'))
        if not arch:
            raise ValueError('arch is required to run Mu NASM through Rosetta on Apple Silicon')
        nasm_command = [arch, '-x86_64', str(nasm), '-v']
    nasm_check = subprocess.run(nasm_command, env=env, text=True, capture_output=True)
    if nasm_check.returncode and machine in ('arm64', 'aarch64'):
        run(['sudo', 'softwareupdate', '--install-rosetta', '--agree-to-license'], cwd=mu, env=env)
        nasm_check = subprocess.run(nasm_command, env=env, text=True, capture_output=True)
    if nasm_check.returncode:
        raise ValueError(f'pinned Mu NASM cannot run on this macOS host: {nasm_check.stderr.strip()}')
    print(nasm_check.stdout.strip())

    # Stuart's external dependency metadata rejects macOS host architectures
    # for both artifacts. Build the checked-out BaseTools C sources locally,
    # and put the exact Mu NASM binary on PATH. The checkout is disposable and pinned.
    for descriptor in (
        base_tools / 'Bin/basetoolsbin_ext_dep.yaml',
        base_tools / 'Bin/nasm_ext_dep.yaml',
    ):
        descriptor.unlink(missing_ok=True)

    command = shutil.which('make', path=env.get('PATH'))
    if not command:
        raise ValueError('make is required to compile Mu BaseTools on Intel macOS')
    run([command, '-C', str(c_tools), '-j', str(os.cpu_count() or 2),
         f'PYTHON_COMMAND={python}'], cwd=mu, env=env)

    built_tools = c_tools / 'bin'
    if not (built_tools / 'GenFv').is_file() or not (built_tools / 'GenFw').is_file():
        raise ValueError('Mu BaseTools source build did not produce GenFv and GenFw')

    env = dict(env)
    env['EDK_TOOLS_PATH'] = str(base_tools)
    env['EDK_TOOLS_BIN'] = str(built_tools)
    env['NASM_PREFIX'] = str(host_tools) + os.sep
    env['PATH'] = os.pathsep.join((str(host_tools), str(wrappers), str(built_tools), env.get('PATH', '')))
    print(f'Prepared {machine} Mu host tools from pinned sources and NASM 2.16')
    return env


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
    env = _prepare_macos_tools(mu, python, env)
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
