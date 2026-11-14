"""Back up blind inference journals outside the network-isolated worker."""
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import time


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
            for arm in ['legacy', 'larger']:
                for name in ['records.jsonl', 'calls.jsonl', 'submission.jsonl']:
                    p = root / 'runs/pilot' / arm / name
                    if p.is_file():
                        b = p.read_bytes()
                        payload[str(p.relative_to(root))] = b[:b.rfind(b'\n') + 1]
                b = payload.get(f'runs/pilot/{arm}/records.jsonl', b'')
                counts[arm] = len({json.loads(line)['id'] for line in b.splitlines() if line.strip()})
            key = (counts['legacy'] // 5, counts['larger'] // 5, terminal)
            if key not in uploaded:
                paths = list(root.glob('*.py')) + list(root.glob('*.json')) + list((root / 'support').glob('*.py'))
                paths += [root / 'runs/pilot' / name for name in ['study.json', 'selection.json', 'questions.jsonl']]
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
                path = f"experiments/v45-cutoff-larger/2026-11-14/pilot20/checkpoints/{counts['legacy']:02d}-{counts['larger']:02d}-{int(terminal)}.tar.gz"
                result = api.upload_file(repo_id='pineapplechoco/zaic26-molab-outputs', path_in_repo=path,
                    path_or_fileobj=data, commit_message=f'Preserve cutoff pilot: {counts}, terminal={terminal}')
                (root / 'checkpoint-status.json').write_text(json.dumps({'revision': result.oid,
                    'path_in_repo': path, 'archive_sha256': hashlib.sha256(data).hexdigest(), **manifest}, indent=2) + '\n')
                uploaded.add(key)
            if terminal:
                break
        except Exception as error:
            (root / 'checkpoint-error.json').write_text(json.dumps({'error_type': type(error).__name__}) + '\n')
        time.sleep(20)


if __name__ == '__main__':
    main()
