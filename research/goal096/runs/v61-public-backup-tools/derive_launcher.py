"""Source-only rebind of the executed watcher binder; never deploys or launches."""
from pathlib import Path
from io import BytesIO
import base64,gzip,hashlib,json,tarfile
HERE=Path(__file__).resolve().parent
PARENT='e26db9b62d2c5c15f71492c55bb4cbd9ae6a2dfbe61bf1c840ee7c1776be8538'
def derive(parent):
 source=Path(parent).read_text();assert hashlib.sha256(source.encode()).hexdigest()==PARENT;body=source[source.index('from pathlib import Path\n'):]
 replacements={"'/marimo/goal096-v60-public-v2'":"'/marimo/goal096-v61-public-v1'","'/marimo/goal096-v60-public-backup-tools-v1'":"'/marimo/goal096-v61-public-backup-tools-v1'","source_experiment='V60'":"source_experiment='V61'","experiments/goal096/2026-11-12/v60-public1000/":"experiments/goal096/2026-11-13/v61-public1000/","pins=json.loads(base64.b64decode(TEMPLATE))":"pins={'metadata':{},'immutable':{},'expected_questions':1000}","str(root/'MANIFEST.json')":"str(root/'DERIVATION.json')","'V60_PUBLIC_BACKUP_WATCHER_STARTED'":"'V61_PUBLIC_BACKUP_WATCHER_STARTED'"," print('STDERR',(root/'inference.stderr').read_text()[-1800:])\n":""}
 for old,new in replacements.items():
  assert body.count(old)==1,old;body=body.replace(old,new)
 files={n:(HERE/n).read_bytes() for n in ['core.py','watch.py','hf_upload_essentials.py']};buffer=BytesIO()
 with tarfile.open(fileobj=buffer,mode='w') as tar:
  for name,data in sorted(files.items()):
   member=tarfile.TarInfo(name);member.size=len(data);member.mode=0o600;member.mtime=0;tar.addfile(member,BytesIO(data))
 raw=gzip.compress(buffer.getvalue(),mtime=0)
 header='ARCHIVE='+repr(base64.b64encode(raw).decode())+'\nARCHIVE_PIN='+repr(hashlib.sha256(raw).hexdigest())+'\nCORE_PIN='+repr(hashlib.sha256(files['core.py']).hexdigest())+'\n'
 return header+body,dict(archive_sha256=hashlib.sha256(raw).hexdigest(),archive_bytes=len(raw),files={n:hashlib.sha256(v).hexdigest() for n,v in files.items()},parent_sha256=hashlib.sha256(source.encode()).hexdigest(),native_execution=False,actual_RUN_process_binding_pending=True,metadata_manifest_path='/marimo/goal096-v61-public-v1/DERIVATION.json')
if __name__=='__main__':
 text,proof=derive(HERE.parent/'v60-public-backup-tools/deploy-bind-watch-native-root.py')
 with (HERE/'deploy-bind-watch-native-root.py').open('x') as f:f.write(text)
 with (HERE/'LAUNCHER_DERIVATION.json').open('x') as f:json.dump(proof,f,indent=2);f.write('\n')
