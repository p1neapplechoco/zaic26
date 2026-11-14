"""Checkpoint completed journal rows to the owner's private Hugging Face repo."""
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import time

from huggingface_hub import HfApi

root = Path(__file__).resolve().parent
repo = 'pineapplechoco/zaic26-molab-outputs'
prefix = 'experiments/v45-no-examples/2026-11-14/source-25b505b93430'
api = HfApi(token=os.environ['HF_TOKEN'])
uploaded = set()
while True:
    try:
        finished = (root / 'namespace-exit.json').exists()
        for arm in ['zero', 'control']:
            journal = root / arm / 'attempt-records.jsonl'
            data = journal.read_bytes() if journal.exists() else b''
            data = data[:data.rfind(b'\n') + 1]
            records = [json.loads(line) for line in data.splitlines() if line.strip()]
            count = len({r['id'] for r in records})
            terminal = (root / f'{arm}-exit.json').exists()
            key = (arm, count // 100, terminal, finished)
            if key in uploaded or not count:
                continue
            payload = {f'{arm}/attempt-records.jsonl': data}
            for name in ['state.json', 'EXPERIMENT.json', 'preparation.json', 'namespace.json',
                         'launch.json', 'namespace-exit.json', 'model-load.json', f'{arm}-exit.json',
                         f'{arm}/records.run.json', f'{arm}/records.jsonl',
                         f'{arm}/frozen-artifacts.before.json', f'{arm}/frozen-artifacts.after.json',
                         f'{arm}/metrics.json', f'{arm}/evaluation.json',
                         f'{arm}/evaluation-oracle-freeze.json', f'{arm}/submission.jsonl']:
                path = root / name
                if path.is_file():
                    payload[name] = path.read_bytes()
            summary = {'arm': arm, 'completed_unique_questions': count,
                       'terminal_runner_exit_recorded': terminal, 'namespace_exited': finished,
                       'files_sha256': {name: hashlib.sha256(value).hexdigest() for name, value in payload.items()}}
            payload['checkpoint.json'] = (json.dumps(summary, indent=2) + '\n').encode()
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode='w:gz') as archive:
                for name, value in payload.items():
                    member = tarfile.TarInfo(name)
                    member.size = len(value)
                    archive.addfile(member, io.BytesIO(value))
            archive_data = buf.getvalue()
            name = f'{prefix}/checkpoints/{arm}-{count:04d}-{int(terminal)}-{int(finished)}.tar.gz'
            result = api.upload_file(repo_id=repo, path_in_repo=name, path_or_fileobj=archive_data,
                                     commit_message=f'Checkpoint V45 {arm}: {count}/1000, terminal={terminal}')
            (root / 'backup-status.json').write_text(json.dumps({**summary, 'path_in_repo': name,
                'revision': result.oid, 'archive_sha256': hashlib.sha256(archive_data).hexdigest(),
                'uploaded_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}, indent=2) + '\n')
            uploaded.add(key)
        if finished:
            break
    except Exception as error:
        (root / 'backup-error.json').write_text(json.dumps({'error_type': type(error).__name__,
                                                         'at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}) + '\n')
    time.sleep(30)
