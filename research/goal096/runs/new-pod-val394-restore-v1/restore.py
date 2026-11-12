"""Additional pinned VAL394 inputs; root executes; no inference or label decoding."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tarfile
import time
import types
from urllib.request import Request,build_opener,HTTPRedirectHandler
import zipfile

BASE_HELPER='99cb7fc06348ddeb7abd32e494e000c32be01ed55895da9910d50df2d6ed6404'

def load(name,path,pin):
    data=Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest()!=pin:raise ValueError('helper pin mismatch')
    m=types.ModuleType(name);m.__file__=str(path);exec(compile(data,str(path),'exec'),m.__dict__);return m

common=load('pinned_basic_restore',Path(__file__).with_name('base_restore.py'),BASE_HELPER)
require,sha=common.require,common.sha


def selected_archive(archive,expected,selected,mappings):
    require(set(selected)<=set(expected),'selection outside pinned members')
    with tarfile.open(archive,'r:*') as tar:
        members=tar.getmembers();names=[m.name for m in members]
        require(len(names)==len(set(names)) and set(names)==set(expected),'exact complete archive inventory')
        planned=[]
        for m in members:
            common.safe(m.name);require(m.isfile(),'regular archive files only')
            with tar.extractfile(m) as stream:require(hashlib.file_digest(stream,'sha256').hexdigest()==expected[m.name],'full archive member hash')
            if m.name not in selected:continue
            target=common.destination(m.name,mappings);common.no_symlink(target)
            require(not target.exists() or target.is_file() and sha(target)==expected[m.name],'never overwrite differing existing bytes')
            planned.append((m,target))
        require(len({str(p) for _,p in planned})==len(planned),'destination collision')
        result=[]
        for m,target in planned:
            common.no_symlink(target)
            if target.exists():require(target.is_file() and sha(target)==expected[m.name],'existing input changed');action='identical_existing'
            else:
                target.parent.mkdir(parents=True,exist_ok=True);common.no_symlink(target)
                with tar.extractfile(m) as src,target.open('xb') as out:shutil.copyfileobj(src,out)
                action='created'
            require(sha(target)==expected[m.name],'restored hash');result.append(dict(member=m.name,path=str(target),sha256=expected[m.name],action=action))
        return result


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('official source redirect requires review')


def official_zip(path,spec):
    deadline=time.monotonic()+1200;total=0
    with build_opener(NoRedirect()).open(Request(spec['url'],headers={'Accept-Encoding':'identity'}),timeout=30) as response,path.open('xb') as out:
        require(response.status==200 and response.headers.get('Content-Encoding','identity')=='identity','official source response')
        declared=response.headers.get('Content-Length');require(declared is None or 0<int(declared)<=1024**3,'official ZIP size bound')
        while block:=response.read(1024**2):
            total+=len(block);require(total<=1024**3 and time.monotonic()<=deadline,'bounded official source download');out.write(block)
        require(total>0 and (declared is None or total==int(declared)),'official source length')
    require(sha(path)==spec['sha256'],'official source ZIP hash')
    return path


def opaque_questions(archive,target,expected):
    with zipfile.ZipFile(archive) as z:
        found=[m for m in z.infolist() if m.filename=='train/questions.jsonl']
        require(len(found)==1 and found[0].file_size==504081,'one original opaque raw question member')
        with z.open(found[0]) as stream:require(hashlib.file_digest(stream,'sha256').hexdigest()==expected,'opaque raw question hash')
        common.no_symlink(target)
        if target.exists():require(target.is_file() and sha(target)==expected,'existing raw question bytes differ');return 'identical_existing'
        with z.open(found[0]) as src,target.open('xb') as out:shutil.copyfileobj(src,out)
        require(sha(target)==expected,'copied opaque questions');return 'created'


def main(args):
    require(sha(args.manifest)==args.manifest_sha256,'external manifest hash');cfg=json.loads(args.manifest.read_bytes())
    require(cfg['repo_id']=='pineapplechoco/zaic26-molab-outputs','private owner/repository')
    stage=Path(cfg['stage']);common.no_symlink(stage);require(not stage.exists(),'fresh restoration stage')
    protected=cfg['preserved_source_cache_files'];require(all(sha(p)==v for p,v in protected.items()),'restored original source/cache pins')
    token=os.environ['HF_TOKEN']
    from huggingface_hub import HfApi,hf_hub_download
    api=HfApi(token=token)
    for rev in sorted({x['revision'] for x in cfg['downloads']}):
        info=api.repo_info(repo_id=cfg['repo_id'],repo_type='model',revision=rev)
        require(info.id==cfg['repo_id'] and info.private is True and info.sha==rev,'actual private repository revision')
    stage.mkdir(parents=True);(stage/'downloads').mkdir();fetched={};report=dict(status='INCOMPLETE',started_utc=datetime.now(timezone.utc).isoformat(),manifest_sha256=args.manifest_sha256,downloads=[])
    for item in cfg['downloads']:
        origin=Path(hf_hub_download(repo_id=cfg['repo_id'],repo_type='model',revision=item['revision'],filename=item['filename'],token=token))
        require(origin.stat().st_size==item['bytes'] and sha(origin)==item['sha256'],'downloaded exact artifact')
        dest=stage/'downloads'/item['local_name'];shutil.copyfile(origin,dest);require(sha(dest)==item['sha256'],'staged artifact pin');fetched[item['id']]=dest
        row=dict(id=item['id'],revision=item['revision'],filename=item['filename'],path=str(dest),sha256=item['sha256'],bytes=item['bytes'])
        if 'members' in item:
            row['mapping']=selected_archive(dest,item['members'],item['selected'],item['mappings']);row['verified_regular_members']=len(item['members'])
        report['downloads'].append(row);common.write(stage/'RESTORE.json',report)
    raw=cfg['raw'];archive=Path(args.official_archive) if args.official_archive else official_zip(stage/'official-train.zip',raw)
    common.no_symlink(archive);require(archive.is_file() and sha(archive)==raw['sha256'],'original official ZIP')
    restorer=load('held_source_only_restorer',fetched['raw_restorer'],cfg['raw_restorer_sha256']);dest=Path(raw['destination']);common.no_symlink(dest)
    if dest.exists():
        train=dest/'data/train';require({str(p.relative_to(train)):sha(p) for p in train.rglob('*') if p.is_file()}==raw['files'],'existing complete raw bytes differ')
        raw_action='identical_existing'
    else:
        dest.parent.mkdir(parents=True,exist_ok=True)
        restorer.restore(archive,fetched['raw_manifest'],cfg['raw_manifest_sha256'],dest);raw_action='created'
        opaque_questions(archive,dest/'data/train/questions.jsonl',raw['files']['questions.jsonl'])
    train=dest/'data/train';require(not any(p.is_symlink() for p in train.rglob('*')) and {str(p.relative_to(train)):sha(p) for p in train.rglob('*') if p.is_file()}==raw['files'],'all161 opaque raw files exact')
    for c in cfg['identical_copies']:
        src,dst=Path(c['from']),Path(c['to']);require(sha(src)==c['sha256'],'parent VAL source input pin');common.no_symlink(dst)
        if dst.exists():require(dst.is_file() and sha(dst)==c['sha256'],'parent VAL source differs')
        else:dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst)
        require(sha(dst)==c['sha256'],'parent VAL copy pin')
    sdk={p:('matches' if Path(p).is_file() and sha(p)==pin else 'MISSING_OR_DIFFERENT') for p,pin in cfg['installed_SDK_files'].items()}
    require(all(sha(p)==v for p,v in protected.items()) and sha(args.manifest)==args.manifest_sha256,'source/cache/manifest unchanged')
    require(all(sha(row['path'])==row['sha256'] and all(sha(m['path'])==m['sha256'] for m in row.get('mapping',[])) for row in report['downloads']),'final restored member closure')
    report.update(status='PASS_PINNED_VAL394_INPUTS_RESTORED_RUNTIME_SEPARATE',finished_utc=datetime.now(timezone.utc).isoformat(),raw=dict(path=str(train),files=161,archive=str(archive),archive_sha256=raw['sha256'],action=raw_action,questions_copied_opaque=True,raw_answer_payloads_opened=0),preserved_source_cache_files=len(protected),source_cache_unchanged=True,SDK_installed_file_check=sdk,SDK_all_pins_match=all(v=='matches' for v in sdk.values()),SDK_unique_files=len(sdk),model_evaluation_training_calls=0,question_or_reference_JSON_decodes=0)
    common.write(stage/'RESTORE.json',report);print(json.dumps(dict(status=report['status'],report=str(stage/'RESTORE.json'),sha256=sha(stage/'RESTORE.json'),SDK_all_pins_match=report['SDK_all_pins_match'])))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--manifest-sha256',required=True);p.add_argument('--official-archive',type=Path)
    main(p.parse_args())
