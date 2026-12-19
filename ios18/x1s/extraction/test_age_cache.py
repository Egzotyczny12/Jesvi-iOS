import json
from pathlib import Path
import tempfile
import unittest

from age_cache import MANIFEST, make_manifest, safe_link, verify_manifest


class AgeCacheTests(unittest.TestCase):
    def populate(self, root):
        for name in (
            'build-inputs/DeviceTree.j171ap.im4p', 'build-inputs/kernelcache.release.ipad7c',
            'system/usr/lib/dyld', 'system/sbin/launchd',
            'cache/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64',
        ):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())

    def test_manifest_binds_exact_profile_key_and_hashes(self):
        key = 'ios18-x1s-ipad7-wifi-apple-v1-22A3354-test'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.populate(root)
            data = make_manifest(root, key)
            (root / MANIFEST).write_text(json.dumps(data))
            verified = verify_manifest(root, key)
            self.assertEqual(verified['profile'], '22A3354-ipad7')
            (root / 'system/sbin/launchd').write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                verify_manifest(root, key)

    def test_rejects_other_profile_cache_key_and_path_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                make_manifest(Path(tmp), 'ios18-x1s-apple-v1-22A3354-xr')
        for name in ('../../outside', '/absolute', '../../../outside'):
            with self.assertRaises(ValueError):
                safe_link('folder/file', name)


if __name__ == '__main__':
    unittest.main()
