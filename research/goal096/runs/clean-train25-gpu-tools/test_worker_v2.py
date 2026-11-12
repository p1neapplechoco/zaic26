"""Exact force-download receipt adapter plus unchanged inherited fictional controls."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE=Path(__file__).resolve().parent


def load(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


m=load('worker_v2',HERE/'worker_v2.py');inherited=load('old_fake_controls',HERE/'test_worker.py');inherited.m=m


class ForceDownloadControls(unittest.TestCase):
    def fixture(self,base):
        gate=inherited.baseline_fixture(base);p=Path(gate['hf_receipt']['path']);old=json.loads(p.read_bytes())
        old.update(status='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE',repo_private=True,
                   completed=394,selected_denominator=394,regular_members=4,partial_tail_bytes=0)
        old.pop('private');old.pop('all_files_redownloaded_and_sha256_verified')
        p.write_text(json.dumps(old));gate['hf_receipt']['sha256']=m.sha(p);return gate
    def test_exact_verified_private_terminal_download_is_an_accepted_durability_protocol(self):
        with tempfile.TemporaryDirectory() as t:
            gate=self.fixture(Path(t))
            try:result=m.check_baseline(gate)
            except ValueError as e:self.fail('actual force-download protocol was rejected: '+str(e))
            self.assertEqual(result['completed'],394)
    def test_pending_partial_nonprivate_or_wrong_archive_cannot_grant_durability(self):
        for key,value in [('status','pending'),('repo_private',False),('completed',393),('partial_tail_bytes',1),('regular_members',3)]:
            with tempfile.TemporaryDirectory() as t:
                gate=self.fixture(Path(t));p=Path(gate['hf_receipt']['path']);v=json.loads(p.read_bytes());v[key]=value;p.write_text(json.dumps(v));gate['hf_receipt']['sha256']=m.sha(p)
                with self.subTest(key=key),self.assertRaises(ValueError):m.check_baseline(gate)


if __name__=='__main__':
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(inherited.Controls),unittest.defaultTestLoader.loadTestsFromTestCase(ForceDownloadControls)])
    result=unittest.TextTestRunner().run(suite);raise SystemExit(not result.wasSuccessful())
