"""Fictional backup rebind boundaries; no inference or uploader execution."""
import ast
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
HERE=Path(__file__).parent
s=importlib.util.spec_from_file_location('derive_backups',HERE/'derive_backups.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Controls(unittest.TestCase):
 def binding(self):
  return dict(status='ACTUAL_PAIRED_BACKUP_BINDING',uploader_path='/marimo/fictional/uploader.py',arms={arm:dict(model_alias='fictional-'+arm,pins_sha256='1'*64,preflight_sha256='2'*64,run_sha256='3'*64,run_id='4'*64,launch_sha256='5'*64,prefix='experiments/goal096/fictional-pair/'+arm+'/launch-fictional') for arm in ['base','adapter']})
 def module(self,arm='base'):
  text=m.derive(HERE.parent/'clean-dev-val394-tools/checkpoint.py',self.binding(),arm);v=types.ModuleType('fictional_checkpoint');exec(compile(text,'fictional_checkpoint','exec'),v.__dict__);return text,v
 def test_pending_missing_or_shared_prefix_rejected(self):
  b=self.binding();m.validate_binding(b)
  with self.assertRaises(ValueError):m.validate_binding(b|{'status':'PENDING'})
  for key in ['run_id','run_sha256','launch_sha256','pins_sha256','preflight_sha256']:
   bad=self.binding();bad['arms']['adapter'][key]=None
   with self.subTest(key=key),self.assertRaises(ValueError):m.validate_binding(bad)
  bad=self.binding();bad['arms']['adapter']['prefix']=bad['arms']['base']['prefix']
  with self.assertRaises(ValueError):m.validate_binding(bad)
 def test_complete_line_prefix_respects_arm_and_preserves_partial_tail(self):
  for arm in ['base','adapter']:
   text,v=self.module(arm)
   row=dict(id='fictional-q',business_id='fictional-biz',question_sha256='q',run_id='4'*64,arm=arm,data_version='8:36')
   data=(json.dumps(row)+'\n').encode();tail=b'{"id":"unfinished"'
   with tempfile.TemporaryDirectory() as t:
    p=Path(t)/'records.jsonl';p.write_bytes(data+tail)
    self.assertEqual(v.prefix_snapshot(p,{'fictional-q':dict(business_id='fictional-biz',question_sha256='q')},'4'*64),(data,['fictional-q'],len(tail)))
    row['arm']='adapter' if arm=='base' else 'base';p.write_text(json.dumps(row)+'\n')
    with self.assertRaises(ValueError):v.prefix_snapshot(p,{'fictional-q':dict(business_id='fictional-biz',question_sha256='q')},'4'*64)
 def test_only_declared_functions_change_and_transport_loop_preserved(self):
  parent=ast.parse((HERE.parent/'clean-dev-val394-tools/checkpoint.py').read_text())
  before={n.name:ast.dump(n) for n in parent.body if isinstance(n,ast.FunctionDef)}
  for arm in ['base','adapter']:
   text,v=self.module(arm);after={n.name:ast.dump(n) for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
   self.assertEqual({n for n in before if before[n]!=after[n]},{'prefix_snapshot','capture','upload','main'})
   self.assertIn('next_due=20',text);self.assertIn('next_due+=50',text);self.assertNotIn('kill(',text);self.assertNotIn('killpg(',text)
   self.assertEqual(v.ARM,arm);self.assertEqual(v.BASE,Path('/marimo/goal096-clean-dev-val394-pair-v1')/arm)
 def test_base_binding_does_not_require_unstarted_adapter_receipts(self):
  b=self.binding()
  for key in ['run_sha256','run_id','launch_sha256']:b['arms']['adapter'][key]=None
  m.validate_binding(b,'base')
  with self.assertRaises(ValueError):m.validate_binding(b,'adapter')
 def test_actual_run_gate_rejects_source_alias_or_launch_drift(self):
  text,v=self.module('adapter');tree=ast.parse(text)
  call=next(n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='require' and len(n.args)>1 and isinstance(n.args[1],ast.Constant) and n.args[1].value=='bound arm/model/RUN/common input identity')
  condition=compile(ast.Expression(call.args[0]),'actual_backup_run_gate','eval')
  run=dict(identity=dict(v.COMMON_IDENTITY,arm='adapter',model_alias='fictional-adapter'))
  def sha(p):return '3'*64 if p.name=='RUN.json' else '5'*64
  values=dict(BASE=v.BASE,sha=sha,RUN_SHA='3'*64,LAUNCH_SHA='5'*64,run_id='4'*64,EXPECTED_RUN_ID='4'*64,run=run,ARM='adapter',MODEL_ALIAS='fictional-adapter',COMMON_IDENTITY=v.COMMON_IDENTITY)
  self.assertTrue(eval(condition,values))
  for key in ['source_freeze_sha256','questions_sha256','config_sha256','model_alias','arm']:
   bad=dict(run,identity=run['identity']|{key:'wrong'})
   with self.subTest(key=key):self.assertFalse(eval(condition,values|dict(run=bad)))
  self.assertFalse(eval(condition,values|dict(LAUNCH_SHA='f'*64)))
 def test_generic_paired_terminal_status_is_distinct_from_old_base(self):
  text,v=self.module('adapter')
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);v.BASE=root/'base';v.CONTROL=root/'backup';v.CONTROL.mkdir()
   native=v.BASE/'out/inference';native.mkdir(parents=True);control=v.BASE/'control/inference';control.mkdir(parents=True)
   data=b'{"id":"fictional"}\n';(native/'records.jsonl').write_bytes(data)
   (control/'terminal.json').write_text(json.dumps(dict(status='PASS',returncode=0)))
   result=dict(status='TERMINAL_VAL394_PAIRED_ARM_INFERENCE',run_id='4'*64,completed=394)
   (native/'RESULT.json').write_text(json.dumps(result))
   checkpoint,stage=v.capture(data,['fictional'],0,{},True,{}, {},'4'*64)
   proof=json.loads((stage/'CHECKPOINT.json').read_bytes());self.assertTrue(proof['inference_controller_PASS']);self.assertEqual(proof['arm'],'adapter');self.assertEqual(proof['model_alias'],'fictional-adapter')
   result['status']='TERMINAL_VAL394_BASE_INFERENCE';(native/'RESULT.json').write_text(json.dumps(result))
   checkpoint,stage=v.capture(data,['fictional'],0,{},True,{}, {},'4'*64)
   self.assertFalse(json.loads((stage/'CHECKPOINT.json').read_bytes())['inference_controller_PASS'])
 def test_unknown_parent_bytes_not_rebound(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'changed.py';p.write_text('print("changed")')
   with self.assertRaises(ValueError):m.derive(p,self.binding(),'base')
if __name__=='__main__':unittest.main()
