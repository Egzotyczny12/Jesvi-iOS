import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('x1s18', ROOT / 'ios18/x1s/preflight.py')
port = importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)


class X1S18Tests(unittest.TestCase):
    def setUp(self):
        self.p = port.profile('22A3354')
        self.identity = dict(Info=dict(DeviceClass='n841ap', RestoreBehavior='Erase'),
                             Manifest={k: dict(Info=dict(Path=v))
                                       for k, v in self.p['components'].items()})
        self.m = dict(ProductVersion='18.0', ProductBuildVersion='22A3354',
                      SupportedProductTypes=['iPhone11,8'], BuildIdentities=[self.identity])

    def test_isolation(self):
        with self.assertRaises(ValueError):
            port.profile('20F66')
        key = port.cache_key(self.p)
        self.assertTrue(key.startswith('ios18-x1s-apple-v1-22A3354-'))
        self.assertNotEqual(key, port.cache_key(dict(self.p, filesize=1)))
        self.assertEqual(set(self.p['components']),
                         {'OS', 'Cryptex1,SystemOS', 'Cryptex1,AppOS', 'KernelCache', 'DeviceTree'})
        self.assertEqual(len(bytes.fromhex(self.p['sha256sum'])), 32)
        self.assertEqual(len(bytes.fromhex(self.p['manifest_sha256'])), 32)

    def test_identity(self):
        port.validate(self.p, self.m)
        for override in [dict(ProductBuildVersion='20F66'), dict(SupportedProductTypes=['iPhone10,6']),
                         dict(BuildIdentities=[self.identity] * 2), dict(BuildIdentities=[])]:
            with self.assertRaises(ValueError):
                port.validate(self.p, dict(self.m, **override))
        self.identity['Info']['RestoreBehavior'] = 'Update'
        with self.assertRaises(ValueError):
            port.validate(self.p, self.m)

    def test_wrong_cryptex(self):
        self.identity['Manifest']['Cryptex1,SystemOS']['Info']['Path'] = 'old.dmg'
        with self.assertRaises(ValueError):
            port.validate(self.p, self.m)

    def test_ipad7_profile_and_cache_isolation(self):
        ipad = port.profile('22A3354-ipad7')
        identity = dict(Info=dict(DeviceClass='j171ap', RestoreBehavior='Erase'),
                        Manifest={k: dict(Info=dict(Path=v))
                                  for k, v in ipad['components'].items()})
        manifest = dict(ProductVersion='18.0', ProductBuildVersion='22A3354',
                        SupportedProductTypes=['iPad7,11', 'iPad7,12'],
                        BuildIdentities=[identity])
        port.validate(ipad, manifest)
        self.assertNotEqual(port.cache_key(self.p), port.cache_key(ipad))
        self.assertTrue(port.cache_key(ipad).startswith('ios18-x1s-ipad7-wifi-apple-v1-'))
        self.assertNotEqual(port.cache_key(ipad), port.cache_key(ipad, 'a' * 64))
        self.assertNotEqual(port.cache_key(ipad, 'a' * 64, '7-Zip 25.01'),
                            port.cache_key(ipad, 'a' * 64, '7-Zip 26.06'))
        self.assertEqual(self.p['identifier'], 'iPhone11,8')
        self.assertEqual(ipad['identifier'], 'iPad7,11')
        self.assertEqual(ipad['board'], 'j171ap')

    def test_local_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.zip'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('BuildManifest.plist', b'fixture')
                for name in self.p['components'].values():
                    archive.writestr(name, b'test')
            p = dict(self.p, filesize=path.stat().st_size,
                     sha256sum=hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(port.local_manifest(p, path), b'fixture')
            with self.assertRaises(ValueError):
                port.local_manifest(dict(p, sha256sum='0' * 64), path)
            with self.assertRaises(ValueError):
                port.local_manifest(self.p, path)
