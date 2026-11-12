"""Fictional durable-prefix tests; no real PUBLIC bodies, credentials or upload."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/'v56-public-backup-tools/bound-v1'
def module(name):
 p=HERE/(name+'.py');assert p.exists(),name+' missing';s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class Controls(unittest.TestCase):
 def test_archive_prefix_and_reopen_functions_stay_exact_executed_AST(self):
  d=module('derive');source=d.core(PARENT/'core.py',HERE/'overrides.py');before=ast.parse((PARENT/'core.py').read_bytes());after=ast.parse(source)
  for name in d.KEEP:
   a=next(n for n in before.body if isinstance(n,ast.FunctionDef) and n.name==name);b=next(n for n in after.body if isinstance(n,ast.FunctionDef) and n.name==name)
   with self.subTest(name=name):self.assertEqual(ast.dump(a),ast.dump(b))
 def test_cadence_starts20_then_every50_and_always_preserves_exit(self):
  d=module('derive');ns={'__name__':'fictional_watch','__file__':str(HERE/'watch.py')};exec(compile(d.watch(PARENT/'watch.py'),'<fictional>','exec'),ns)
  self.assertFalse(ns['due'](0,-1,False));self.assertFalse(ns['due'](19,-1,False));self.assertTrue(ns['due'](20,-1,False));self.assertFalse(ns['due'](69,20,False));self.assertTrue(ns['due'](70,20,False));self.assertTrue(ns['due'](3,-1,True));self.assertTrue(ns['due'](3,-1,False,True))
 def test_source_snapshot_only_complete_newlines_and_keeps_tail(self):
  d=module('derive');ns={'__name__':'fictional_core'};exec(compile(d.core(PARENT/'core.py',HERE/'overrides.py'),'<fictional>','exec'),ns)
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'journal';data=b'{"id":"fictional"}\n{"partial":';p.write_bytes(data);prefix,tail=ns['stable_prefix'](p)
   self.assertEqual(prefix,b'{"id":"fictional"}\n');self.assertEqual(tail,len(b'{"partial":'));self.assertEqual(p.read_bytes(),data)
 def test_pending_identity_or_old_historical_pins_never_configure(self):
  d=module('derive');ns={'__name__':'fictional_core'};exec(compile(d.core(PARENT/'core.py',HERE/'overrides.py'),'<fictional>','exec'),ns)
  with self.assertRaises(ValueError):ns['configure']({'status':'PENDING'})
if __name__=='__main__':unittest.main()
