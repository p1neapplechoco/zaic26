"""Preserve complete inference journal lines outside the offline worker namespace."""
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import time


def complete_lines(data):
    return data[:data.rfind(b'\n') + 1]


def main():
    from huggingface_hub import HfApi
    from huggingface_hub.utils import disable_progress_bars
    disable_progress_bars()
    root = Path(__file__).resolve().parent
    api = HfApi(token=os.environ['HF_TOKEN'])
    uploaded = set()
    while True:
        try:
            terminal = (root / 'worker-exit.json').is_file()
            payload, counts = {}, {}
            for arm in ['base', 'augmented']:
                for filename in ['records.jsonl', 'calls.jsonl', 'submission.jsonl']:
                    path = root / 'runs/pilot' / arm / filename
                    if path.is_file():
                        payload[str(path.relative_to(root))] = complete_lines(path.read_bytes())
                data = payload.get(f'runs/pilot/{arm}/records.jsonl', b'')
                counts[arm] = len({json.loads(line)['id'] for line in data.splitlines() if line.strip()})
            key = (counts['base'] // 20, counts['augmented'] // 20, terminal)
            if key not in uploaded:
                names = ['state.json', 'worker-launch.json', 'worker-exit.json', 'model-launch.json', 'gpu-info.json',
                         'cohort.json', 'runtime-reuse.json', 'study-inputs.json', 'code-inputs.json',
                         'corpus-manifest.json', 'corpus-native-certification.json', 'runtime-ready.json',
                         'assets-ready.json', 'release.json', 'examples-r2.jsonl', 'runs/pilot/study.json']
                for name in names:
                    path = root / name
                    if path.is_file():
                        payload[name] = path.read_bytes()
                if terminal:
                    for path in (root / 'prepared').rglob('*'):
                        if path.is_file() and path.suffix not in ['.lock', '.wal']:
                            payload[str(path.relative_to(root))] = path.read_bytes()
                summary = {'questions_completed': counts, 'actual_worker_exit_recorded': terminal,
                           'files_sha256': {n: hashlib.sha256(v).hexdigest() for n, v in payload.items()}}
                payload['checkpoint.json'] = (json.dumps(summary, indent=2) + '\n').encode()
                buf = io.BytesIO()
                with tarfile.open(fileobj=buf, mode='w:gz') as archive:
                    for name, value in payload.items():
                        member = tarfile.TarInfo(name)
                        member.size = len(value)
                        archive.addfile(member, io.BytesIO(value))
                data = buf.getvalue()
                path = f"experiments/v45-intent-prefix/2026-11-14/train100-v1/checkpoints/{counts['base']:03d}-{counts['augmented']:03d}-{int(terminal)}.tar.gz"
                result = api.upload_file(repo_id='pineapplechoco/zaic26-molab-outputs', path_in_repo=path,
                    path_or_fileobj=data, commit_message=f'Checkpoint TRAIN100 R0/R2: {counts}, terminal={terminal}')
                (root / 'checkpoint-status.json').write_text(json.dumps({'revision': result.oid,
                    'path_in_repo': path, 'archive_sha256': hashlib.sha256(data).hexdigest(), **summary}, indent=2) + '\n')
                uploaded.add(key)
            if terminal:
                break
        except Exception as error:
            (root / 'checkpoint-error.json').write_text(json.dumps({'error_type': type(error).__name__}) + '\n')
        time.sleep(30)


if __name__ == '__main__':
    assert complete_lines(b'{"id":"one"}\n{"id":') == b'{"id":"one"}\n'
    assert complete_lines(b'partial') == b''
    main()
