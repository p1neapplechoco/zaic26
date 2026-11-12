import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
spec=importlib.util.spec_from_file_location('stage',Path(__file__).with_name('stage.py'));s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
def put(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x)+'\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class Closure(unittest.TestCase):
 def test_all_four_atomic_inventories_latest_and_tamper_rejection(self):
  with tempfile.TemporaryDirectory() as td:
   train=Path(td);ids=['fictional_%02d'%i for i in range(25)];identity={'fixture':True}
   for i in range(1,5):
    g=train/'training'/('group-%04d'%i);put(g/'state.pt',{'opaque_fixture':True});put(g/'adapter/adapter_config.json',{'r':8});(g/'adapter/adapter_model.safetensors').write_bytes(b'fictional')
    files={p.name:sha(p) for p in (g/'adapter').iterdir()};put(g/'adapter/adapter_identity.json',{'identity':identity,'metrics':{'completed_groups':i},'files':files})
    put(g/'checkpoint.json',{'identity':identity,'next_group':i,'files':{str(p.relative_to(g)):sha(p) for p in g.rglob('*') if p.is_file()}})
   put(train/'training/latest.json',{'checkpoint':str(g),'checkpoint_sha256':sha(g/'checkpoint.json'),'next_group':4})
   report={'status':'RAW25_ONE_EPOCH_COMPLETE_QUALITY_UNMEASURED','identity':identity,'optimizer_steps_total':4,'optimizer_steps_this_invocation':4,'completed_teacher_ids':ids,'history':[{'group':i+1,'size':n,'seed':20261111+i} for i,n in enumerate([8,8,8,1])],'last_checkpoint':str(g),'frozen_inputs_unchanged':True,'evidence_tiers':{'independent_raw_recalculation':5,'semantic_source_binding_plus_TRAIN_reference':20},'labels_used':True,'accepted_train':25,'cohort_denominator':128,'quarantined':103,'quality_measured':False}
   put(train/'TRAINING_COMPLETE.json',report)
   result=s.checkpoints(train,ids,identity);self.assertEqual(len(result['groups']),4)
   (train/'training/group-0002/state.pt').write_bytes(b'corrupted')
   with self.assertRaises(ValueError):s.checkpoints(train,ids,identity)
if __name__=='__main__':unittest.main()
