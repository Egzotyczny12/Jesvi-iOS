from contextlib import redirect_stdout
from pathlib import Path
import io
import struct
import tempfile
import unittest

from mkidentity_ipad7 import generate


def node(properties=(), children=()):
    data = bytearray(struct.pack('<II', len(properties), len(children)))
    for name, value in properties:
        key = name.encode()[:31]
        data.extend(key + bytes(32 - len(key)))
        data.extend(struct.pack('<I', len(value)))
        data.extend(value)
        data.extend(bytes((-len(value)) & 3))
    for child in children:
        data.extend(child)
    return bytes(data)


class IPad7IdentityTests(unittest.TestCase):
    def test_only_real_root_and_product_fields_are_emitted(self):
        product = node((('name', b'product\0'), ('model', b'iPad7,11\0')))
        tree = node((('name', b'root\0'),), (product,))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'DeviceTree.j171ap.bin'
            path.write_bytes(tree)
            output = io.StringIO()
            with redirect_stdout(output):
                generate(path)
        result = output.getvalue()
        self.assertIn('identity_root', result)
        self.assertIn('identity_product', result)
        self.assertNotIn('identity_haptics', result)
        self.assertNotIn('identity_camera', result)

    def test_missing_product_node_is_rejected(self):
        tree = node((('name', b'root\0'),))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'tree.bin'
            path.write_bytes(tree)
            with self.assertRaisesRegex(ValueError, 'no /product node'):
                generate(path)


if __name__ == '__main__':
    unittest.main()
