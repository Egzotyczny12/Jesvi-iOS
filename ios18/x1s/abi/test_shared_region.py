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
