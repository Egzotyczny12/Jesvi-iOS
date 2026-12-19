"""Pack/unpack a content-verified, age-encrypted iPad7 Apple-input cache."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile

PROFILE = '22A3354-ipad7'
PREFIX = 'ios18-x1s-ipad7-wifi-apple-v1-22A3354-'
MANIFEST = 'ios18-cache-manifest.json'
REQUIRED = (
    'build-inputs/DeviceTree.j171ap.im4p',
    'build-inputs/kernelcache.release.ipad7c',
    'system/usr/lib/dyld',
    'system/sbin/launchd',
    'cache/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64',
)


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(4 << 20), b''):
            h.update(block)
    return h.hexdigest()


def safe_rel(name):
    path = PurePosixPath(name)
    parts = tuple(part for part in path.parts if part not in ('', '.'))
    if path.is_absolute() or not parts or '..' in parts:
        raise ValueError(f'unsafe archive path: {name!r}')
    return Path(*parts)


def safe_link(rel, target):
    link = PurePosixPath(target)
    if link.is_absolute():
        raise ValueError(f'absolute symlink target: {target!r}')
    depth = len(PurePosixPath(rel).parent.parts)
    for part in link.parts:
        if part in ('', '.'):
            continue
        if part == '..':
            depth -= 1
            if depth < 0:
                raise ValueError(f'symlink escapes cache root: {rel} -> {target}')
        else:
            depth += 1


def make_manifest(root, key):
    if not key.startswith(PREFIX):
        raise ValueError('cache key is not the isolated iPad7 key')
    rows = []
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root).as_posix()
        if rel == MANIFEST:
            continue
        if path.is_symlink():
            target = os.readlink(path)
            safe_link(rel, target)
            rows.append({'path': rel, 'kind': 'symlink', 'target': target})
        elif path.is_file():
            if not path.stat().st_size:
                raise ValueError(f'empty Apple input: {rel}')
            rows.append({'path': rel, 'kind': 'file', 'size': path.stat().st_size, 'sha256': sha256(path)})
        elif not path.is_dir():
            raise ValueError(f'unsupported filesystem entry: {rel}')
    names = {row['path'] for row in rows if row['kind'] == 'file'}
    missing = sorted(set(REQUIRED) - names)
    if missing:
        raise ValueError('cache is missing required iPad7 inputs: ' + ', '.join(missing))
    return {'schema': 1, 'profile': PROFILE, 'cache_key': key, 'files': rows}


def verify_manifest(root, key):
    manifest_path = root / MANIFEST
    manifest = json.loads(manifest_path.read_text())
    if manifest.get('schema') != 1 or manifest.get('profile') != PROFILE or manifest.get('cache_key') != key:
        raise ValueError('encrypted cache manifest profile/key mismatch')
    for row in manifest.get('files', []):
        rel = safe_rel(row['path'])
        path = root / rel
        if row['kind'] == 'file':
            if not path.is_file() or path.is_symlink() or path.stat().st_size != row['size'] or sha256(path) != row['sha256']:
                raise ValueError(f'cached Apple input failed SHA-256 verification: {rel}')
        elif row['kind'] == 'symlink':
            safe_link(rel.as_posix(), row['target'])
            if not path.is_symlink() or os.readlink(path) != row['target']:
                raise ValueError(f'cached Apple input symlink mismatch: {rel}')
        else:
            raise ValueError(f'unknown cache entry kind: {row.get("kind")}')
    listed = {row['path'] for row in manifest.get('files', [])}
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() or p.is_symlink()}
    actual.discard(MANIFEST)
    if actual != listed:
        raise ValueError('cache contents differ from the encrypted manifest')
    missing = sorted(set(REQUIRED) - {row['path'] for row in manifest['files'] if row['kind'] == 'file'})
    if missing:
        raise ValueError('encrypted cache lacks required iPad7 inputs: ' + ', '.join(missing))
    return manifest


def recipient(identity):
    result = subprocess.run(['age-keygen', '-y'], input=identity.read_bytes(),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    value = result.stdout.decode().strip()
    if not value.startswith('age1'):
        raise ValueError('IOS18_X1S_APPLE_AGE_KEY did not produce an age recipient')
    return value


def pack(root, archive, identity, key):
    root = root.resolve()
    if not root.is_dir() or root.is_symlink():
        raise ValueError('input cache root must be a real directory')
    manifest = make_manifest(root, key)
    (root / MANIFEST).write_text(json.dumps(manifest, sort_keys=True, indent=2) + '\n')
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        tar_path = Path(tmp) / 'apple-inputs.tar.gz'
        with tarfile.open(tar_path, 'w:gz') as tar:
            tar.add(root, arcname='.')
        subprocess.run(['age', '-r', recipient(identity), '-o', str(archive), str(tar_path)], check=True)


def unpack(archive, dest, identity, key):
    if not key.startswith(PREFIX):
        raise ValueError('cache key is not the isolated iPad7 key')
    dest = dest.resolve()
    if dest.exists() or dest.is_symlink():
        raise ValueError('cache destination must be new')
    dest.mkdir(parents=True, mode=0o700)
    try:
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            tar_path = Path(tmp) / 'apple-inputs.tar.gz'
            subprocess.run(['age', '--decrypt', '--identity', str(identity), '--output', str(tar_path), str(archive)],
                           check=True)
            with tarfile.open(tar_path, 'r:gz') as tar:
                seen = set()
                for member in tar.getmembers():
                    if member.name in ('.', './'):
                        continue
                    rel = safe_rel(member.name)
                    rel_name = rel.as_posix()
                    if rel_name in seen:
                        raise ValueError(f'duplicate cache archive path: {rel_name}')
                    seen.add(rel_name)
                    target = dest / rel
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif member.isfile():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        src = tar.extractfile(member)
                        if src is None:
                            raise ValueError(f'cannot read archive member: {rel_name}')
                        with src, target.open('xb') as out:
                            shutil.copyfileobj(src, out)
                    elif member.issym():
                        safe_link(rel_name, member.linkname)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        os.symlink(member.linkname, target)
                    elif member.islnk():
                        source_rel = safe_rel(member.linkname)
                        source = dest / source_rel
                        if not source.is_file() or source.is_symlink():
                            raise ValueError(f'hard-link target is missing or unsafe: {member.linkname}')
                        target.parent.mkdir(parents=True, exist_ok=True)
                        os.link(source, target)
                    else:
                        raise ValueError(f'unsupported cache archive entry: {rel_name}')
        verify_manifest(dest, key)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='operation', required=True)
    for operation in ('pack', 'unpack'):
        cmd = sub.add_parser(operation)
        cmd.add_argument('--identity-file', type=Path, required=True)
        cmd.add_argument('--cache-key', required=True)
        if operation == 'pack':
            cmd.add_argument('--root', type=Path, required=True)
            cmd.add_argument('--archive', type=Path, required=True)
        else:
            cmd.add_argument('--archive', type=Path, required=True)
            cmd.add_argument('--destination', type=Path, required=True)
    args = ap.parse_args()
    if not args.identity_file.is_file():
        ap.error('age identity file is missing')
    if args.operation == 'pack':
        pack(args.root, args.archive, args.identity_file, args.cache_key)
    else:
        unpack(args.archive, args.destination, args.identity_file, args.cache_key)


if __name__ == '__main__':
    main()
