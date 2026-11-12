"""Pure fictional boundary controls; no real question/source payload, SQL, SDK or HTTP."""
import ast
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
HERE=Path(__file__).parent
s=importlib.util.spec_from_file_location('runtime',HERE/'runtime.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def module(name,path):
 v=types.ModuleType(name);exec(compile(path.read_bytes(),str(path),'exec'),v.__dict__);return v
class Controls(unittest.TestCase):
 def fixture(self):
  spans=module('spans',HERE.parents[1]/'runs/clean-dev-teacher-recovery/json_spans.py')
  rows=[];lines=[]
  for i in range(1808):
   val=i<394;q=dict(id=f'fictional-{i}',business_id=sorted(m.VAL)[i%4] if val else 'fictional-train',question='fictional input',as_of_date='2042-02-07')
   rows.append(dict(id=q['id'],business_id=q['business_id'],fold='validation' if val else 'train',protected_ID=i<22,question_sha256=m.sha(__file__) if not val else __import__('hashlib').sha256(json.dumps(q,sort_keys=True).encode()).hexdigest()))
   lines.append(json.dumps(q) if val else '{"id":'+json.dumps(q['id'])+',"opaque":INVALID_UNSELECTED_BODY}')
  digest=lambda q:__import__('hashlib').sha256(json.dumps(q,sort_keys=True).encode()).hexdigest()
  return rows,lines,spans,digest
 def test_only394_decoded_and_all22protected_retained(self):
  rows,lines,spans,digest=self.fixture();q=m.select_validation(lines,rows,spans,digest)
  self.assertEqual(len(q),394);self.assertEqual({x['id'] for x in q},{r['id'] for r in rows if r['fold']=='validation'})
 def test_missing_validation_and_hash_drift_rejected(self):
  rows,lines,spans,digest=self.fixture()
  with self.assertRaises(m.RuntimeAbort):m.select_validation(lines[1:],rows,spans,digest)
  rows[0]['question_sha256']='wrong'
  with self.assertRaises(m.RuntimeAbort):m.select_validation(lines,rows,spans,digest)
 def test_threadlocal_business_and_raw_write_fences(self):
  with tempfile.TemporaryDirectory() as t:
   fence=m.ValidationFence(Path(t));biz=sorted(m.VAL)[0];other=sorted(m.VAL)[1]
   with fence.scope(biz):
    fence('open',(str(m.TRAIN/'data'/biz/'source.csv'),'r',0))
    fence('open',(str(m.WORK/'sem'/(biz+'.semantic.json')),'r',0))
    with self.assertRaises(m.RuntimeAbort):fence('open',(str(m.WORK/'sem'/(other+'.semantic.json')),'r',0))
    with self.assertRaises(m.RuntimeAbort):fence('open',(str(m.TRAIN/'data'/other/'source.csv'),'r',0))
    with ThreadPoolExecutor(max_workers=1) as p:self.assertIsNone(p.submit(lambda:getattr(fence.local,'biz',None)).result())
   for event,args in [('socket.sendto',()),('subprocess.Popen',()),('os.fork',()),('open',(str(Path(t).parent/'protected'),'w',0)),('open',(str(m.TRAIN/'questions.jsonl'),'r',0))]:
    with self.subTest(event=event),self.assertRaises(m.RuntimeAbort):fence(event,args)
 def test_only_selected_chat_post_and_retry_attempts_counted(self):
  with tempfile.TemporaryDirectory() as t:
   f=m.ValidationFence(t);response=types.SimpleNamespace(read=lambda:None);delegate=types.SimpleNamespace(handle_request=lambda r:response)
   with f.scope(sorted(m.VAL)[0]):
    req=types.SimpleNamespace(method='POST',url=m.ENDPOINT)
    self.assertIs(f.forward(req,delegate),response);self.assertIs(f.forward(req,delegate),response)
    with self.assertRaises(m.RuntimeAbort):f.forward(types.SimpleNamespace(method='GET',url=m.ENDPOINT),delegate)
   self.assertEqual(f.network_calls(),2)
 def test_actual_pure_vote_closure_allowed_official_entry_blocked(self):
  source=HERE.parents[1]/'candidate-v56-grounding/src'
  evaluator=module('fictional_evaluator',source/'evaluator.py')
  tree=ast.parse((source/'plan/vote.py').read_bytes());tree.body=tree.body[1:]
  vote=types.ModuleType('fictional_vote');vote.score_single_prediction=evaluator.score_single_prediction
  exec(compile(tree,str(source/'plan/vote.py'),'exec'),vote.__dict__)
  m.fence_voting(evaluator,vote)
  for kind,answer in [('number',3),('percent',.2),('string','fictional'),('date','2042-02-07'),('boolean',True),('list',['fictional'])]:
   with self.subTest(kind=kind):self.assertTrue(vote._agree(dict(type=kind,answer=answer),dict(type=kind,answer=answer)))
  self.assertTrue(evaluator.is_number(3))
  with self.assertRaises(m.RuntimeAbort):evaluator.score_single_prediction({'type':'number','answer':3},{'type':'number','answer':3})
  with self.assertRaises(m.RuntimeAbort):evaluator.evaluate_dataset('never-opened','never-opened')
if __name__=='__main__':unittest.main()
