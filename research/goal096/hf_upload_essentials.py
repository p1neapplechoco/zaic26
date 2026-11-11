"""Publish one explicit, immutable private experiment checkpoint; auth is env-only."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, os, sys, tarfile
from huggingface_hub import HfApi, CommitOperationAdd, hf_hub_download

config=json.loads(Path(sys.argv[1]).read_text())
out=Path(sys.argv[1]).parent
stage=Path(config['stage'])
repo=config['repo_id'];prefix=config['prefix']
def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def state(**values):
    (out/'hf-upload-status.json').write_text(json.dumps({'updated_utc':datetime.now(timezone.utc).isoformat(),**values},indent=2)+'\n')
try:
    token=os.environ['HF_TOKEN'];api=HfApi(token=token)
    assert repo=='pineapplechoco/zaic26-molab-outputs' and prefix.startswith('experiments/goal096/')
    assert api.whoami()['name']=='pineapplechoco'
    info=api.repo_info(repo,repo_type='model',timeout=30)
    assert info.private is True
    assert not any(p.startswith(prefix+'/') for p in api.list_repo_files(repo,repo_type='model',revision=info.sha)), 'Checkpoint prefix already exists'
    manifest=stage/'ARTIFACT_MANIFEST.json'
    assert sha(manifest)==config['manifest_sha256'], 'Artifact manifest differs'
    expected=json.loads(manifest.read_text())['files']
    expected['ARTIFACT_MANIFEST.json']={'bytes':manifest.stat().st_size,'sha256':sha(manifest)}
    actual={p.relative_to(stage).as_posix():p for p in stage.rglob('*') if p.is_file()}
    assert set(actual)==set(expected), 'Unexpected file in upload staging'
    secrets=[value.encode() for value in (token,os.environ.get('ZAIC26_SCAN_GH_TOKEN','')) if len(value)>=8]
    def scan(stream):
        tail=b''
        while block:=stream.read(1024**2):
            joined=tail+block
            assert not any(value in joined for value in secrets), 'Credential material in artifact'
            tail=joined[-max(map(len,secrets)):]
    state(status='validating',repo_id=repo,prefix=prefix,files=len(actual))
    for name,p in actual.items():
        assert not p.is_symlink() and '..' not in Path(name).parts and not name.startswith('/')
        assert p.stat().st_size==expected[name]['bytes'] and sha(p)==expected[name]['sha256'], 'Staged bytes differ'
        if p.name.endswith(('.tar.gz','.tar.xz')):
            with tarfile.open(p,'r:*') as archive:
                seen=set()
                for member in archive:
                    assert member.isfile() and member.name not in seen
                    assert '..' not in Path(member.name).parts and not member.name.startswith('/')
                    assert not any(part in {'.env','.git','credentials'} for part in Path(member.name).parts)
                    seen.add(member.name)
                    with archive.extractfile(member) as stream:scan(stream)
        else:
            with p.open('rb') as stream:scan(stream)
    state(status='uploading',repo_id=repo,prefix=prefix,files=len(actual))
    commit=api.create_commit(repo_id=repo,repo_type='model',operations=[CommitOperationAdd(path_in_repo=prefix+'/'+name,path_or_fileobj=str(actual[name])) for name in sorted(actual)],commit_message=config['commit_message'],parent_commit=info.sha)
    verified={}
    for name,pin in expected.items():
        path=Path(hf_hub_download(repo_id=repo,repo_type='model',filename=prefix+'/'+name,revision=commit.oid,token=token,force_download=True))
        assert path.stat().st_size==pin['bytes'] and sha(path)==pin['sha256'], 'Uploaded bytes differ'
        verified[name]=pin
        state(status='verifying',repo_id=repo,prefix=prefix,revision=commit.oid,verified_files=len(verified),total_files=len(expected))
    assert api.repo_info(repo,repo_type='model',revision=commit.oid,timeout=30).private is True
    receipt={'status':'uploaded_and_download_verified','repo_id':repo,'repo_type':'model','private':True,'revision':commit.oid,'prefix':prefix,'url':f'https://huggingface.co/{repo}/tree/{commit.oid}/{prefix}','commit_url':f'https://huggingface.co/{repo}/commit/{commit.oid}','files':verified,'file_count':len(verified),'bytes':sum(pin['bytes'] for pin in verified.values()),'all_files_redownloaded_and_sha256_verified':True,'known_HF_GH_credentials_absent_from_selected_files':True,'candidate_fresh_accuracy_measured':config['candidate_fresh_accuracy_measured'],'evaluation_checkpoint_status':config['evaluation_checkpoint_status'],'verified_results':config['verified_results'],'completed_utc':datetime.now(timezone.utc).isoformat()}
    (out/'HF_UPLOAD_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n')
    state(status='complete',repo_id=repo,prefix=prefix,revision=commit.oid,verified_files=len(verified),total_files=len(expected))
    print(json.dumps({k:receipt[k] for k in ('status','url','revision','file_count','bytes')}))
except Exception as error:
    state(status='failed',repo_id=repo,prefix=prefix,error_type=type(error).__name__)
    print(json.dumps({'status':'failed','error_type':type(error).__name__}))
    sys.exit(1)
