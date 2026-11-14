"""Private paired-pilot recovery; terminal receipts are sampled before journals."""
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import time

ARMS=('baseline','teachers')
PREFIX='experiments/v45-rerank-stock-pilot/2026-11-15/train20-v1/checkpoints'


def complete_lines(data):
    return data[:data.rfind(b'\n')+1]


def payload_at(root):
    root=Path(root);payload={}
    exit_path=root/'worker-exit.json';terminal=exit_path.is_file()
    if terminal:
        data=exit_path.read_bytes();record=json.loads(data)
        if type(record.get('returncode')) is not int or type(record.get('pid')) is not int or record['pid']<=0:
            raise ValueError('invalid actual worker exit')
        payload['worker-exit.json']=data
    for name in ('preselection-aux.jsonl','preselection-cases.jsonl'):
        p=root/name
        if p.is_file(): payload[name]=complete_lines(p.read_bytes())
    for arm in ARMS:
        for name in ('records.jsonl','calls.jsonl','selector-audit.jsonl','submission.jsonl'):
            p=root/'runs'/arm/name
            if p.is_file(): payload[p.relative_to(root).as_posix()]=complete_lines(p.read_bytes())
    paths=list(root.glob('*.py'))+list(root.glob('*.json'))+list(root.glob('*.lock'))
    paths += [root/n for n in json.loads((root/'code-inputs.json').read_text())]
    for directory in ('support','source','teachers','input-parent'):
        paths += [p for p in (root/directory).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc']
    paths += [root/'runs'/arm/name for arm in ARMS for name in ('study.json','admission-profiles.json')]
    paths += [root/'train20/split'/n for n in ('questions.jsonl','rulebook.md','calendar.csv')]
    paths += [root/'model-owner-source'/n for n in ('docker/predict.py','docker/release.json','RELEASE.json')]
    for p in paths:
        if p.is_file() and p.name not in {'checkpoint-status.json','checkpoint-error.json','worker-exit.json'}:
            payload[p.relative_to(root).as_posix()]=p.read_bytes()
    counts={arm:len({json.loads(line)['id'] for line in payload.get(f'runs/{arm}/records.jsonl',b'').splitlines() if line.strip()}) for arm in ARMS}
    binding=json.loads(payload.get('input-manifest.json',b'{}'))
    manifest={'questions_completed':counts,'actual_worker_exit_recorded':terminal,
        'prepared_sha256':binding.get('prepared_sha256'),'parent_prepared_checkpoint':binding.get('parent_prepared_checkpoint'),
        'files_sha256':{n:hashlib.sha256(v).hexdigest() for n,v in payload.items()}}
    payload['checkpoint.json']=(json.dumps(manifest,indent=2)+'\n').encode()
    return payload,manifest


def main():
    from huggingface_hub import HfApi
    root=Path(__file__).resolve().parent;api=HfApi(token=os.environ['HF_TOKEN']);uploaded=set()
    while True:
        try:
            assert api.repo_info('pineapplechoco/zaic26-molab-outputs').private
            payload,manifest=payload_at(root);counts=manifest['questions_completed'];terminal=manifest['actual_worker_exit_recorded']
            phase=json.loads(payload.get('state.json',b'{"phase":"starting"}')).get('phase','starting')
            key=(counts['baseline']//5,counts['teachers']//5,terminal,phase)
            if key not in uploaded:
                buffer=io.BytesIO()
                with tarfile.open(fileobj=buffer,mode='w:gz') as archive:
                    for name,value in payload.items():
                        member=tarfile.TarInfo(name);member.size=len(value);archive.addfile(member,io.BytesIO(value))
                data=buffer.getvalue()
                path=f"{PREFIX}/{counts['baseline']:03d}-{counts['teachers']:03d}-{phase}-{int(terminal)}.tar.gz"
                result=api.upload_file(repo_id='pineapplechoco/zaic26-molab-outputs',path_in_repo=path,path_or_fileobj=data,
                    commit_message=f'Preserve paired rerank stock pilot: {counts}, terminal={terminal}')
                (root/'checkpoint-status.json').write_text(json.dumps({'revision':result.oid,'path_in_repo':path,
                    'archive_sha256':hashlib.sha256(data).hexdigest(),**manifest},indent=2)+'\n');uploaded.add(key)
            if terminal: break
        except Exception as error:
            (root/'checkpoint-error.json').write_text(json.dumps({'error_type':type(error).__name__})+'\n')
        time.sleep(20)


if __name__=='__main__': main()

