"""Fictional committed-prefix controls; no official bodies, native or network calls."""
import importlib.util
from pathlib import Path
import pytest
HERE=Path(__file__).parent

def core():
 s=importlib.util.spec_from_file_location('checkpoint_prefix_under_test',HERE/'core.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def test_complete_prefix_and_append_stable_double_read(tmp_path,monkeypatch):
 c=core();p=tmp_path/'journal';p.write_bytes(b'{"id":1}\n{"partial":');original=c.bounded_read;calls=[]
 def read(path,*a,**kw):
  calls.append(None)
  if len(calls)==2:p.write_bytes(b'{"id":1}\n{"partial":2}\n')
  return original(path,*a,**kw)
 monkeypatch.setattr(c,'bounded_read',read)
 prefix,trimmed=c.stable_prefix(p)
 assert prefix==b'{"id":1}\n' and trimmed==11 and len(calls)==2

@pytest.mark.parametrize('change',['rewrite','truncate','replace'])
def test_committed_prefix_mutation_rejected(tmp_path,monkeypatch,change):
 c=core();p=tmp_path/'journal';p.write_bytes(b'{"id":1}\n');original=c.bounded_read;calls=[]
 def read(path,*a,**kw):
  calls.append(None)
  if len(calls)==2:
   if change=='replace':p.unlink();p.write_bytes(b'{"id":1}\n')
   else:p.write_bytes(b'{"id":2}\n' if change=='rewrite' else b'')
  return original(path,*a,**kw)
 monkeypatch.setattr(c,'bounded_read',read)
 with pytest.raises(ValueError):c.stable_prefix(p)

def test_inference_only_terminal_set_has_no_evaluation_dependency():
 c=core();assert c.TERMINAL=={'metrics.json','submission.jsonl','frozen-artifacts.after.json','runtime-after.json'}
