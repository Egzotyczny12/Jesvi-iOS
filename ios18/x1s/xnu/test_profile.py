from pathlib import Path
import unittest

HERE = Path(__file__).parent
ROOT = HERE.parents[2]


class XNUProfileTests(unittest.TestCase):
    def test_isolated_patch_and_address_space_bounds(self):
        patch = (HERE / 'shared-region-ipad7.patch').read_text()
        self.assertIn('#if defined(JESVI_IOS18_IPAD7)', patch)
        self.assertIn('0x180000000ULL', patch)
        self.assertIn('0x100000000ULL', patch)
        cache_size_plus_slide = 0x10b9d0000
        region_base = 0x180000000
        region_size = 0x180000000
        pmap_guard = 0x20000000
        user_va_limit = 0xfc0000000
        self.assertLessEqual(cache_size_plus_slide, region_size)
        self.assertLessEqual(region_base + region_size + pmap_guard, user_va_limit)
        self.assertLessEqual(0x28b9cc000 - region_base, region_size)

    def test_build_scripts_reject_legacy_fallback_for_ipad7(self):
        builder = (HERE.parent / 'build-kernel.sh').read_text()
        self.assertIn('IOS_PROFILE=22A3354-ipad7', builder)
        self.assertIn('apply --check --unidiff-zero', builder)
        self.assertIn('prebuilt', (ROOT / 'xnu/xl').read_text())
        self.assertIn('prebuilt fallback is forbidden', (ROOT / 'xnu/xl').read_text())
        xl = (ROOT / 'xnu/xl').read_text()
        self.assertIn('IOS18_IPAD7_LOADER', xl)
        self.assertIn('root/cryptex image assembly is not qualified', xl)
        loader = (ROOT / 'xnuloader/build.sh').read_text()
        self.assertIn('X1S_DEVICE=1', loader)
        self.assertIn('IOS18_IPAD7_OUTPUT_DIR', loader)
        self.assertIn('isolated XNU tree', (ROOT / 'ci/build-kernel.sh').read_text())


if __name__ == '__main__':
    unittest.main()
