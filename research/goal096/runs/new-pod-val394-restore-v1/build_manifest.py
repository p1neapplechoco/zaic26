"""Local receipt-only packet construction; opaque archive hashing, no QA decoding."""
import hashlib,json,tarfile
from pathlib import Path
r=Path('research/goal096');out=Path(__file__).parent

def h(p):
 with Path(p).open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()
def members(path):
 with tarfile.open(path) as t:
  ms=t.getmembers();assert len(ms)==len({m.name for m in ms}) and all(m.isfile() for m in ms)
  return {m.name:hashlib.file_digest(t.extractfile(m),'sha256').hexdigest() for m in ms}
def asset(id,receipt,name,path,destination,selected=None):
 x=json.loads((r/receipt).read_bytes());f=x['files'][name];assert h(path)==f['sha256'] and path.stat().st_size==f['bytes'];ps=members(path)
 return dict(id=id,revision=x['revision'],filename=x['prefix']+'/'+name,local_name=name,bytes=f['bytes'],sha256=f['sha256'],members=ps,selected=sorted(ps) if selected is None else selected,mappings=[[None,destination]])
cap='/marimo/goal096-clean-dev-teacher-recovery-v1';pilot='/marimo/goal096-clean-dev-raw-teacher-pilot-v1'
a=[asset('capture_tools','HF_CLEAN_DEV_FULL_INPUT_UPLOAD_RECEIPT.json','input-capture-tools.tar.gz',r/'runs/clean-dev-full-input-hf/root-redownload/input-capture-tools.tar.gz',cap),asset('capture_ledger','HF_CLEAN_DEV_FULL_INPUT_UPLOAD_RECEIPT.json','full-input-actual.tar.gz',r/'runs/clean-dev-full-input-hf/root-redownload/full-input-actual.tar.gz',cap,['out/full/CAPTURE.json']),asset('pilot_helpers','HF_RAW_ONE_ATTEMPT_UPLOAD_RECEIPT.json','raw-pilot-tools-v3.tar.gz',r/'runs/clean-dev-raw-teacher-pilot/raw-pilot-tools-v3.tar.gz',pilot)]
x=json.loads((r/'HF_V56_NATIVE_CACHE_UPLOAD_RECEIPT.json').read_bytes());f=x['files']['v56-source-proofs.tar.gz'];b=json.loads((r/'runs/v56-native-cache-backup-tools/BACKUP_INPUTS.json').read_bytes());proof={n:v['sha256'] for n,v in b['proof_files'].items()};proof.update({'tools/'+n:v for n,v in b['tool_pins'].items()});proof['tools/BACKUP_INPUTS.json']='d4141135e2049729c26802cea2d464020416807440891b385ca0b89c2c4c2c22';assert len(proof)==10
a.append(dict(id='source_proofs',revision=x['revision'],filename=x['prefix']+'/v56-source-proofs.tar.gz',local_name='v56-source-proofs.tar.gz',bytes=f['bytes'],sha256=f['sha256'],members=proof,selected=sorted(proof),mappings=[[None,'/marimo/goal096-v56-restored-source-proofs-v1']]))
old=json.loads((r/'runs/v53-recovery/TRAIN30_SOURCE_RECOVERY.json').read_bytes())['private_HF_assets']
for id,name in [('raw_restorer','restore_train_sources.py'),('raw_manifest','raw30-manifest.json')]:
 f=old['files'][name];assert h(f['local'])==f['sha256'];a.append(dict(id=id,revision=old['revision'],filename=f['repo_path'],local_name=name,bytes=f['bytes'],sha256=f['sha256']))
prep=json.loads((r/'runs/v56-native-preparation-tools/TRAIN_PREPARATION.json').read_bytes());raw=json.loads((r/'runs/v50/train-prep-review/artifacts/raw30-manifest.json').read_bytes());assert len(raw['files'])==160 and len(prep['raw_inputs_sha256'])==161
assert {n:v['sha256'] for n,v in raw['files'].items()}=={n:v for n,v in prep['raw_inputs_sha256'].items() if n!='questions.jsonl'}
first=json.loads((r/'runs/new-pod-restore-v1/MANIFEST.json').read_bytes());protected={}
for z in first['artifacts']:
 if z['id'] in ('source','source_caches'):
  for name,pin in z['members'].items():
   hits=[str(Path(root)/(name[len(prefix)+1:] if prefix else name)) for prefix,root in z['mappings'] if prefix is None or name.startswith(prefix+'/')];assert len(hits)==1;protected[hits[0]]=pin
sdk={}
with tarfile.open(r/'runs/clean-dev-raw-teacher-pilot/raw-pilot-tools-v3.tar.gz') as t:
 for name in ('input/SDK_EVIDENCE.json','input/SDK_EXTRAS_EVIDENCE.json'):
  x=json.load(t.extractfile(name));sdk.update({x['site_packages']+'/'+n:v['sha256'] for n,v in x['files'].items()})
assert len(sdk)==9
pins=json.loads((r/'runs/clean-dev-val394-tools/PINS.json').read_bytes())['files'];copies=[{'from':'/marimo/goal096-restored-repo/research/goal096/runs/clean-dev-val394-tools/'+n,'to':'/marimo/goal096-clean-dev-val394-base-v1/'+n,'sha256':pin} for n,pin in pins.items()]
c=dict(status='PINNED_ADDITIONAL_VAL394_INPUT_RESTORE_ONLY',repo_id='pineapplechoco/zaic26-molab-outputs',stage='/marimo/goal096-val394-input-restore-v1',downloads=a,raw=dict(url='https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip',sha256=raw['official_archive_sha256'],destination='/marimo/goal096-v53-recovery/train30-raw',files=prep['raw_inputs_sha256']),raw_restorer_sha256='912a9810fccdc61f132b2946725d90de51ab0565aad2f3c6d764f27f2498d738',raw_manifest_sha256='a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7',preserved_source_cache_files=protected,installed_SDK_files=sdk,identical_copies=copies,meaning=dict(validation_contexts=394,protected_validation_IDs=22,source_profile='20d/9ee/7ec; source SEM36 CACHE8; original full522-file proof preserved',unselected_TRAIN_question_or_raw_source_body_decodes=0,labels_reference_decodes=0,source_cache_execution=0,model_training_evaluation_calls=0))
(out/'MANIFEST.json').write_text(json.dumps(c,indent=2)+'\n');print('MANIFEST',h(out/'MANIFEST.json'),(out/'MANIFEST.json').stat().st_size,'members',[(z['id'],len(z.get('members',{})),len(z.get('selected',[]))) for z in a],'protected',len(protected))
