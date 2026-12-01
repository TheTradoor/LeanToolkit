import unittest
from copy import deepcopy
from scripts import live_validation as live
from scripts.token_upgrade_fixtures import manifest
import upgrade

class LiveValidationTests(unittest.TestCase):
    def test_seed_is_reproducible_and_rounds_differ(self):
        a=live.generated_fixtures('test',1)
        self.assertEqual(a,live.generated_fixtures('test',1))
        self.assertNotEqual(a,live.generated_fixtures('test',2))
        self.assertNotEqual(a,live.generated_fixtures('other',1))

    def test_generated_expected_balances_and_rollback(self):
        for seed in ('zero','large','0123456789abcdef'):
            for number in range(1,30):
                for f in live.generated_fixtures(seed,number):
                    before=f['accounts']; after=f['expected']['accounts']
                    amount=int.from_bytes(bytes(f['data'][1:]),'little')
                    src=int.from_bytes(bytes(before[0]['data'][64:72]),'little')
                    dst=int.from_bytes(bytes(before[1]['data'][64:72]),'little')
                    if f['expected']['code']==0:
                        self.assertEqual(int.from_bytes(bytes(after[0]['data'][64:72]),'little'),src-amount)
                        self.assertEqual(int.from_bytes(bytes(after[1]['data'][64:72]),'little'),dst+amount)
                    else: self.assertEqual(before,after)
                    upgrade.validate_manifest(manifest() | {'fixtures':[f]})

    def test_fingerprint_counts_inputs_not_case_names(self):
        a=manifest()['fixtures'][0]; b=deepcopy(a); b['id']='different'
        self.assertEqual(live.fingerprint(a),live.fingerprint(b))
        b['data'][1]+=1
        self.assertNotEqual(live.fingerprint(a),live.fingerprint(b))

    def test_publisher_rejects_credential_redirection(self):
        with self.assertRaises(ValueError): live.Publisher('https://attacker.invalid','secret',None)
        with self.assertRaises(ValueError): live.Publisher('https://leantoolkit.bollish-eth.chatgpt.site/api/live/ingest',None,None)

if __name__=='__main__': unittest.main()
