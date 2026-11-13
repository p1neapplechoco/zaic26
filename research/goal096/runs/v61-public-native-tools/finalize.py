"""Local identity assembly only; no remote action, source imports or process launch."""
import argparse,ast,hashlib,json,types
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE='/marimo/goal096-v61-public-v1';SOURCE_ROOT='/marimo/goal096-v61-native-full-gate-v1/candidate'
NAMES={'source-freeze.json','candidate-config.json','raw-input-freeze.json','PREPARATION.json','PREPARATION_DEPENDENCIES.json','FULL_GATE.json','SHARED_SERVICE.json','MODEL_CARDS.json','MODEL_BEFORE_SERVICE.json','EVALUATION_RUNTIME.json'}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(name):
 p=HERE/name;m=types.ModuleType('local_'+name.replace('.','_'));m.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);return m
def finalize(metadata,out):
 metadata=Path(metadata).resolve();out=Path(out).resolve()
 assert out.parent==HERE and out.name.startswith('bound-v61-') and not out.exists()
 pins=json.loads((HERE/'PINS.json').read_bytes())
 assert all(sha(HERE/n)==p['sha256'] and (HERE/n).stat().st_size==p['bytes'] for n,p in pins.items())
 assert all((metadata/n).is_file() and not (metadata/n).is_symlink() for n in NAMES)
 values={n:json.loads((metadata/n).read_bytes()) for n in NAMES};entry=load('entry.py');derive=load('derive.py')
 full=values['FULL_GATE.json'];prep=values['PREPARATION.json']
 assert full['status']=='PASS_NATIVE_FULL_CPU_GATE' and full['candidate_name']=='V61' and full['source_freeze_sha256']==entry.SOURCE
 assert type(full['returncode']) is int and full['returncode']==0 and (full['selected_cases'],full['passed'],full['skipped'],full['failures'],full['errors'])==(4190,4177,13,0,0)
 entry.check_preparation(entry.SOURCE,prep['preparation_dependencies'],prep,values['PREPARATION_DEPENDENCIES.json'],sha(metadata/'FULL_GATE.json'))
 entry.check_service(values['SHARED_SERVICE.json'],values['MODEL_CARDS.json']);entry.check_model(values['MODEL_BEFORE_SERVICE.json'])
 assert values['SHARED_SERVICE.json']['model_proof_sha256']==sha(metadata/'MODEL_BEFORE_SERVICE.json')
 assert sha(metadata/'source-freeze.json')==entry.SOURCE and sha(metadata/'candidate-config.json')==entry.CONFIG and sha(metadata/'raw-input-freeze.json')==entry.RAW and sha(metadata/'PREPARATION_DEPENDENCIES.json')==entry.DEPENDENCIES
 b=dict(status='ACTUAL_PUBLIC_SOURCE_INFERENCE_ONLY_BINDING',source_experiment='V61',source_root=SOURCE_ROOT,split='/marimo/zaic26-v6/data/public_test',work='/marimo/goal096-v61-public14-cold-v1',out=BASE+'/run-v1',source_freeze_sha256=entry.SOURCE,config_sha256=entry.CONFIG,corpus_sha256=entry.CORPUS,question_sha256=entry.QUESTIONS,raw_manifest_sha256=entry.RAW,preparation_sha256=sha(metadata/'PREPARATION.json'),full_gate_sha256=sha(metadata/'FULL_GATE.json'),service_sha256=sha(metadata/'SHARED_SERVICE.json'),selected_model=entry.MODEL,readonly_helper=BASE+'/tools/readonly_worker.py',readonly_helper_sha256=entry.READONLY,proofs={n:dict(path=BASE+'/proofs/'+n,sha256=sha(metadata/n)) for n in sorted(NAMES)})
 entry.binding_shape(b);out.mkdir();(out/'tools').mkdir();(out/'proofs').mkdir()
 def write(path,value):
  with path.open('xb') as f:f.write(value)
 write(out/'BINDING.json',(json.dumps(b,indent=2)+'\n').encode())
 for n in NAMES:write(out/'proofs'/n,(metadata/n).read_bytes())
 text=derive.driver(HERE.parent/'v59-public-native-tools/full_public.py',sha(HERE/'entry.py'),b,sha(out/'BINDING.json'));write(out/'tools/full_public.py',text.encode())
 for n in ['entry.py','train_guard.py','runner_readiness.py','readonly_worker.py']:write(out/'tools'/n,(HERE/n).read_bytes())
 parent=HERE.parent/'v59-public-native-tools/bound-v60-v2/supervise.py';assert sha(parent)=='1fe82c67c24462bfa997de34dd6c84df740486e72bc51afd2391bb5d511b8bf9'
 supervisor=parent.read_text();needle="ROOT = Path('/marimo/goal096-v60-public-v2')";assert supervisor.count(needle)==1
 supervisor=supervisor.replace(needle,'ROOT = Path('+repr(BASE)+')');ast.parse(supervisor);write(out/'supervise.py',supervisor.encode())
 argv=['/marimo/zaic26-evaluation-venv/bin/python','-B','-I',BASE+'/tools/full_public.py','--root',SOURCE_ROOT,'--split',b['split'],'--work',b['work'],'--out',b['out'],'--workers','32','--server-max-num-seqs','48','--infra-retries','2']
 commands=dict(check_inputs_argv=argv+['--check-inputs'],inference_argv=argv,environment=dict(PYTHONDONTWRITEBYTECODE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',MODEL_REVISION=entry.REVISION,TOKENIZER_REVISION=entry.REVISION))
 write(out/'DEPLOY_COMMANDS.json',(json.dumps(commands,indent=2)+'\n').encode())
 files={p.relative_to(out).as_posix():dict(bytes=p.stat().st_size,sha256=sha(p)) for p in out.rglob('*') if p.is_file()}
 proof=dict(status='FINALIZED_LOCAL_V61_IDENTITIES_REQUIRES_ROOT_NATIVE_PREFLIGHT',native_base=BASE,binding_sha256=sha(out/'BINDING.json'),files=files,source_freeze_sha256=entry.SOURCE,full_gate_sha256=b['full_gate_sha256'],preparation_sha256=b['preparation_sha256'],service_sha256=b['service_sha256'],native_preflight_claimed=False,native_or_model_calls=0)
 write(out/'DERIVATION.json',(json.dumps(proof,indent=2)+'\n').encode());return proof
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--metadata',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(finalize(a.metadata,a.output)))
