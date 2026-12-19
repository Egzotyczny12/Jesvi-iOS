import json
from pathlib import Path
import unittest


class CpuProfile(unittest.TestCase):
    def test_native_target(self):
        here = Path(__file__).parent
        cpu = json.loads((here / 'cpu.json').read_text())
        profile = json.loads((here.parent / '22A3354.json').read_text())
        self.assertEqual(cpu['device'], profile['device'])
        self.assertEqual([n for c in cpu['clusters'] for n in c['processors']], list(range(8)))
        features = set(cpu['features_all'])
        self.assertTrue({'lrcpc', 'asimddp', 'fphp', 'dcpop'} <= features)
        self.assertEqual(set(cpu['not_advertised']), {'paca', 'pacg', 'bti'})
        self.assertTrue(features.isdisjoint(cpu['not_advertised']))
        self.assertIsNone(cpu['hardware_pauth_per_core'])
        target = cpu['target']
        self.assertEqual(target['build'], profile['buildid'])
        self.assertEqual(target['product'], profile['identifier'])
        self.assertEqual(target['boot_slices'], ['arm64e'])
        if 'paca' not in features and 'arm64' not in target['boot_slices']:
            self.assertIs(target['native_qualified'], False)
