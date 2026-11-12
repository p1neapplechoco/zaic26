"""Restore pinned offline unit-test dependencies and HF fixtures; no model import."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from huggingface_hub import hf_hub_download

ROOT = Path(__file__).resolve().parent
SPEC = json.loads((ROOT / 'FIXTURE_INPUTS.json').read_bytes())


def main():
    assert sys.prefix == '/marimo/zaic26-evaluation-venv'
    assert not (ROOT / 'hub').exists()
    uv = shutil.which('uv')
    assert uv
    subprocess.run([uv, 'pip', 'install', '--python', sys.executable,
                    '--no-deps', 'peft==0.21.2', 'accelerate==1.15.0'], check=True)
    files = {}
    for repo, item in SPEC['repos'].items():
        revision = item['revision']
        for filename, pin in item['files'].items():
            path = Path(hf_hub_download(repo_id=repo, filename=filename, revision=revision,
                        cache_dir=str(ROOT / 'hub'), token=os.environ.get('HF_TOKEN'), force_download=True))
            with path.open('rb') as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            assert path.stat().st_size == pin['bytes'] and actual == pin['sha256']
            files[str(path)] = pin
        ref = ROOT / 'hub' / ('models--' + repo.replace('/', '--')) / 'refs/main'
        assert not ref.exists()
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_text(revision)
    receipt = dict(status='PINNED_UNIT_TEST_FIXTURES_RESTORED_NO_MODEL_IMPORT',
                   fixture_inputs_sha256=hashlib.sha256((ROOT / 'FIXTURE_INPUTS.json').read_bytes()).hexdigest(),
                   files=files, cache_root=str(ROOT / 'hub'), finished_at=time.time(),
                   selected_model_optimizer_steps=0, model_imports=0)
    receipt['worker_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    with (ROOT / 'RESTORE.json').open('x') as stream:
        json.dump(receipt, stream, indent=2)
        stream.write('\n')
    print(json.dumps({k: receipt[k] for k in ('status', 'cache_root', 'selected_model_optimizer_steps')}))


if __name__ == '__main__':
    main()
