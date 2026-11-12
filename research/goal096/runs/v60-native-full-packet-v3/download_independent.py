"""Force-download only the four authorized native-gate proof artifacts."""
from pathlib import Path
import hashlib,json,tarfile
from huggingface_hub import HfApi,hf_hub_download,get_token
HERE=Path(__file__).resolve().parent;OUT=HERE/'independent-hf-download';receipt_path=HERE/'HF_UPLOAD_RECEIPT.json'
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();receipt=json.loads(receipt_path.read_bytes())
assert receipt['revision']=='5deeb76f8e18a7853a6f1f2c6ca46e8a4eecdc0c' and receipt['prefix']=='experiments/goal096/2026-11-12/v60-native-full-gate-1398-984152'
assert receipt['repo_id']=='pineapplechoco/zaic26-molab-outputs' and receipt['private'] is True and receipt['all_files_redownloaded_and_sha256_verified'] is True and receipt['status']=='uploaded_and_download_verified'
assert receipt['file_count']==len(receipt['files'])==4 and sum(v['bytes'] for v in receipt['files'].values())==receipt['bytes']==285076
assert set(receipt['files'])=={'native-full-gate-proofs.tar.gz','MEMBERS.json','FULL_GATE.json','ARTIFACT_MANIFEST.json'}
assert not OUT.exists();OUT.mkdir()
token=get_token();assert token;api=HfApi(token=token);assert api.whoami()['name']=='pineapplechoco';info=api.repo_info(receipt['repo_id'],repo_type='model',revision=receipt['revision']);assert info.private is True and info.sha==receipt['revision']
for name,pin in receipt['files'].items():
 path=Path(hf_hub_download(repo_id=receipt['repo_id'],repo_type='model',filename=receipt['prefix']+'/'+name,revision=receipt['revision'],force_download=True,token=token));assert path.stat().st_size==pin['bytes'] and h(path)==pin['sha256']
 with (OUT/name).open('xb') as f:f.write(path.read_bytes())
archive=OUT/'native-full-gate-proofs.tar.gz';target=OUT/'actual';target.mkdir();seen=set();total=0
with tarfile.open(archive) as tar:
 members=tar.getmembers()
 for m in members:
  assert m.isfile() and m.name and m.name==Path(m.name).as_posix() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts and m.name not in seen and 0<=m.size<=32*1024*1024
  seen.add(m.name);total+=m.size
 assert total<=128*1024*1024
 for m in members:
  p=target/m.name;p.parent.mkdir(parents=True,exist_ok=True)
  with tar.extractfile(m) as stream,p.open('xb') as f:f.write(stream.read())
result={'status':'PRIVATE_OWNER_REVISION_FORCE_DOWNLOAD_AND_SAFE_REGULAR_EXTRACTION_PASS_PENDING_SEMANTIC_PROOF_JOINS','receipt_sha256':h(receipt_path),'files':receipt['files'],'repo_private':True,'owner_verified':True,'revision':receipt['revision'],'prefix':receipt['prefix'],'regular_members':len(members),'member_names':sorted(seen),'script_sha256':h(Path(__file__))}
(OUT/'DOWNLOAD.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({'status':result['status'],'regular_members':len(members),'member_names':sorted(seen)}))
