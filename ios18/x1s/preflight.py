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


def profile(build):
    if build != '22A3354':
        raise ValueError('unsupported x1s iOS 18 build')
    p = json.loads((HERE / (build + '.json')).read_text())
    if (p['device'], p['buildid'], p['version'], p['identifier'], p['board']) != (
            'x1s', build, '18.0', 'iPhone11,8', 'n841ap'):
        raise ValueError('unexpected reference identity')
    return p


def cache_key(p):
    digest = hashlib.sha256(json.dumps(p, sort_keys=True).encode())
    for path in (Path(__file__), FETCH):
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return f"ios18-x1s-apple-v1-{p['buildid']}-{digest.hexdigest()}"


def validate(p, m):
    if (m['ProductVersion'], m['ProductBuildVersion'], m['SupportedProductTypes']) != (
            p['version'], p['buildid'], [p['identifier']]):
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
    parser.add_argument('--build', choices=['22A3354'], required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--remote-manifest', action='store_true')
    source.add_argument('--ipsw', type=Path)
    args = parser.parse_args()
    p = profile(args.build)
    raw = remote_manifest(p) if args.remote_manifest else local_manifest(p, args.ipsw)
    if hashlib.sha256(raw).hexdigest() != p['manifest_sha256']:
        raise ValueError('manifest hash mismatch')
    validate(p, plistlib.loads(raw))
    print(json.dumps(dict(verified='manifest' if args.remote_manifest else 'ipsw',
                          cache_key=cache_key(p), components=p['components'],
                          build_ready=False), indent=2))


if __name__ == '__main__':
    main()
