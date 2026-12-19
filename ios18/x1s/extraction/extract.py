"""Extract only x1s ABI research inputs into a new private, external directory."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import preflight

# SHA-256 of the executable inside the verified v3.1.763 release archive.
IPSWHASH = {
    ('Darwin', 'x86_64'): '85ea04c966123431941edc1ff29ed5802cf9d526404bfcb7051dc0204e6717cf',
    ('Linux', 'x86_64'): 'fa37439b82e8d6e9894a5fb2d880727eab9737f4057d41e2652b57382bb71efb',
}
SYSTEM = ('usr/lib/dyld', 'sbin/launchd', 'System/Library/CoreServices/SpringBoard.app/SpringBoard',
          'usr/libexec/backboardd', 'System/Library/CoreServices/SpringBoard.app/Info.plist',
          'Applications/InCallService.app/Info.plist', 'Applications/Preferences.app/Info.plist')
DSC = 'System/Library/Caches/com.apple.dyld'
DSC_IMAGES = (
    '/usr/lib/libSystem.B.dylib',
    '/usr/lib/system/libsystem_kernel.dylib',
    '/usr/lib/system/libsystem_platform.dylib',
    '/usr/lib/system/libsystem_pthread.dylib',
    '/usr/lib/system/libdispatch.dylib',
    '/System/Library/PrivateFrameworks/IOMobileFramebuffer.framework/IOMobileFramebuffer',
    '/System/Library/Frameworks/IOSurface.framework/IOSurface',
    '/System/Library/Frameworks/QuartzCore.framework/QuartzCore',
    '/System/Library/PrivateFrameworks/SpringBoard.framework/SpringBoard',
)


def digest(path, algorithm):
    h = hashlib.new(algorithm)
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(4 << 20), b''):
            h.update(chunk)
    return h.digest()


def check_tool(path):
    expected = IPSWHASH.get((platform.system(), platform.machine()))
    if not expected or digest(path, 'sha256').hex() != expected:
        raise ValueError('unsupported host or unexpected ipsw 3.1.763 executable')


def unpack(image, dest, files, helper):
    seven = shutil.which('7zz') or shutil.which('7z')
    if not seven:
        raise RuntimeError('7zz or 7z with APFS support required')
    result = subprocess.run([seven, 'x', '-y', '-tAPFS', '-o' + str(dest), image, *files],
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    expected = 'ERROR: Unsupported Method : '
    errors = [s for s in result.stdout.splitlines() if s.startswith('ERROR:')]
    attrs = list(dest.rglob('*:com.apple.decmpfs'))
    names = [p.with_name(p.name[:-len(':com.apple.decmpfs')]) for p in attrs]
    if result.returncode and (result.returncode != 2 or not attrs or
                              sorted(errors) != sorted(expected + str(p.relative_to(dest)) for p in names)):
        raise RuntimeError(f'unexpected APFS extraction failure for {image.name}')
    for name in names:
        if name.is_symlink() or dest not in name.resolve().parents:
            raise ValueError('invalid compression target')
    for idx in range(0, len(names), 100):
        subprocess.run([helper, *names[idx:idx+100]], check=True)
    if any(p.exists() for p in attrs) or any(not p.stat().st_size for p in names):
        raise ValueError('incomplete LZBITMAP extraction')


def extract(p, tool, work, retain_build_inputs=False):
    check_tool(tool)
    raw = preflight.remote_manifest(p)
    if hashlib.sha256(raw).hexdigest() != p['manifest_sha256']:
        raise ValueError('manifest hash mismatch')
    m = plistlib.loads(raw)
    preflight.validate(p, m)
    entries = next(i['Manifest'] for i in m['BuildIdentities']
                   if i['Info']['DeviceClass'] == p['board'] and i['Info']['RestoreBehavior'] == 'Erase')
    src = ROOT / 'xnu-deps/build/lzbitmap'
    helper = work / 'unzbm'
    subprocess.run(['cc', '-O2', src / 'unzbm.c', src / 'libzbitmap.c', '-o', helper], check=True)
    for key in ('DeviceTree', 'KernelCache', 'Cryptex1,AppOS', 'Cryptex1,SystemOS', 'OS'):
        member = p['components'][key]
        path = work / Path(member).name
        subprocess.run([sys.executable, preflight.FETCH, member, path], check=True,
                       env=dict(os.environ, IPSW_URL=p['url'], IPSW_SIZE=str(p['filesize'])))
        encrypted = path.suffix == '.aea'
        if encrypted:
            with path.open('rb') as f:
                if f.read(4) != b'AEA1':
                    raise ValueError('expected AEA1')
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                result = subprocess.run([tool, 'fw', 'aea', path, '-o', work], cwd=tmp,
                                        env=dict(os.environ, HOME=tmp, TMPDIR=tmp),
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if result.returncode:
                    raise RuntimeError(f'AEA failed for {key}; check tool and Apple FCS availability')
            path = path.with_suffix('')
        if digest(path, 'sha384') != entries[key]['Digest']:
            raise ValueError(f'{key}: BuildManifest digest mismatch')
        print(key, 'SHA-384 OK', flush=True)
        if retain_build_inputs and key in ('DeviceTree', 'KernelCache'):
            build_inputs = work / 'build-inputs'
            build_inputs.mkdir(exist_ok=True)
            shutil.copyfile(path, build_inputs / Path(member).name)
        if encrypted:
            (work / Path(member).name).unlink()
        if key == 'Cryptex1,AppOS':
            unpack(path, work / 'app', (), helper)
            if not any(item.is_file() and item.stat().st_size
                       for item in (work / 'app').rglob('*')):
                raise ValueError('empty AppOS extraction')
        elif key == 'Cryptex1,SystemOS':
            unpack(path, work / 'cache', (DSC,), helper)
            directory = work / 'cache' / DSC
            candidates = sorted(directory.glob('dyld_shared_cache*'))
            primaries = []
            for part in candidates:
                with part.open('rb') as f:
                    magic = f.read(16)
                if magic.startswith(b'dyld_v1') and part.name in (
                        'dyld_shared_cache_arm64', 'dyld_shared_cache_arm64e',
                        'dyld_shared_cache_arm64_32'):
                    primaries.append((part, magic))
            if len(primaries) != 1 or not candidates:
                raise ValueError('missing or ambiguous primary dyld cache')
            cache, magic = primaries[0]
            parts = [part for part in candidates if part.is_file()]
            for part in parts:
                with part.open('rb') as f:
                    if not f.read(16).startswith(b'dyld_v1'):
                        raise ValueError('unexpected cache header: ' + part.name)
            print('dyld cache architecture', magic.rstrip(b'\0 ').decode(),
                  'files', len(parts), flush=True)
            for image in DSC_IMAGES:
                subprocess.run([tool, 'dyld', 'extract', cache, image,
                                '-o', work / 'lib'], cwd=work, check=True)
        elif key == 'OS':
            unpack(path, work / 'system', SYSTEM, helper)
            for name in SYSTEM:
                if not (work / 'system' / name).stat().st_size:
                    raise ValueError('empty executable: ' + name)
        path.unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ipsw-tool', required=True, type=Path)
    parser.add_argument('--profile', choices=['22A3354', '22A3354-ipad7'], default='22A3354')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--retain-build-inputs', action='store_true',
                        help='keep verified DeviceTree and KernelCache copies for the isolated build')
    args = parser.parse_args()
    work = args.output.resolve()
    if work == ROOT or ROOT in work.parents:
        parser.error('choose a new directory outside the repository')
    os.umask(0o077)
    work.mkdir(mode=0o700)
    extract(preflight.profile(args.profile), args.ipsw_tool.resolve(), work,
            retain_build_inputs=args.retain_build_inputs)
