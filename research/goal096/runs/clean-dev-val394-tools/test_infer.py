"""Fictional validation-driver controls: no source, model, DB or label calls."""
from contextlib import contextmanager
from datetime import date,datetime
from decimal import Decimal
import ast
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
import zlib

HERE=Path(__file__).parent
spec=importlib.util.spec_from_file_location('val_infer',HERE/'infer.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Controls(unittest.TestCase):
 def context(self,fail=False,direct=False):
  q=dict(id='fictional-q',business_id='fictional-shop',as_of_date='2042-02-07',question='fictional input')
  attempt=dict(attempt_index=0,mode='initial',thinking=True,requested_max_tokens=4096,temperature=.6,output_mode='json_schema',message_hash='a'*64,schema_hash='b'*64,sample_index=0,seed=zlib.crc32(b'fictional-q|0'))
  calls=[]
  class Pipe:
   def solve(self,*args):
    calls.append(args)
    if fail:raise RuntimeError('fictional failure')
    return dict(id=q['id'],business_id=q['business_id'],prediction={'type':'number','answer':3},status='source_plan' if direct else 'quorum',samples=[] if direct else [dict(i=0,attempts=[attempt],sql=[dict(rows=[[date(2042,2,7),Decimal('9007199254740993.01')]])])],source_plan={'sql':[[datetime(2042,2,7,4,2)]]} if direct else None)
  @contextmanager
  def scope(biz):
   self.assertEqual(biz,q['business_id']);yield
  cfg=types.SimpleNamespace(n_samples=3,temperature=.6,max_repairs=2,thinking=True,max_tokens=4096)
  return q,types.SimpleNamespace(pipeline=Pipe(),cfg=cfg,scope=scope,initial_captures={q['id']:{'id':q['id'],'attempt':attempt,'request_sha256':'c'*64,'request_file':'requests/fictional.json'}}),calls
 def test_actual_solve_signature_and_fixed_params(self):
  q,ctx,calls=self.context();row=m.run_context(ctx,q,'run')
  self.assertEqual(calls,[(q,ctx.cfg,{},3,.6)]);self.assertEqual(row['run_id'],'run');self.assertTrue(row['initial_request_parity']['matched'])
 def test_nested_trace_values_lossless_and_strict(self):
  q,ctx,_=self.context();row=m.run_context(ctx,q,'run');parsed=json.loads(m.serialize_solve(row))
  self.assertEqual(parsed['samples'][0]['sql'][0]['rows'][0],['2042-02-07','9007199254740993.01'])
  self.assertIsInstance(row['samples'][0]['sql'][0]['rows'][0][0],date)
  row['prediction']['answer']=Decimal('3.01')
  with self.assertRaises(TypeError):m.serialize_solve(row)
 def test_direct_source_no_sample_route_preserved(self):
  q,ctx,_=self.context(direct=True);row=m.run_context(ctx,q,'run')
  self.assertEqual(row['initial_request_parity']['route'],'source_path_no_generation');self.assertEqual(row['samples'],[])
  self.assertEqual(json.loads(m.serialize_solve(row))['source_plan']['sql'],[['2042-02-07 04:02:00']])
 def test_worker_failure_stays_denominator(self):
  q,ctx,_=self.context(fail=True);row=m.run_context(ctx,q,'run')
  self.assertEqual(row['id'],q['id']);self.assertIsNone(row['prediction']);self.assertEqual(row['status'],'inference_error');self.assertFalse(row['resampled'])
 def test_changed_initial_prompt_rejected(self):
  q,ctx,_=self.context();ctx.initial_captures[q['id']]['attempt']=dict(ctx.initial_captures[q['id']]['attempt'],message_hash='x'*64)
  row=m.run_context(ctx,q,'run');self.assertEqual(row['status'],'inference_error');self.assertEqual(row['error_type'],'ValueError')
 def test_all394_and_protected22_not_filtered(self):
  rows=[dict(id=f'fictional-{i}',business_id=['biz_112','biz_113','biz_127','biz_130'][i%4],fold='validation',protected_ID=i<22) for i in range(394)]
  self.assertEqual(m.validate_universe(rows,rows)['protected_IDs'],22)
  with self.assertRaises(ValueError):m.validate_universe(rows[:-1],rows)
 def test_serialization_failure_becomes_row(self):
  q,ctx,_=self.context();original=ctx.pipeline.solve
  def bad(*a):
   row=original(*a);row['prediction']['answer']=date(2042,2,7);return row
  ctx.pipeline.solve=bad
  self.assertEqual(m.run_context(ctx,q,'run')['status'],'inference_error')
 def test_preflight_calls_existing_frozen_pipeline_api(self):
  source=HERE.parents[1]/'candidate-v56-grounding/src/plan/pipeline.py'
  pipeline=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.ClassDef) and n.name=='PlanPipeline')
  methods={n.name for n in pipeline.body if isinstance(n,ast.FunctionDef)}
  driver=ast.parse((HERE/'infer.py').read_text())
  pipeline_calls={n.func.attr for n in ast.walk(driver) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and ast.unparse(n.func.value)=='ctx.pipeline'}
  self.assertEqual(pipeline_calls- methods,set())
  self.assertIn('_sem_names',pipeline_calls)
 def test_bad_seed_rejected(self):
  q,ctx,_=self.context();ctx.initial_captures[q['id']]['attempt']['seed']=0
  self.assertEqual(m.run_context(ctx,q,'run')['status'],'inference_error')

if __name__=='__main__':unittest.main()
