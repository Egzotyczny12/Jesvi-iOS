import struct
import unittest

from inventory import direct_svc, inspect


def sample(subtype):
    return struct.pack('<8I', 0xfeedfacf, 0x100000c, subtype, 2, 0, 0, 0, 0)


class InventoryTests(unittest.TestCase):
    def test_thin(self):
        for subtype, name in [(0, 'arm64'), (0x80000002, 'arm64e'), (5, 'unknown')]:
            self.assertEqual(inspect(sample(subtype))['slices'][0]['arch'], name)

    def test_fat(self):
        table = struct.pack('>II', 0xcafebabe, 2)
        for i in range(2):
            table += struct.pack('>5I', 0x100000c, i * 2, 48 + 32 * i, 32, 0)
        data = table + sample(0) + sample(2)
        self.assertEqual([x['arch'] for x in inspect(data)['slices']], ['arm64', 'arm64e'])
        for bad in (data[:-1], table + sample(0) * 2):
            with self.assertRaises(ValueError):
                inspect(bad)

    def test_cache(self):
        self.assertIn('arm64e', inspect(b'dyld_v1  arm64e\x00')['cache'])

    def test_invalid_load_commands(self):
        data = sample(0)[:16] + struct.pack('<II', 1, 8) + bytes(16)
        with self.assertRaises(ValueError):
            inspect(data)

    def test_svc(self):
        lines = ['mov x16, #-0x58', 'svc #0x80', 'mov x16, #557', 'svc #128',
                 'mov x16, #99', 'nop', 'svc #0x80', 'mov x16, #15', 'svc #0']
        self.assertEqual(direct_svc(lines), [-88, 557])
