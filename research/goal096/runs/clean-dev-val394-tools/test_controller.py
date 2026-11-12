"""Fictional controller receipts and strict preflight gates only."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
HERE=Path(__file__).parent
s=importlib.util.spec_from_file_location('controller',HERE/'controller.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Controls(unittest.TestCase):
 def test_preflight_exact_actual_receipt_required(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'RESULT.json';p.write_text(json.dumps(dict(status='PREFLIGHT_SOURCE_ONLY_PASS',generation_calls=0,protected_closure=dict(unchanged=True))))
   self.assertEqual(m.check_preflight(p,m.sha(p))['generation_calls'],0)
   with self.assertRaises(ValueError):m.check_preflight(p,'f'*64)
 def test_preflight_failure_or_network_never_accepted(self):
  for status,calls,unchanged in [('FAILED_CLOSED',0,True),('PREFLIGHT_SOURCE_ONLY_PASS',1,True),('PREFLIGHT_SOURCE_ONLY_PASS',0,False)]:
   with self.subTest(status=status,calls=calls),tempfile.TemporaryDirectory() as t:
    p=Path(t)/'RESULT.json';p.write_text(json.dumps(dict(status=status,generation_calls=calls,protected_closure=dict(unchanged=unchanged))))
    with self.assertRaises(ValueError):m.check_preflight(p,m.sha(p))
 def test_preflight_process_returncode_and_package_binding(self):
  row=dict(status='PASS',mode='preflight',returncode=0,unchanged=True,result_sha256='r',pins_sha256='p')
  m.check_preflight_terminal(row,'r','p')
  for change in [dict(returncode=None),dict(returncode=1),dict(pins_sha256='old'),dict(result_sha256='other')]:
   with self.subTest(change=change),self.assertRaises(ValueError):m.check_preflight_terminal(row|change,'r','p')
 def test_child_actual_exit_and_missing_receipt_remain_failure(self):
  self.assertFalse(m.accept_child('inference',1,dict(status='TERMINAL_VAL394_BASE_INFERENCE',completed=394,protected_closure=dict(unchanged=True))))
  self.assertFalse(m.accept_child('inference',0,None))
  self.assertTrue(m.accept_child('inference',0,dict(status='TERMINAL_VAL394_BASE_INFERENCE',completed=394,protected_closure=dict(unchanged=True))))
  self.assertFalse(m.accept_child('inference',0,dict(status='TERMINAL_VAL394_BASE_INFERENCE',completed=393,protected_closure=dict(unchanged=True))))
if __name__=='__main__':unittest.main()
