from pathlib import Path
import struct
import tempfile
import unittest

from dsc_arm64 import validate
from dsc_arm64 import ARM64_MAGIC


def cache_file(path, uuid, address, subcaches=()):
    data = bytearray(0x3000)
    data[:16] = ARM64_MAGIC
    data[0x58:0x68] = uuid
    struct.pack_into('<QQQ', data, 0xe0, 0x180000000, 0x180000000, 0x20000000)
    struct.pack_into('<II', data, 0x138, 0x1200, 1)
    struct.pack_into('<II', data, 0x188, 0x300 if subcaches else 0, len(subcaches))
    struct.pack_into('<II', data, 0x1c0, 0xf50, 1)
    struct.pack_into('<QQQ', data, 0x1200, address, 0x1000, 0x2000)
    struct.pack_into('<QQII', data, 0x1218, 0x1600, 4, 0, 0)
    struct.pack_into('<I', data, 0x1600, 2)
    data[0xf50:0xf70] = bytes(32)
    for index, (sub_uuid, suffix) in enumerate(subcaches):
        pos = 0x300 + index * 56
        data[pos:pos + 16] = sub_uuid
        data[pos + 16:pos + 24] = bytes(8)
        data[pos + 24:pos + 24 + len(suffix)] = suffix.encode()
    path.write_bytes(data)


class SplitCacheTests(unittest.TestCase):
    def fixture(self, root):
        base = root / 'dyld_shared_cache_arm64'
        subs = [(i.to_bytes(16, 'little'), f'.{i}') for i in range(1, 57)]
        cache_file(base, b'P' * 16, 0x180000000, subs)
        for i, (uuid, suffix) in enumerate(subs, 1):
            cache_file(root / (base.name + suffix), uuid, 0x180000000 + i * 0x1000)
        (root / (base.name + '.symbols')).write_bytes(b'symbolication-only')
        return base

    def test_validates_57_arm64_parts_and_ignores_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = validate(self.fixture(Path(tmp)))
        self.assertEqual(result['cache_files'], 57)
        self.assertEqual(result['slide_versions'], {'2': 57})
        self.assertEqual(result['symbols_ignored'], 1)

    def test_rejects_bad_uuid(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = self.fixture(Path(tmp))
            part = Path(tmp) / (base.name + '.1')
            data = bytearray(part.read_bytes())
            data[0x58] ^= 0xff
            part.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'UUID mismatch'):
                validate(base)

    def test_rejects_unsupported_slide_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = self.fixture(Path(tmp))
            data = bytearray(base.read_bytes())
            struct.pack_into('<I', data, 0x1600, 5)
            base.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'slide info v2'):
                validate(base)


if __name__ == '__main__':
    unittest.main()
