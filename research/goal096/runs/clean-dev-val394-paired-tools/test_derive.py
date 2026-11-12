"""Fictional source-binding controls; no data, service, model or native calls."""
import ast
import json
import tempfile
import importlib.util
from pathlib import Path
import unittest
HERE=Path(__file__).parent;s=importlib.util.spec_from_file_location('derive',HERE/'derive.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Controls(unittest.TestCase):
 def binding(self):
  return dict(status='ACTUAL_PAIR_BINDING',pair_root='/marimo/goal096-clean-dev-val394-pair-v1',base_alias='fictional-base',adapter_alias='fictional-adapter',service_receipt='/marimo/fictional/service.json',service_sha256='a'*64,service_pid=77777,service_start_ticks=88888)
 def test_pending_or_old_identity_fails_closed(self):
  b=self.binding();m.validate_binding(b)
  for patch in [dict(status='PENDING'),dict(service_pid=3089,service_start_ticks=212167),dict(service_sha256=None),dict(adapter_alias='fictional-base')]:
   with self.subTest(patch=patch),self.assertRaises(ValueError):m.validate_binding(b|patch)
 def test_two_fresh_arms_only_change_bindings(self):
  source=HERE.parent/'clean-dev-val394-tools';b=self.binding()
  for arm in ['base','adapter']:
   files=m.derive(source,b,arm)
   for name,text in files.items():ast.parse(text)
   self.assertIn("arm='"+arm+"'",files['infer.py']);self.assertNotIn('==3089',files['controller.py']);self.assertIn('==77777',files['controller.py'])
   self.assertIn(repr(b[arm+'_alias']),files['runtime.py']);self.assertIn('max_retries=2',files['runtime.py'])
   self.assertIn('ThreadPoolExecutor(max_workers=16)',files['infer.py']);self.assertIn('ctx.cfg.n_samples,ctx.cfg.temperature',files['infer.py'])
   self.assertIn('r[\'argv\']',files['controller.py'])
 def test_actual_proof_metadata_and_final_adapter_hashes(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);b=self.binding();adapter=root/'adapter';adapter.mkdir()
   def file(name,value):
    p=root/name;p.write_text(json.dumps(value));return str(p),m.sha(p)
   identity=dict(model_revision=m.REVISION,worker_sha256='dec809b083954f3ea6a9a6f0a17d0457fd58bd11020298c9edeb3cadbc9a5a8d',raw_data_sha256='7647de0de37d084603b4c6b6e66714925653f6926a3feee46c70c87ccf279067',source_freeze_sha256='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c',train_sha256='15506bc4c490cf63a61556f314cdcd727c01134b94ecb38b02f8f0077c6a2f25',manifest_sha256='fef55ba4724fcb10afbceaa64d4ccac72afecb05acd93141c96210af4d2eaf6a')
   (adapter/'adapter_model.safetensors').write_bytes(b'fictional adapter')
   (adapter/'adapter_identity.json').write_text(json.dumps(dict(identity=identity,metrics=dict(completed_groups=4),files={'adapter_model.safetensors':m.sha(adapter/'adapter_model.safetensors')})))
   b['adapter_root']=str(adapter)
   argv=['/marimo/zaic26-evaluation-venv/bin/python','-m','vllm.entrypoints.cli.main','serve',m.MODEL,'--served-model-name',b['base_alias'],'--revision',m.REVISION,'--tokenizer-revision',m.REVISION,'--port','8000','--max-model-len','32768','--max-num-seqs','48','--reasoning-parser','gemma4','--dtype','bfloat16','--max-loras','1','--max-lora-rank','8','--lora-dtype','bfloat16','--enable-prefix-caching','--enable-lora','--lora-modules',json.dumps(dict(name=b['adapter_alias'],path=str(adapter),base_model_name=b['base_alias']))]
   b['service_receipt'],b['service_sha256']=file('service.json',dict(pid=77777,start_ticks=88888,argv=argv))
   b['runtime_receipt'],b['runtime_sha256']=file('runtime.json',dict(python_prefix='/marimo/zaic26-evaluation-venv',packages=dict(torch='2.14.0+fictional',transformers='5.20.2',vllm='0.33.0',openai='3.49.0',duckdb='1.5.4')))
   b['model_cards_receipt'],b['model_cards_sha256']=file('cards.json',dict(data=[dict(id=b['base_alias'],root=m.MODEL,parent=None),dict(id=b['adapter_alias'],root=str(adapter),parent=b['base_alias'])]))
   b['training_complete'],b['training_complete_sha256']=file('training.json',dict(status='RAW25_ONE_EPOCH_COMPLETE_QUALITY_UNMEASURED',optimizer_steps_total=4,optimizer_steps_this_invocation=4,completed_teacher_ids=['fictional-'+str(i) for i in range(25)],frozen_inputs_unchanged=True,identity=identity))
   b['checkpoint_receipt'],b['checkpoint_sha256']=file('checkpoint.json',dict(next_group=4,identity=identity,files={n:m.sha(adapter/Path(n).name) for n in ['adapter/adapter_identity.json','adapter/adapter_model.safetensors']}))
   self.assertEqual(m.verify_proofs(b)['checkpoint_sha256'],b['checkpoint_sha256'])
   good=dict(b);argv[0]='/marimo/scratch-venv/bin/python';b['service_receipt'],b['service_sha256']=file('wrong-service.json',dict(pid=77777,start_ticks=88888,argv=argv))
   with self.assertRaises(ValueError):m.verify_proofs(b)
   b=good
   originals={name:(root/name).read_bytes() for name in ['training.json','checkpoint.json','adapter/adapter_identity.json']}
   for key in ['model_revision','worker_sha256','raw_data_sha256']:
    bad=identity|{key:'wrong'}
    for name in ['training.json','checkpoint.json','adapter/adapter_identity.json']:
     path=root/name;value=json.loads(originals[name]);value['identity']=bad;path.write_text(json.dumps(value))
    path=root/'checkpoint.json';value=json.loads(path.read_bytes());value['files']['adapter/adapter_identity.json']=m.sha(adapter/'adapter_identity.json');path.write_text(json.dumps(value))
    altered=b|dict(training_complete_sha256=m.sha(root/'training.json'),checkpoint_sha256=m.sha(root/'checkpoint.json'))
    with self.subTest(identity_field=key),self.assertRaises(ValueError):m.verify_proofs(altered)
    for name,data in originals.items():(root/name).write_bytes(data)
   (adapter/'adapter_model.safetensors').write_bytes(b'drift')
   with self.assertRaises(ValueError):m.verify_proofs(b)
 def test_unknown_parent_bytes_rejected(self):
  b=self.binding()
  with self.assertRaises(ValueError):m.replace_exact('changed parent','expected','replacement')
 def test_generation_and_fences_not_rewritten(self):
  files=m.derive(HERE.parent/'clean-dev-val394-tools',self.binding(),'adapter')
  before=(HERE.parent/'clean-dev-val394-tools/runtime.py').read_text()
  left=ast.parse(before);right=ast.parse(files['runtime.py'])
  for cls in ['ValidationFence','RuntimeAbort']:
   a=next(n for n in left.body if isinstance(n,ast.ClassDef) and n.name==cls);b=next(n for n in right.body if isinstance(n,ast.ClassDef) and n.name==cls)
   self.assertEqual(ast.dump(a),ast.dump(b))
if __name__=='__main__':unittest.main()
