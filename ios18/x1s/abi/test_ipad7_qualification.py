import json
from pathlib import Path
import unittest


HERE = Path(__file__).parent


class IPad7QualificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = json.loads((HERE.parent / '22A3354-ipad7.json').read_text())
        cls.cpu = json.loads((HERE / 'cpu.json').read_text())
        cls.audit = json.loads((HERE / 'ipad7-qualification.json').read_text())

    def test_isolated_ipad7_identity(self):
        self.assertEqual(self.profile['identifier'], 'iPad7,11')
        self.assertEqual(self.profile['board'], 'j171ap')
        self.assertEqual(self.profile['buildid'], '22A3354')
        self.assertEqual(self.profile['version'], '18.0')
        self.assertEqual(self.audit['ipsw']['manifest_sha256'], self.profile['manifest_sha256'])
        self.assertEqual(self.audit['ipsw']['supported_product_types'],
                         self.profile['supported_product_types'])

    def test_plain_arm64_is_cpu_compatible_without_pauth(self):
        features = set(self.cpu['features_all'])
        self.assertTrue({'lrcpc', 'asimddp', 'fphp', 'dcpop'} <= features)
        self.assertTrue({'paca', 'pacg', 'bti'}.isdisjoint(features))
        self.assertTrue(self.audit['macho']['all_have_one_arm64_slice'])
        self.assertEqual(self.audit['macho']['expected_arch'], 'arm64')
        self.assertEqual(self.audit['macho']['expected_subtype'], '0x00000000')

    def test_shared_cache_layout_is_measured_and_rejected_by_8796_limit(self):
        cache = self.audit['dyld_shared_cache']
        self.assertEqual(cache['mapped_files'], 3684)
        self.assertEqual(cache['mappings'], 68)
        self.assertEqual(cache['slide_versions'], {'2': 5})
        self.assertFalse(cache['slide_v5_present'])
        self.assertEqual(cache['size_plus_max_slide'], '0x10b9d0000')
        self.assertFalse(cache['fits_shared_region_8796'])

    def test_abi_and_graphics_findings_are_explicit(self):
        abi = self.audit['abi']
        self.assertEqual(abi['kernel_comparison']['syscalls']['519']['xnu_11215'], 'enosys')
        self.assertEqual(abi['kernel_comparison']['syscalls']['556']['condition'], 'CONFIG_COALITIONS')
        self.assertEqual(abi['kernel_comparison']['mach_trap_88']['xnu_8796'], 'kern_invalid')
        self.assertEqual(abi['graphics']['iomobileframebuffer']['ipad18_kern_SwapEnd_size'], '0x508')
        self.assertEqual(abi['graphics']['iosurface']['new_selectors'], {
            '50': 'SetDataProperty', '51': 'GetDataProperty',
            '52': 'ClearDataProperties', '54': 'SetCoreVideoBridgedKeys'})


if __name__ == '__main__':
    unittest.main()
