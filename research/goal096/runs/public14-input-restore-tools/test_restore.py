"""Fictional file restoration only; no PUBLIC question body, download or model calls."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
HERE=Path(__file__).parent;s=importlib.util.spec_from_file_location('restore',HERE/'worker.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Controls(unittest.TestCase):
 def test_partial_root_preserved_and_verified_staged_tree_published(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);target=root/'public_test';target.mkdir();(target/'template').write_bytes(b'keep me')
   stage=root/'stage';stage.mkdir();(stage/'questions.jsonl').write_bytes(b'fictional opaque line\n');expected={'questions.jsonl':m.sha(stage/'questions.jsonl')}
   saved=m.publish(stage,target,expected)
   self.assertEqual((Path(saved)/'template').read_bytes(),b'keep me');self.assertTrue(m.matches(target,expected));self.assertFalse(stage.exists())
 def test_bad_stage_cannot_move_existing_root(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);target=root/'public_test';target.mkdir();(target/'template').write_bytes(b'keep me');stage=root/'stage';stage.mkdir()
   with self.assertRaises(ValueError):m.publish(stage,target,{'questions.jsonl':'a'*64})
   self.assertEqual((target/'template').read_bytes(),b'keep me');self.assertEqual(list(root.glob('public_test.preserved-*')),[])
 def test_symlink_or_extra_file_cannot_count_as_complete(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);(root/'opaque').write_bytes(b'fictional');expected={'opaque':m.sha(root/'opaque')};self.assertTrue(m.matches(root,expected))
   (root/'extra').write_bytes(b'extra');self.assertFalse(m.matches(root,expected));(root/'extra').unlink()
   (root/'alias').symlink_to(root/'opaque');self.assertFalse(m.matches(root,expected))
if __name__=='__main__':unittest.main()
