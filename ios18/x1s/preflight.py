"""Read-only Apple input checks. Never call the production image pipeline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
FETCH = HERE.parents[1] / 'sysimage/fetch-from-ipsw.py'


def profile(name):
    if name not in ('22A3354', '22A3354-ipad7'):
        raise ValueError('unsupported x1s iOS 18 profile')
    p = json.loads((HERE / (name + '.json')).read_text())
    expected = {
        '22A3354': ('x1s', '22A3354', '18.0', 'iPhone11,8', 'n841ap'),
        '22A3354-ipad7': ('x1s', '22A3354', '18.0', 'iPad7,11', 'j171ap'),
    }[name]
    if (p['device'], p['buildid'], p['version'], p['identifier'], p['board']) != expected:
        raise ValueError('unexpected reference identity')
    return p


def cache_key(p, age_recipient_sha256='', sevenzip_version=''):
    digest = hashlib.sha256(json.dumps(p, sort_keys=True).encode())
    for path in (Path(__file__), FETCH, HERE / 'extraction/extract.py',
                 HERE / 'extraction/age_cache.py',
                 HERE / 'abi/shared_region.py', HERE / 'abi/dsc_arm64.py',
                 HERE / 'abi/ipad7-qualification.json',
                 HERE.parents[1] / 'xnu-deps/build/lzbitmap/unzbm.c',
                 HERE.parents[1] / 'xnu-deps/build/lzbitmap/libzbitmap.c'):
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    digest.update(b'blacktop/ipsw-3.1.763-darwin-x86_64-85ea04c966123431941edc1ff29ed5802cf9d526404bfcb7051dc0204e6717cf')
    digest.update(b'7zz-version\0' + sevenzip_version.encode())
    if age_recipient_sha256:
        if len(age_recipient_sha256) != 64 or any(c not in '0123456789abcdef' for c in age_recipient_sha256):
            raise ValueError('invalid SHA-256 fingerprint for the age recipient')
        digest.update(b'age-recipient-sha256\0' + bytes.fromhex(age_recipient_sha256))
    variant = '-ipad7-wifi' if p['identifier'] == 'iPad7,11' else ''
    return f"ios18-x1s{variant}-apple-v1-{p['buildid']}-{digest.hexdigest()}"


def validate(p, m):
    supported = p.get('supported_product_types', [p['identifier']])
    if (m['ProductVersion'], m['ProductBuildVersion'], m['SupportedProductTypes']) != (
            p['version'], p['buildid'], supported):
        raise ValueError('wrong IPSW')
    matches = [i for i in m['BuildIdentities']
               if i['Info']['DeviceClass'] == p['board']
               and i['Info']['RestoreBehavior'] == 'Erase']
    if len(matches) != 1:
        raise ValueError('ambiguous or missing erase identity')
    for key, path in p['components'].items():
        if matches[0]['Manifest'][key]['Info']['Path'] != path:
            raise ValueError('unexpected component: ' + key)


def local_manifest(p, path):
    with path.open('rb') as f:
        if os.fstat(f.fileno()).st_size != p['filesize']:
            raise ValueError('IPSW size mismatch')
        digest = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(block)
        if digest.hexdigest() != p['sha256sum']:
            raise ValueError('IPSW hash mismatch')
        with zipfile.ZipFile(f) as archive:
            for path in p['components'].values():
                archive.getinfo(path)
            return archive.read('BuildManifest.plist')


def remote_manifest(p):
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / 'BuildManifest.plist'
        subprocess.run([sys.executable, FETCH, dest.name, dest], check=True,
                       env=dict(os.environ, IPSW_URL=p['url'], IPSW_SIZE=str(p['filesize'])),
                       timeout=180)
        return dest.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=['22A3354', '22A3354-ipad7'], required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--remote-manifest', action='store_true')
    source.add_argument('--ipsw', type=Path)
    args = parser.parse_args()
    p = profile(args.profile)
    raw = remote_manifest(p) if args.remote_manifest else local_manifest(p, args.ipsw)
    if hashlib.sha256(raw).hexdigest() != p['manifest_sha256']:
        raise ValueError('manifest hash mismatch')
    validate(p, plistlib.loads(raw))
    print(json.dumps(dict(verified='manifest' if args.remote_manifest else 'ipsw',
                          cache_key=cache_key(p), components=p['components'],
                          build_ready=False), indent=2))


if __name__ == '__main__':
    main()
