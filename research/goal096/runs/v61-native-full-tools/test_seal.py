"""Small fictional pin/ownership controls. No native/source evaluation or model."""
import hashlib
from pathlib import Path
import tempfile
import types
import unittest

HERE=Path(__file__).resolve().parent
seal=types.ModuleType('held_v61_seal')
seal.__file__=str(HERE/'seal.py')
exec(compile((HERE/'seal.py').read_bytes(),seal.__file__,'exec'),seal.__dict__)
sha=lambda raw:hashlib.sha256(raw).hexdigest()

class Controls(unittest.TestCase):
    def test_reviewed_source_change_is_accepted(self):
        raw=b'reviewed implementation\n'
        seal.check_payload_pin('src/plan/module.py',raw,sha(b'old\n'),{'src/plan/module.py':sha(raw)})
        with self.assertRaises(AssertionError):
            seal.check_payload_pin('src/plan/module.py',b'unreviewed\n',sha(b'old\n'),{'src/plan/module.py':sha(raw)})

    def test_unknown_source_is_not_whitelisted_by_src_prefix(self):
        with self.assertRaises(AssertionError):
            seal.check_payload_pin('src/plan/unknown.py',b'new\n',sha(b'old\n'),{})

    def test_original_tests_and_other_payload_bytes_remain_exact(self):
        for name in ['tests/test_fiction.py','scripts/fake_helper.py']:
            with self.subTest(name=name):
                seal.check_payload_pin(name,b'original\n',sha(b'original\n'),{})
                with self.assertRaises(AssertionError):
                    seal.check_payload_pin(name,b'weakened\n',sha(b'original\n'),{name:sha(b'weakened\n')})

    def test_output_overlap_and_symlink_escape_fail_before_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);work=base/'source';work.mkdir();alias=base/'alias';alias.symlink_to(work,target_is_directory=True)
            for out in [work/'new',work,base,alias/'escape']:
                with self.subTest(output=str(out)):
                    with self.assertRaises(AssertionError):seal.protect_output(out,[work])
            fresh=base/'fresh';self.assertEqual(seal.protect_output(fresh,[work]),fresh)
            self.assertFalse(fresh.exists())

    def test_expectation_hash_is_checked_before_decoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'expectations.json';p.write_bytes(b'not trusted and not JSON')
            with self.assertRaises(AssertionError):seal.load_source_expectations(p)

    def test_actual_expectation_is_source_only_and_commit_bound(self):
        a=seal.load_source_expectations(HERE/'SOURCE_EXPECTATIONS.json')
        self.assertEqual(a['candidate_commit'],'f2f12c2914129ff405a73e59c1b349904aa7429e')
        self.assertEqual(len(a['source_files']),59)
        self.assertTrue(all(n.startswith('src/') for n in a['source_files']))
        self.assertEqual(a['allowed_source_changes_from_V60'],['src/plan/delivery_quantity.py','src/plan/semantic.py'])

if __name__=='__main__':unittest.main()
