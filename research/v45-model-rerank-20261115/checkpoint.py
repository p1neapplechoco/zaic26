"""Private recovery for selector choices and auxiliary journals, outside its namespace."""
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import time

PREFIX='experiments/v45-model-rerank/2026-11-15/r0-v1/checkpoints'


def payload_at(root):
    root=Path(root);payload={}
    exit_path=root/'worker-exit.json'
    terminal=exit_path.is_file()
    if terminal:
        data=exit_path.read_bytes();exit_record=json.loads(data)
        if type(exit_record.get('returncode')) is not int or type(exit_record.get('pid')) is not int or exit_record['pid']<=0:
            raise ValueError('invalid actual worker exit receipt')
        payload['worker-exit.json']=data
    for name in ('records.jsonl','selector-audit.jsonl'):
        p=root/name
        if p.is_file():
            data=p.read_bytes();payload[name]=data[:data.rfind(b'\n')+1]
    paths=list(root.glob('*.py'))+list(root.glob('*.json'))+list(root.glob('*.lock'))
    paths += [p for p in (root/'support').glob('*.py')]
    paths += [p for p in (root/'source/src').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc']
    for name in ('research/v45-goal/source-freeze.json','docker/predict.py','docker/release.json'):
        paths.append(root/'source'/name)
    paths += [root/'model-owner-source'/n for n in ('docker/predict.py','docker/release.json','RELEASE.json')]
    for p in paths:
        if p.is_file() and p.name not in {'checkpoint-status.json','checkpoint-error.json','worker-exit.json'}:
            payload[p.relative_to(root).as_posix()]=p.read_bytes()
    count=len({json.loads(line)['row_index'] for line in payload.get('records.jsonl',b'').splitlines() if line.strip()})
    manifest={'queries_completed':count,'actual_worker_exit_recorded':terminal,
        'files_sha256':{n:hashlib.sha256(v).hexdigest() for n,v in payload.items()}}
    payload['checkpoint.json']=(json.dumps(manifest,indent=2)+'\n').encode()
    return payload,manifest


def main():
    from huggingface_hub import HfApi
    root=Path(__file__).resolve().parent;api=HfApi(token=os.environ['HF_TOKEN']);uploaded=set()
    while True:
        try:
            assert api.repo_info('pineapplechoco/zaic26-molab-outputs').private
            payload,manifest=payload_at(root)
            count=manifest['queries_completed'];terminal=manifest['actual_worker_exit_recorded']
            phase=json.loads(payload.get('state.json',b'{"phase":"starting"}')).get('phase','starting')
            key=(count//25,terminal,phase)
            if key not in uploaded:
                buffer=io.BytesIO()
                with tarfile.open(fileobj=buffer,mode='w:gz') as archive:
                    for name,value in payload.items():
                        item=tarfile.TarInfo(name);item.size=len(value);archive.addfile(item,io.BytesIO(value))
                data=buffer.getvalue();path=f'{PREFIX}/{count:03d}-{phase}-{int(terminal)}.tar.gz'
                result=api.upload_file(repo_id='pineapplechoco/zaic26-molab-outputs',path_in_repo=path,path_or_fileobj=data,
                    commit_message=f'Preserve source-only selector: {count}, terminal={terminal}')
                (root/'checkpoint-status.json').write_text(json.dumps({'revision':result.oid,'path_in_repo':path,
                    'archive_sha256':hashlib.sha256(data).hexdigest(),**manifest},indent=2)+'\n');uploaded.add(key)
            if terminal: break
        except Exception as error:
            (root/'checkpoint-error.json').write_text(json.dumps({'error_type':type(error).__name__})+'\n')
        time.sleep(20)


if __name__=='__main__': main()

