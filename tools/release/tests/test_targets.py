import os
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import targets  # noqa: E402
from manage import ROOT, profile  # noqa: E402


class TargetTests(unittest.TestCase):
    def test_every_target_loads_and_matches_its_install_profile(self):
        self.assertEqual(targets.names(), ['c1s', 'c2s', 'r8s', 'x1s', 'x1slte', 'y2s', 'y2slte', 'z3s'])
        for name in targets.names():
            d = profile(name)  # raises on target.conf/device.json disagreement
            self.assertEqual(d['target']['TARGET_CODENAME'], name)
            targets.bootline(d['target'])

    def test_s20_boot_line_is_the_measured_one(self):
        line = targets.bootline(targets.load('x1slte'))
        self.assertEqual(sorted(line.split()), sorted((ROOT / 'devices/exynos990/x1slte/x1slte.cmdline').read_text().split()))
        self.assertLessEqual(len(line), targets.BOOTLINE_MAX)

    def test_y2s_boot_line_matches_its_target(self):
        line = targets.bootline(targets.load('y2s'))
        self.assertEqual(sorted(line.split()),
                         sorted((ROOT / 'devices/exynos990/y2s/y2s.cmdline').read_text().split()))
        words = line.split()
        self.assertIn('cam_s20_y2s=1', words)
        self.assertIn('island=1', words)
        for word in ('touch_ts=1', 'haptic=5', 'shub=6', 'torch=3', 'wifi_pcie=4',
                     'wifi_nvram=1', 'wifi_pcie_wait=3'):
            self.assertIn(word, words)
        self.assertNotIn('softpasscode=1', words)
        self.assertLessEqual(len(line), targets.BOOTLINE_MAX)

    def test_z3s_first_boot_line(self):
        # The S20 Ultra boots the y2s image path with only the drivers known to match.
        line = targets.bootline(targets.load('z3s'))
        self.assertEqual(sorted(line.split()),
                         sorted((ROOT / 'devices/exynos990/z3s/z3s.cmdline').read_text().split()))
        words = line.split()
        for word in ('touch_ts=1', 'wifi_pcie=4', 'mali=1', 'metal=1', 'ufs_userdata_all=1', 'bms=1'):
            self.assertIn(word, words)
        for prefix in ('cam=', 'cam_s20', 'haptic=', 'shub=', 'torch=', 'softpasscode='):
            self.assertFalse([w for w in words if w.startswith(prefix)], prefix)
        self.assertLessEqual(len(line), targets.BOOTLINE_MAX)

    def test_touchid_off_without_ported_libbkdm1(self):
        import tempfile
        line = targets.bootline(targets.load('x1slte'))
        with tempfile.TemporaryDirectory() as d:
            words = targets.without_unbuilt_touchid(line, Path(d)).split()
            self.assertIn('touchid=0', words)
            self.assertNotIn('touchid=1', words)
            (Path(d) / 'sysimage/iphone8').mkdir(parents=True)
            (Path(d) / 'sysimage/iphone8/libBKDM1.dylib').write_bytes(b'')
            self.assertEqual(targets.without_unbuilt_touchid(line, Path(d)), line)

    def test_ios_data_size_window(self):
        import os
        u = 116253523968
        os.environ['JESVI_IOS_DATA_GB'] = '64'
        try:
            d = targets.data_bytes(u)
            words = targets.bootline(targets.load('x1slte'), (), d, u).split()
            self.assertEqual(d, 64000000000)
            self.assertIn('ufs_win=0:15625000', words)
            self.assertNotIn('ufs_userdata_all=1', words)
            os.environ['JESVI_IOS_DATA_GB'] = 'all'
            self.assertEqual(targets.data_bytes(u), u)
            os.environ['JESVI_IOS_DATA_GB'] = '200'
            self.assertRaises(ValueError, targets.data_bytes, u)
        finally:
            os.environ.pop('JESVI_IOS_DATA_GB', None)

    def test_optional_mods_can_be_left_out(self):
        conf = targets.load('x1slte')
        words = targets.bootline(conf, ['island']).split()
        self.assertNotIn('island=1', words)
        self.assertIn('softpasscode=1', words)

    def test_x1s_inherits_s20_hardware_without_inheriting_lte_memory_or_camera_flags(self):
        s20_5g = targets.load('x1s')
        self.assertEqual(s20_5g['TARGET_ASSERT_MODEL'], 'SM-G981B')
        self.assertEqual(s20_5g['TARGET_ASSERT_BOOTLOADER'], 'G981BXXSNHYB1')
        self.assertEqual(s20_5g['TARGET_RAM_GB'], '12')
        self.assertEqual(s20_5g['TARGET_MODEM'], '5g')
        self.assertEqual(s20_5g['TARGET_STATUS'], 'development')
        self.assertIn('x1slte', s20_5g['TARGET_PARENT_DIRS'].split())
        self.assertEqual(s20_5g['TARGET_BOARD_CONF'], 'common/devices/x1s.conf')
        self.assertIn('08427148f2f344615b0106922aefdfaea6f1269c', s20_5g['TARGET_UEFI'])
        self.assertEqual(s20_5g['TARGET_SENSORHUB'], 'bcm4773')
        self.assertEqual(s20_5g['TARGET_PANEL'].split()[0], 's6e3hab_hubble1')
        self.assertEqual(s20_5g['TARGET_CAMERA'], 's20')
        self.assertNotIn('softpasscode=1', targets.bootline(s20_5g, ['softpasscode']).split())
        line = targets.bootline(s20_5g)
        words = set(line.split())
        for word in ('wifi_pcie=4', 'wifi_nvram=1', 'wifi_pcie_wait=3', 'haptic=5',
                     'haptic_chip=cs40l25', 'shub=6', 'torch=3', 'torch_chip=s2mpb02',
                     'cam=5', 'cam_s20=1', 'touchid=1', 'island=1'):
            self.assertIn(word, words)
        self.assertNotIn('cam_s20_y2s=1', words)
        self.assertEqual(words, set(targets.bootline(targets.load('x1slte')).split()))
        self.assertEqual(s20_5g['TARGET_DISPLAY_REFRESH_RATES'], '60,120')
        self.assertEqual(sorted(words), sorted((ROOT / 'devices/exynos990/x1s/x1s.cmdline').read_text().split()))

    def test_x1s_records_live_measurements_and_first_install_layout(self):
        d = profile('x1s')
        self.assertEqual(d['models'], ['SM-G981B'])
        self.assertEqual(d['recovery_products'], ['x1s'])
        self.assertEqual(d['bootloaders'], ['G981BXXSNHYB1'])
        self.assertEqual(d['partitions']['boot'], 61865984)
        self.assertEqual(d['partitions']['recovery'], 69009408)
        self.assertEqual(d['partitions']['super'], 9437184000)
        self.assertEqual(d['partitions']['userdata'], 116253523968)
        self.assertEqual(d['layout']['system_offset'], 0)
        self.assertEqual(d['layout']['system_max_bytes'], 6243221504)
        self.assertEqual(d['layout']['log_offset'], 16 << 20)
        self.assertEqual(d['layout']['kernel_offset'], 32 << 20)
        self.assertEqual(d['layout']['root_offset'], 52 << 20)
        self.assertFalse(d['installer_validated'])
        protected = set(json.loads((ROOT / 'devices/exynos990/platform.json').read_text())['protected_partitions'])
        self.assertEqual(protected, {'efs', 'sec_efs', 'cpefs', 'nv_data', 'radio', 'modem',
                                     'cp_debug', 'nad_refer', 'bootloader', 'sboot', 'sboot2', 'blcmd'})
        self.assertTrue({'boot', 'userdata'}.isdisjoint(protected))
        from twrp_package import _partitions
        destinations = _partitions(d)
        self.assertEqual(set(destinations), {'boot', 'recovery', 'super', 'userdata'})
        self.assertTrue({'sboot', 'efs', 'sec_efs', 'nv_data'}.isdisjoint(destinations))

    def test_x1s_live_lpdump_extents_match_reported_logical_sizes(self):
        dump = json.loads((ROOT / 'devices/exynos990/x1s/lpdump.json').read_text())
        self.assertTrue(dump['observation_only'])
        self.assertEqual(dump['metadata']['version'], '10.0')
        self.assertEqual(dump['super_partition']['size_bytes'], 9437184000)
        self.assertEqual(dump['groups'][1], {'name': 'group_basic', 'max_size_bytes': 9432989696})
        for part in dump['partitions'].values():
            logical_sectors = 0
            physical_ranges = []
            for start, end, physical_start in part['extents']:
                logical_sectors += end - start + 1
                physical_ranges.append((physical_start, physical_start + end - start + 1))
            self.assertEqual(logical_sectors, part['logical_sectors'])
            self.assertEqual(logical_sectors * 512, part['logical_bytes'])
            physical_ranges.sort()
            self.assertTrue(all(left[1] <= right[0]
                                for left, right in zip(physical_ranges, physical_ranges[1:])))
            limit = dump['super_partition']['first_sector'] + dump['super_partition']['size_sectors']
            self.assertTrue(all(end <= limit for _, end in physical_ranges))
        ends = [physical_start + end - start + 1 for part in dump['partitions'].values()
                for start, end, physical_start in part['extents']]
        self.assertEqual(max(ends), dump['highest_allocated_physical_sector_exclusive'])

    def test_x1s_stock_lp_metadata_matches_live_geometry_and_restore_profile(self):
        root = ROOT / 'devices/exynos990/x1s'
        stock = json.loads((root / 'stock-lpdump.json').read_text())
        live = json.loads((root / 'lpdump.json').read_text())
        android = json.loads((root / 'android.json').read_text())
        device = json.loads((root / 'device.json').read_text())
        self.assertTrue(stock['observation_only'])
        self.assertEqual(stock['source']['firmware'], 'G981BXXSNHYB1 XEO')
        self.assertEqual(stock['pit']['partition_block_size_bytes'], 4096)
        for name in ('boot', 'recovery', 'dtbo', 'super'):
            self.assertEqual(stock['pit']['partitions'][name]['size_bytes'],
                             device['partitions'][name])
            self.assertEqual(stock['pit']['partitions'][name]['block_count'] * 4096,
                             device['partitions'][name])
        self.assertTrue(stock['pit']['partitions']['userdata']['open_ended'])
        self.assertIsNone(stock['pit']['partitions']['userdata']['size_bytes'])
        self.assertEqual(stock['super_partition']['size_bytes'], 9437184000)
        self.assertEqual(stock['sparse_image']['expanded_size_bytes'], 9437184000)
        self.assertEqual(stock['metadata']['version'], '10.0')
        self.assertEqual(stock['metadata']['table_bytes'], 464)
        self.assertEqual(stock['block_device']['first_sector'], 2048)
        self.assertEqual(stock['block_device']['alignment_bytes'], 1048576)
        self.assertEqual(stock['groups'][1], {'name': 'group_basic', 'max_size_bytes': 9432989696})
        self.assertEqual(android['android_stash_offset'], 9437184000 - (2 << 20))
        self.assertEqual(android['android_super']['metadata_max_size'], stock['metadata']['max_size_bytes'])
        self.assertEqual(android['android_super']['metadata_slots'], stock['metadata']['slots'])
        self.assertEqual(android['android_super']['logical_block_size'], 4096)
        self.assertEqual(android['android_super']['alignment'], stock['block_device']['alignment_bytes'])
        self.assertEqual(android['android_super']['first_logical_sector'], stock['block_device']['first_sector'])
        live_parts = live['partitions']
        self.assertEqual(set(stock['partitions']), set(live_parts))
        physical_ranges = []
        for name, part in stock['partitions'].items():
            self.assertEqual(part['logical_sectors'], live_parts[name]['logical_sectors'])
            self.assertEqual(part['logical_bytes'], live_parts[name]['logical_bytes'])
            sectors = 0
            for logical_start, logical_end, physical_start in part['extents']:
                self.assertEqual(logical_start, sectors)
                self.assertLess(logical_start, logical_end)
                sectors += logical_end - logical_start
                physical_ranges.append((physical_start, physical_start + logical_end - logical_start))
            self.assertEqual(sectors, part['logical_sectors'])
            self.assertEqual(sectors * 512, part['logical_bytes'])
        physical_ranges.sort()
        self.assertTrue(all(left[1] <= right[0]
                            for left, right in zip(physical_ranges, physical_ranges[1:])))
        self.assertEqual(max(end for _, end in physical_ranges),
                         stock['highest_allocated_physical_sector_exclusive'])
        self.assertLessEqual(stock['highest_allocated_physical_sector_exclusive'],
                             stock['super_partition']['first_sector'] + stock['super_partition']['size_sectors'])

    def test_x1s_live_memory_map_matches_device_tree_and_iomem(self):
        memory = json.loads((ROOT / 'devices/exynos990/x1s/memory.json').read_text())
        self.assertTrue(memory['observation_only'])
        self.assertEqual(memory['boot_facts']['ddr_size_gb'], 12)
        self.assertEqual(memory['boot_facts']['mem_total_kb'], 11167004)
        high = memory['high_memory_bank_series']
        start = int(high['start'], 16)
        stride = int(high['stride'], 16)
        size = int(high['size_each'], 16)
        end = start + high['count'] * stride
        self.assertEqual(high['count'], 20)
        self.assertEqual(stride, size)
        self.assertEqual(end, int(high['end_exclusive'], 16))
        high_iomem = memory['iomem_system_ram_inclusive'][-1]
        self.assertEqual(int(high_iomem['start'], 16), start)
        self.assertEqual(int(high_iomem['end'], 16) + 1, end)
        reservations = {r['name']: r for r in memory['reserved_memory']}
        self.assertEqual(reservations['cp_rmem']['start'], '0xF0000000')
        self.assertEqual(reservations['cp_rmem']['size'], '0x00800000')
        self.assertEqual((reservations['cp_rmem_2']['start'], reservations['cp_rmem_2']['size']),
                         ('0xD0000000', '0x04000000'))
        self.assertEqual((reservations['cp_msi_rmem']['start'], reservations['cp_msi_rmem']['size']),
                         ('0xF6200000', '0x00100000'))
        self.assertEqual(memory['zero_sized_memory_node']['usable'], False)

    def test_x1s_staging_candidate_is_aligned_and_clear_of_known_reservations(self):
        root = ROOT / 'devices/exynos990/x1s'
        memory = json.loads((root / 'memory.json').read_text())
        proposal = json.loads((root / 'boot-layout-proposal.json').read_text())
        staging = proposal['host_download_staging']
        base = int(staging['fixed_candidate_base'], 16)
        size = int(staging['size_bytes'], 16)
        end = int(staging['fixed_candidate_end_exclusive'], 16)
        alignment = int(staging['alignment_bytes'], 16)
        production = proposal['preferred_allocation']
        self.assertEqual(base % alignment, 0)
        self.assertEqual(end, base + size)
        self.assertEqual(production['method'], 'fixed reservation in Mu MemoryMapLib; loader verifies the full descriptor before use')
        self.assertEqual(production['base'], '0xE2000000')
        self.assertEqual(production['memory_type'], 'EfiBootServicesData')
        banks = [(int(r['start'], 16), int(r['start'], 16) + int(r['size'], 16))
                 for r in memory['memory_banks']]
        series = memory['high_memory_bank_series']
        banks.append((int(series['start'], 16), int(series['end_exclusive'], 16)))
        self.assertTrue(any(lo <= base and end <= hi for lo, hi in banks))
        for region in memory['reserved_memory']:
            lo, hi = int(region['start'], 16), int(region['start'], 16) + int(region['size'], 16)
            self.assertFalse(base < hi and lo < end, region['name'])
        for region in proposal['reference_uefi_ranges_checked_against_tested_staging']:
            lo, hi = int(region['start'], 16), int(region['end_exclusive'], 16)
            self.assertFalse(base < hi and lo < end, region['name'])
        self.assertLessEqual(end, int(memory['boot_facts']['framebuffer_base'], 16))
        evidence = (ROOT / 'docs/release/x1s-memory-qualification.md').read_text()
        self.assertIn('overall | **PASS**', evidence)
        self.assertIn('EfiBootServicesData', evidence)
        uefi = (ROOT / 'devices/exynos990/x1s/uefi/x1s-production.patch').read_text()
        for address, size in (('0xD0000000', '0x04000000'), ('0xF0000000', '0x00800000'),
                              ('0xF6200000', '0x00100000')):
            self.assertIn(address, uefi)
            self.assertIn(size, uefi)
        self.assertIn('0xE2000000, 0x01000000', uefi)
        self.assertNotIn('X1SMemoryProbe', uefi)

    def test_x1slte_bootshim_payload_uses_the_loader_fd_slot_not_cp_rmem(self):
        configs = [(ROOT / f'common/devices/{device}.conf').read_text()
                   for device in ('x1slte', 'x1s', 'y2s', 'z3s')]
        loader = (ROOT / 'xnuloader/loader.c').read_text()
        self.assertTrue(all('PAYLOAD_BASE=0xE8100000' in config for config in configs))
        self.assertTrue(all('PAYLOAD_MAX=0x00080000' in config for config in configs))
        self.assertIn('#define PAYLOAD_BASE        0xE8100000ULL', loader)
        mkxnuimg = (ROOT / 'xnu/mkxnuimg.py').read_text()
        self.assertIn("env_int('PAYLOAD_MAX', 0x04000000)", mkxnuimg)
        self.assertNotIn('PAYLOAD_BASE=0xF0000000', (ROOT / 'common/devices/x1slte.conf').read_text())

    def test_x1s_cp_msi_reservation_is_variant_specific(self):
        memory = (ROOT / 'xnuloader/s20_memory.h').read_text()
        build = (ROOT / 'xnuloader/build.sh').read_text()
        self.assertIn('#ifdef X1S_CP_LAYOUT', memory)
        self.assertIn('{0xf6200000ULL, 0x100000ULL}', memory)
        self.assertIn('{0xf6200000ULL, 0x1000ULL}', memory)
        self.assertIn('-DX1S_CP_LAYOUT=1', build)

    def test_y2s_reserves_cp_before_dynamic_staging(self):
        y2s_conf = (ROOT / 'common/devices/y2s.conf').read_text()
        build = (ROOT / 'tools/y2s/build-image.sh').read_text()
        loader = (ROOT / 'xnuloader/loader.c').read_text()
        candidate = (ROOT / 'xnuloader/s20_memory.h').read_text()
        self.assertIn('PAYLOAD_BASE=0xE8100000', y2s_conf)
        self.assertIn('CELLULAR_RESERVE_CP="${CELLULAR_RESERVE_CP-1}"', build)
        self.assertIn('reserve_cellular_memory()', loader)
        self.assertIn('reserve_download_buffer()', loader)
        self.assertIn('s20_memory_candidate(lo, hi, size, alignment)', candidate)
        efi_main = loader[loader.index('efi_status EFIAPI\nefi_main'):]
        self.assertLess(efi_main.index('reserve_cellular_memory()'),
                        efi_main.index('reserve_download_buffer()'))
        memory = json.loads((ROOT / 'devices/exynos990/x1s/memory.json').read_text())
        x1s_cp_msi = next(r for r in memory['reserved_memory'] if r['name'] == 'cp_msi_rmem')
        self.assertEqual(int(x1s_cp_msi['size'], 16), 0x100000)
        self.assertIn('{0xf6200000ULL, 0x1000ULL}', candidate)

    def test_note_targets_have_spen_and_others_do_not(self):
        for name in targets.names():
            self.assertEqual(targets.load(name)['TARGET_HAS_SPEN'] == 'true', name in ('c1s', 'c2s'))

    def test_unsafe_or_unknown_settings_are_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            for text in ('TARGET_NAME="$(reboot)"\n', 'TARGET_BOGUS="1"\n', 'PLATFORM_SOC="x"\n',
                         'TARGET_NAME=a b\n', 'TARGET_NAME="`id`"\n'):
                p = Path(t) / 'target.conf'
                p.write_text(text)
                with self.assertRaises(ValueError, msg=text):
                    conf = targets.read_conf(p, ('TARGET_',))
                    if set(conf) - set(targets.DEFAULTS) - set(targets.REQUIRED):
                        raise ValueError('unknown')
        with self.assertRaises(ValueError):
            targets.load('../x1slte')

    def test_mod_overlays_filters_and_customize(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t) / 'exynos990'
            (base / 'x1slte').mkdir(parents=True)
            for f in ('platform.conf',):
                (base / f).write_text((targets.PLATFORM / f).read_text())
            (base / 'x1slte/target.conf').write_text((targets.PLATFORM / 'x1slte/target.conf').read_text())
            def mod(where, name, prop='', files=()):
                m = base / where / name
                m.mkdir(parents=True)
                (m / 'module.prop').write_text(f'id={name}\nname={name}\n{prop}')
                for rel, data in files:
                    (m / rel).parent.mkdir(parents=True, exist_ok=True)
                    (m / rel).write_text(data)
                return m
            mod('patches', 'a_common', files=[('root/etc/common.txt', 'p'), ('system/etc/sys.txt', 's')])
            mod('x1slte/patches', 'b_device', files=[('root/etc/common.txt', 'device wins'),
                                                       ('customize.sh', 'echo "$TARGET_PANEL:$STAGE" > from-script\n')])
            mod('patches', 'c_spen_only', 'requires=TARGET_HAS_SPEN\n', [('root/spen', 'x')])
            mod('patches', 'd_other_phone', 'targets=c2s\n', [('root/other', 'x')])
            mod('mods', 'e_optional', files=[('root/optional', 'x')])
            off = mod('mods', 'f_off', files=[('root/off', 'x')])
            (off / 'disable').write_text('')
            with mock.patch.object(targets, 'PLATFORM', base):
                conf = targets.load('x1slte')
                dest = Path(t) / 'root'
                dest.mkdir()
                done = targets.apply(conf, 'root', dest, ['e_optional'])
                self.assertEqual(done, ['a_common', 'b_device'])
                self.assertEqual((dest / 'etc/common.txt').read_text(), 'device wins')
                self.assertEqual((dest / 'from-script').read_text().strip(), 's6e3hab:root')
                for absent in ('spen', 'other', 'optional', 'off', 'etc/sys.txt'):
                    self.assertFalse((dest / absent).exists(), absent)
                bad = mod('patches', 'g_link')
                (bad / 'root').mkdir()
                os.symlink('/etc/passwd', bad / 'root/link')
                with self.assertRaises(ValueError):
                    targets.apply(conf, 'root', dest)


if __name__ == '__main__':
    unittest.main()
