import unittest

from guard import validate


class UserlandGuardTests(unittest.TestCase):
    def test_all_legacy_injection_sources_are_disabled(self):
        profile = validate()
        self.assertEqual(profile['injection_libraries'], [])
        self.assertFalse(profile['softpasscode'])
        self.assertFalse(profile['dynamic_island'])
        self.assertFalse(profile['camera_identity'])
        self.assertFalse(profile['haptics_identity'])
        self.assertFalse(profile['camera_and_torch_boot_args'])
        self.assertFalse(profile['offset_based_20F66_hooks'])
        self.assertFalse(profile['rootfs_and_cryptex_recipe_verified'])
        self.assertEqual(profile['status'], 'image-assembly-blocked')


if __name__ == '__main__':
    unittest.main()
