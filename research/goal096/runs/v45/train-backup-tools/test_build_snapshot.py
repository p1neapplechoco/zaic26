import ast,copy,hashlib,importlib.util,json
from pathlib import Path
import pytest
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('train_snapshot_builder',HERE/'build_snapshot.py');b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
def data(x):return (json.dumps(x,ensure_ascii=False)+'\n').encode()
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
@pytest.fixture
def case():
 commands=(HERE.parent/'train-evaluation-tools/COMMANDS.json').read_bytes();argv=json.loads(commands)['inference_argv']
 pf=(HERE.parent/'train-native-preparation/preflight.json').read_bytes();p=json.loads(pf);before=copy.deepcopy(p['frozen_artifacts']);run='/marimo/goal096-train-evaluation-v45/run-v1';before['fixed'][run+'/runtime-before.json']='f'*64
 q=[digest({'fictional':i}) for i in range(3000)]
 contract={'source_freeze_sha256':p['source_freeze_sha256'],'raw_manifest_sha256':'a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7','runner_sha256':'37771a8566bade4910d1964a6aebc624c37521c0bf41bc6e6e255f4525d4fc67','scorer_sha256':'e0859b820c10dee2af4e55ea6142f3b0b6df37c8c1015db9105ea7b88730b7e2','questions_sha256':'b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1','reference_sha256':'0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d','frozen_artifacts':before,'infra_retry_passes':2,'preparation_llm_calls':0,'optimizer_updates':0,'official_references_used_only_after_all_3000_records':True,'strict_journal_before_labels':True}
 for flag,key in [('--root','root_path'),('--split','split_path'),('--work','work_path'),('--reference','reference_path'),('--raw-manifest','raw_manifest_path')]:contract[key]=argv[argv.index(flag)+1]
 model={'requested':'gemma-43c9d014b231-43c9d014b231','served':{'id':'gemma-43c9d014b231-43c9d014b231','root':'google/gemma-4-12B-it','parent':None},'revision':'43c9d014b231474fa7212dbb48a762566c2b255d','tokenizer_revision':'43c9d014b231474fa7212dbb48a762566c2b255d'}
 m={'full_train':contract,'model':model,'questions':list(q),'config':p['config'],'examples':'5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'};m['run_id']=digest(m)
 return {'launch':{'pid':12345,'pgid':12345,'start_ticks':67890,'argv':argv},'manifest':m,'pf':pf,'commands':commands,'question_hashes':q}
def make(case):
 return b.make_pins(data(case['launch']),data(case['manifest']),case['pf'],case['commands'],question_hashes=case['question_hashes'],launch_path='/marimo/goal096-train-evaluation-v45/launch.json',preflight_path='/marimo/goal096-train-evaluation-v45/preflight.json',snapshot_root='/marimo/goal096-train-evaluation-v45/remote-checkpoints-v1')
def test_actual_preflight_shape_and_minimal_process_launch(case):
 pf=json.loads(case['pf']);assert 'workers' not in pf and 'semantic_version' not in pf
 pins=make(case);assert pins['preflight_sha256']=='590f87325560733a69a8776a6789cecb865e678e3928d61d5934743a9bf60511';assert pins['run_id']==case['manifest']['run_id'];assert set(pins['metadata'])=={'launch.json','preflight.json','source-freeze.json','candidate-config.json','preparation.json','service-launch.json','splits.json'};assert pins['reference'] not in pins['metadata'].values()
def test_rendered_helper_is_self_contained_top_level_async(case):
 pins=make(case);code=b.render(pins);ast.parse(code);compile(code,'snapshot_train.py','exec',flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
 assert (HERE/'core.py').read_text() in code and 'TRAIN3000_CHECKPOINT=' in code and 'mo' in code
 assert "['reference']" not in code.split('PINS = ',1)[1].split('guards = ',1)[1]
@pytest.mark.parametrize('mutation',['workers','extra_flag','model','run_digest','q_order','runtime_extra','source','pid','PF','commands'])
def test_changed_launch_manifest_or_pf_rejected(case,mutation):
 x=copy.deepcopy(case)
 if mutation=='workers':x['launch']['argv'][x['launch']['argv'].index('--workers')+1]='1'
 elif mutation=='extra_flag':x['launch']['argv']+=['--check-inputs']
 elif mutation=='model':x['manifest']['model']['served']['parent']='adapter'
 elif mutation=='run_digest':x['manifest']['run_id']='0'*64
 elif mutation=='q_order':x['manifest']['questions'].reverse()
 elif mutation=='runtime_extra':x['manifest']['full_train']['frozen_artifacts']['fixed']['/marimo/unreviewed']='a'*64
 elif mutation=='source':x['manifest']['full_train']['source_freeze_sha256']='b'*64
 elif mutation=='pid':x['launch']['pid']=True
 elif mutation=='PF':x['pf']=x['pf']+b' '
 else:x['commands']=x['commands']+b' '
 if mutation not in ['run_digest','workers','extra_flag','pid','PF','commands']:x['manifest']['run_id']=digest({k:v for k,v in x['manifest'].items() if k!='run_id'})
 with pytest.raises(ValueError):make(x)
def test_explicit_remote_paths_refuse_parent_escape(case):
 with pytest.raises(ValueError):b.make_pins(data(case['launch']),data(case['manifest']),case['pf'],case['commands'],question_hashes=case['question_hashes'],launch_path='/marimo/x/../launch.json',preflight_path='/marimo/pf.json',snapshot_root='/marimo/goal096-train-evaluation-v45/remote-checkpoints-v1')

def test_cli_generates_pinned_helper_without_executing_it(case,tmp_path,monkeypatch,capsys):
 import sys
 questions=HERE.parents[4]/'data/train/questions.jsonl';qdata=questions.read_bytes();assert hashlib.sha256(qdata).hexdigest()=='b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1'
 x=copy.deepcopy(case);x['manifest']['questions']=[digest({k:q[k] for k in ['id','business_id','question','as_of_date']}) for q in b.c.rows(qdata)];x['manifest']['run_id']=digest({k:v for k,v in x['manifest'].items() if k!='run_id'})
 inputs={'launch':data(x['launch']),'manifest':data(x['manifest']),'preflight':x['pf']};argv=['build_snapshot.py']
 for name,payload in inputs.items():
  file=tmp_path/(name+'.json');file.write_bytes(payload);argv+=['--'+name,str(file),'--'+name+'-sha256',hashlib.sha256(payload).hexdigest()]
 out=tmp_path/'generated';argv+=['--launch-remote-path','/marimo/goal096-train-evaluation-v45/launch.json','--preflight-remote-path','/marimo/goal096-train-evaluation-v45/preflight.json','--snapshot-root','/marimo/goal096-train-evaluation-v45/remote-checkpoints-v1','--output',str(out)]
 monkeypatch.setattr(sys,'argv',argv);b.main();proof=json.loads(capsys.readouterr().out)
 assert {f.name for f in out.iterdir()}=={'identity.json','snapshot_train.py','HELPER_PINS.json'}
 assert proof['model_calls']==proof['remote_calls']==0 and proof['reference_contents_opened'] is False
 assert proof['snapshot_sha256']==hashlib.sha256((out/'snapshot_train.py').read_bytes()).hexdigest()
 assert json.loads((out/'identity.json').read_bytes())['run_id']==x['manifest']['run_id']
