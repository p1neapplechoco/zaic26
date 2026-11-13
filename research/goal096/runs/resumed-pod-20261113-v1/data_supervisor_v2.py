from pathlib import Path
import subprocess,json,time,sys,hashlib,zipfile,os
HERE=Path(__file__).resolve().parent
PY='/marimo/zaic26-evaluation-venv/bin/python'
while True:
 d=json.loads((HERE/'runtime-status.json').read_bytes())
 if d['phase']=='failed':raise RuntimeError('runtime failed')
 if d['phase']=='complete' and Path('/marimo/goal096-restore-v1/BASELINE_GATE.json').exists():break
 time.sleep(2)
archives=HERE/'official-archives-v2';archives.mkdir(exist_ok=False)
for split,size,pin in [('public_test',64149714,'46fb50f926ed1510b9f099a53918f45e304b256680452c93e74401b4a5442c52'),('train',128118095,'c1adbc654a301c30e4cf20b55d301381025f49db1162d88322b552d7472fea01')]:
 path=archives/(split+'.zip')
 subprocess.run(['curl','--fail','--location','--retry','5','--retry-all-errors','--connect-timeout','15','--max-time','300','--user-agent','Mozilla/5.0','--output',str(path),'https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/'+split+'.zip'],check=True)
 assert path.stat().st_size==size
 with path.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==pin
failed=Path('/marimo/goal096-public14-input-restore-v1')
assert json.loads((failed/'RESTORE.json').read_bytes())['status']=='FAILED_CLOSED_PRESERVING_ARTIFACTS'
saved=failed.with_name(failed.name+'-failed-connection-reset');assert not saved.exists();failed.rename(saved)
subprocess.run([PY,'-B','-I','/marimo/goal096-public14-input-restore-tools-v1/worker.py','--archive',str(archives/'public_test.zip')],check=True)
base=Path('/marimo/goal096-v53-recovery');base.mkdir(exist_ok=False)
import shutil
shutil.copyfile(archives/'train.zip',base/'official-train.zip')
subprocess.run([PY,'-B',str(HERE/'restore_train_sources.py'),'--manifest',str(HERE/'TRAIN_RAW.json'),'--manifest-sha256','a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7','--archive',str(base/'official-train.zip'),'--destination',str(base/'train30-raw')],check=True)
# Keep question bytes opaque: pin the one official member without decoding rows.
with zipfile.ZipFile(base/'official-train.zip') as z:
 info=z.getinfo('train/questions.jsonl');assert info.file_size<16*1024**2
 data=z.read(info);assert hashlib.sha256(data).hexdigest()=='b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1'
 out=base/'train30-raw/data/train/questions.jsonl'
 with out.open('xb') as s:s.write(data)
print('RAW_TRAIN161_PUBLIC97_RESTORED_QUESTIONS_OPAQUE',flush=True)
