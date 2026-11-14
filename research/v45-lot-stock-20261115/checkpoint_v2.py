"""Back up blind inference journals outside the network-isolated worker."""
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import time


def completed_count(payload, arm):
    data = payload.get(f'runs/{arm}/records.jsonl', b'')
    return len({json.loads(line)['id'] for line in data.splitlines() if line.strip()})


def main():
    from huggingface_hub import HfApi
    root = Path(__file__).resolve().parent
    api = HfApi(token=os.environ['HF_TOKEN'])
    uploaded = set()
    while True:
        try:
            assert api.repo_info('pineapplechoco/zaic26-molab-outputs').private
            payload, counts = {}, {}
            terminal = (root / 'worker-exit.json').is_file()
            for arm in ['baseline', 'candidate']:
                for name in ['records.jsonl', 'calls.jsonl', 'submission.jsonl']:
                    p = root / 'runs' / arm / name
                    if p.is_file():
                        b = p.read_bytes()
                        payload[str(p.relative_to(root))] = b[:b.rfind(b'\n') + 1]
                counts[arm] = completed_count(payload, arm)
            phase_path = root / 'state.json'
            phase = json.loads(phase_path.read_text()).get('phase', 'starting') if phase_path.exists() else 'starting'
            key = (counts['baseline'] // 25, counts['candidate'] // 25, terminal, phase)
            if key not in uploaded:
                paths = list(root.glob('*.py')) + list(root.glob('*.json')) + list((root / 'support').glob('*.py'))
                paths += list((root / 'candidate-source').rglob('*')) + list(root.glob('*.lock'))
                paths += [root / 'runs' / arm / 'study.json' for arm in ['baseline','candidate']]
                if terminal:
                    paths += [p for p in (root / 'candidate-prepared').rglob('*') if p.is_file() and p.suffix not in ['.lock','.wal']]
                for p in paths:
                    if p.is_file() and p.name not in ['checkpoint-status.json', 'checkpoint-error.json']:
                        payload[str(p.relative_to(root))] = p.read_bytes()
                manifest = {'questions_completed': counts, 'actual_worker_exit_recorded': terminal,
                    'files_sha256': {n: hashlib.sha256(v).hexdigest() for n, v in payload.items()}}
                payload['checkpoint.json'] = (json.dumps(manifest, indent=2) + '\n').encode()
                buffer = io.BytesIO()
                with tarfile.open(fileobj=buffer, mode='w:gz') as archive:
                    for name, value in payload.items():
                        item = tarfile.TarInfo(name)
                        item.size = len(value)
                        archive.addfile(item, io.BytesIO(value))
                data = buffer.getvalue()
                path = f"experiments/v45-lot-stock/2026-11-15/train100-v2/checkpoints/{counts['baseline']:03d}-{counts['candidate']:03d}-{phase}-{int(terminal)}.tar.gz"
                result = api.upload_file(repo_id='pineapplechoco/zaic26-molab-outputs', path_in_repo=path,
                    path_or_fileobj=data, commit_message=f'Preserve lot-stock comparison: {counts}, terminal={terminal}')
                (root / 'checkpoint-status.json').write_text(json.dumps({'revision': result.oid,
                    'path_in_repo': path, 'archive_sha256': hashlib.sha256(data).hexdigest(), **manifest}, indent=2) + '\n')
                uploaded.add(key)
            if terminal:
                break
        except Exception as error:
            (root / 'checkpoint-error.json').write_text(json.dumps({'error_type': type(error).__name__}) + '\n')
        time.sleep(20)


if __name__ == '__main__':
    assert completed_count({'runs/baseline/records.jsonl': b'{"id":"one"}\n{"id":"one"}\n'}, 'baseline') == 1
    assert completed_count({}, 'candidate') == 0
    main()
