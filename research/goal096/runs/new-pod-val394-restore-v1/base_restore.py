"""Pinned six-artifact restoration. Root executes; no model/source imports."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tarfile
from datetime import datetime, timezone


def require(value,message):
    if not value:raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def safe(name):
    p=PurePosixPath(name)
    require(bool(name) and not p.is_absolute() and '..' not in p.parts and str(p)==name and '\\' not in name,'unsafe archive member')
    return p


def no_symlink(path):
    require(not any(p.is_symlink() for p in (path,*path.parents)),'symlink in destination path')


def destination(name,mappings):
    hits=[]
    for prefix,root in mappings:
        if prefix is None:hits.append(Path(root)/name)
        elif name.startswith(prefix+'/'):hits.append(Path(root)/name[len(prefix)+1:])
    require(len(hits)==1,'member must have exactly one destination')
    return hits[0]


def extract(archive,expected,mappings,identical_overlap):
    """Validate every archive byte/path before creating any destination file."""
    with tarfile.open(archive,'r:*') as packed:
        members=packed.getmembers();names=[m.name for m in members]
        require(len(names)==len(set(names)) and set(names)==set(expected),'exact unique member inventory')
        planned=[]
        for member in members:
            safe(member.name);require(member.isfile(),'regular files only')
            target=destination(member.name,mappings);no_symlink(target)
            require(not target.exists() or (identical_overlap and target.is_file() and sha(target)==expected[member.name]),'existing destination differs or overlap forbidden')
            with packed.extractfile(member) as stream:
                require(hashlib.file_digest(stream,'sha256').hexdigest()==expected[member.name],'archive member hash mismatch')
            planned.append((member,target))
        require(len({str(p) for _,p in planned})==len(planned),'destination collision')
        result=[]
        for member,target in planned:
            no_symlink(target)
            if target.exists():
                require(identical_overlap and target.is_file() and sha(target)==expected[member.name],'existing destination changed')
                action='identical_existing'
            else:
                target.parent.mkdir(parents=True,exist_ok=True);no_symlink(target)
                with packed.extractfile(member) as source,target.open('xb') as output:shutil.copyfileobj(source,output)
                action='created'
            require(sha(target)==expected[member.name],'extracted hash mismatch')
            result.append(dict(member=member.name,path=str(target),sha256=expected[member.name],action=action))
        return result


def write(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n')


def main(args):
    require(sha(args.manifest)==args.manifest_sha256,'external manifest pin')
    config=json.loads(args.manifest.read_bytes())
    require(config['repo_id']=='pineapplechoco/zaic26-molab-outputs' and config['repo_type']=='model' and len(config['artifacts'])==6,'exact private owner/repository and six artifacts')
    base=Path(config['stage']);no_symlink(base);require(not base.exists(),'fresh restore stage required')
    roots={Path(root) for a in config['artifacts'] for _,root in a['mappings']}
    for root in roots:
        no_symlink(root)
        if root.exists():
            require(str(root) in config['identical_existing_roots'] and root.is_dir(),'fresh root or explicitly pre-restored tools only')
            expected={n:pin for a in config['artifacts'] for prefix,dest in a['mappings'] if Path(dest)==root and prefix is None for n,pin in a['members'].items()}
            paths=list(root.rglob('*'));require(not any(p.is_symlink() for p in paths),'symlink in existing tools')
            actual={str(p.relative_to(root)):sha(p) for p in paths if p.is_file()}
            require(actual==expected,'existing tools must be exact identical26 files')
    for root in roots:
        require(not base.is_relative_to(root) and not root.is_relative_to(base),'stage overlaps restoration root')
        require(all(root==other or not root.is_relative_to(other) for other in roots),'restoration roots overlap')
    token=os.environ['HF_TOKEN']
    from huggingface_hub import HfApi, hf_hub_download
    api=HfApi(token=token)
    for revision in sorted({a['revision'] for a in config['artifacts']}):
        info=api.repo_info(repo_id=config['repo_id'],repo_type='model',revision=revision)
        require(info.id==config['repo_id'] and info.private is True and info.sha==revision,'actual private repository/revision identity')
    base.mkdir(parents=True);(base/'downloads').mkdir()
    report=dict(status='INCOMPLETE',started_utc=datetime.now(timezone.utc).isoformat(),repo_id=config['repo_id'],repo_private=True,manifest_sha256=args.manifest_sha256,artifacts=[])
    write(base/'RESTORE.json',report)
    for asset in config['artifacts']:
        fetched=Path(hf_hub_download(repo_id=config['repo_id'],repo_type='model',revision=asset['revision'],filename=asset['filename'],token=token))
        require(fetched.stat().st_size==asset['bytes'] and sha(fetched)==asset['sha256'],'download size/hash mismatch')
        packed=base/'downloads'/asset['local_name'];shutil.copyfile(fetched,packed)
        require(sha(packed)==asset['sha256'],'staged archive hash mismatch')
        mapping=extract(packed,asset['members'],asset['mappings'],asset['identical_overlap'])
        require(sha(packed)==asset['sha256'],'archive changed during restoration')
        report['artifacts'].append(dict(id=asset['id'],revision=asset['revision'],filename=asset['filename'],path=str(packed),bytes=asset['bytes'],sha256=asset['sha256'],regular_members=len(mapping),mapping=mapping))
        write(base/'RESTORE.json',report)
    gate=config['baseline_gate']
    for key in ('run','result','controller','hf_receipt'):require(sha(gate[key]['path'])==gate[key]['sha256'],'restored BASE gate receipt pin')
    require(sha(gate['archive']['path'])==gate['archive']['sha256'],'restored BASE archive pin')
    gate_path=base/'BASELINE_GATE.json';require(not gate_path.exists(),'fresh gate');write(gate_path,gate)
    for asset in report['artifacts']:
        require(sha(asset['path'])==asset['sha256'] and all(sha(m['path'])==m['sha256'] for m in asset['mapping']),'final all-file closure')
    require(sha(args.manifest)==args.manifest_sha256,'manifest unchanged')
    report.update(status='PASS_SIX_PINNED_ARTIFACTS_RESTORED',completed_utc=datetime.now(timezone.utc).isoformat(),baseline_gate=dict(path=str(gate_path),sha256=sha(gate_path)),model_calls=0,source_or_cache_execution=0)
    write(base/'RESTORE.json',report)
    print(json.dumps(dict(status=report['status'],report=str(base/'RESTORE.json'),report_sha256=sha(base/'RESTORE.json'),baseline_gate=report['baseline_gate'])))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--manifest-sha256',required=True)
    main(p.parse_args())
