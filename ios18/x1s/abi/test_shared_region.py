from pathlib import Path
import struct
import tempfile
import unittest

from shared_region import ENTRY, MAGIC, mappings, inventory


class SharedRegionTests(unittest.TestCase):
    def test_metadata(self):
        data = bytearray(1024)
        data[:16] = MAGIC
        struct.pack_into('<II', data, 0x138, 512, 1)
        ENTRY.pack_into(data, 512, 4096, 1024, 0, 768, 4, 0, 1, 1)
        struct.pack_into('<I', data, 768, 5)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture'
            path.write_bytes(data)
            self.assertEqual(list(mappings(path)), [(4096, 5120, 5)])
            with self.assertRaises(ValueError):
                inventory(path)
            ENTRY.pack_into(data, 512, 4096, 1024, 0, 1023, 4, 0, 1, 1)
            path.write_bytes(data)
            with self.assertRaises(ValueError):
                list(mappings(path))

    def test_arm64_xnu8796_range_and_slide(self):
        data = bytearray(800)
        data[:16] = b'dyld_v1   arm64\0'
        struct.pack_into('<QQQ', data, 0xe0, 0x180000000, 0xeb9d0000, 0x20000000)
        struct.pack_into('<II', data, 0x138, 512, 1)
        ENTRY.pack_into(data, 512, 0x180000000, 0x100, 0, 704, 4, 0, 1, 1)
        struct.pack_into('<I', data, 704, 2)
        struct.pack_into('<II', data, 0x1c0, 768, 1)
        # A dyld_cache_image_info entry occupies 32 bytes.
        data[768:800] = bytes(32)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'dyld_shared_cache_arm64'
            path.write_bytes(data)
            result = inventory(path)
        self.assertEqual(result['architecture'], 'dyld_v1   arm64')
        self.assertEqual(result['mapped_files'], 1)
        self.assertEqual(result['cache_files'], 1)
        self.assertEqual(result['mappings'], 1)
        self.assertEqual(result['slide_versions'], {2: 1})
        self.assertEqual(result['end_exclusive'], '0x26b9d0000')
        self.assertFalse(result['fits_shared_region_8796'])
