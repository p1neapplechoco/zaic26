from pathlib import Path
import hashlib,json,tarfile
R=Path(__file__).resolve().parent;S=R/'stage';P=R.parents[1]/'runs/v66-native-full-packet-v1/actual-cold-v1'
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
manifest={'status':'EXACT_RUNTIME_RAW_INPUTS_NO_ANSWERS_OR_REFERENCES','question_values_decoded':0,'reference_files_opened':0,'generation_calls':0,'datasets':{}}
for dataset,root_name,prep_name in [('train','data/train','train30'),('public','data/public_test','public14')]:
 root=Path(root_name);prep=P/prep_name/'PREPARATION.json';expected=json.loads(prep.read_bytes())['raw_inputs_sha256']
 assert len(expected)==(161 if dataset=='train' else 97) and not any('answer' in Path(n).name.casefold() for n in expected)
 archive=S/(dataset+'-raw.tar.gz')
 with tarfile.open(archive,'w:gz',compresslevel=1,dereference=True) as tf:
  for name,pin in sorted(expected.items()):
   path=root/name;assert not Path(name).is_absolute() and '..' not in Path(name).parts and path.is_file() and not path.is_symlink() and not any(p.is_symlink() for p in path.parents)
   assert sha(path)==pin;tf.add(path,arcname=name,recursive=False)
 assert all(sha(root/n)==pin for n,pin in expected.items())
 with tarfile.open(archive,'r:gz') as tf:
  ms=tf.getmembers();assert len(ms)==len({m.name for m in ms})==len(expected) and all(m.isfile() for m in ms)
  for m in ms:
   with tf.extractfile(m) as f:assert hashlib.file_digest(f,'sha256').hexdigest()==expected[m.name]
 manifest['datasets'][dataset]=dict(files=expected,file_count=len(expected),archive=archive.name,archive_sha256=sha(archive),archive_bytes=archive.stat().st_size,source_preparation_sha256=sha(prep),raw_bytes=sum((root/n).stat().st_size for n in expected),question_file_sha256=expected['questions.jsonl'])
 print('SEALED',dataset,len(expected),archive.stat().st_size,flush=True)
(S/'RAW_INPUT_MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
files={p.name:dict(bytes=p.stat().st_size,sha256=sha(p)) for p in S.iterdir()};mf=S/'ARTIFACT_MANIFEST.json';mf.write_text(json.dumps({'files':files},indent=2)+'\n')
config=dict(stage=str(S.resolve()),repo_id='pineapplechoco/zaic26-molab-outputs',prefix='experiments/goal096/2026-11-13/exact-raw-inputs-train161-public97',manifest_sha256=sha(mf),commit_message='Preserve exact raw runtime inputs for reproducible Molab recovery without answers',candidate_fresh_accuracy_measured=False,evaluation_checkpoint_status='RAW_INPUT_BACKUP_ONLY_NO_PREPARATION_OR_INFERENCE',verified_results=dict(TRAIN_raw_files=161,PUBLIC_raw_files=97,raw_bytes=303407361,question_values_decoded=0,reference_files_opened=0,model_calls=0,prepared_database_files_included=0,selected_PUBLIC_PA=.931,last_selected_full_TRAIN_PA=.954))
(R/'UPLOAD_CONFIG.json').write_text(json.dumps(config,indent=2)+'\n');print('RAW_BACKUP_READY',flush=True)
