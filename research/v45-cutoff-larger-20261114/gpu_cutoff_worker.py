"""Run the bounded recovery comparison on the verified, offline V45 service."""
from argparse import Namespace
import importlib.util
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'support'))
from gpu_worker import initialize, save, sha


def main():
    for name, expected in json.loads((ROOT / 'code-inputs.json').read_text()).items():
        assert sha(ROOT / name) == expected, name
    initialize(ROOT)
    prior = Path('/marimo/v45-corpus-train100-v1')
    source, weights = ROOT / 'source', ROOT / 'models/gemma'
    spec = importlib.util.spec_from_file_location('frozen_cutoff_model_owner', source / 'docker/predict.py')
    owner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(owner)
    save(ROOT, 'state.json', {'phase': 'loading_model', 'questions_per_arm': 20})
    with owner.model_resources(ROOT / 'model-logs') as (client, seconds):
        owned = []
        for directory in Path('/proc').iterdir():
            if not directory.name.isdigit():
                continue
            try:
                argv = (directory / 'cmdline').read_bytes().decode().strip('\0').split('\0')
                parent = next(s.split()[1] for s in (directory / 'status').read_text().splitlines() if s.startswith('PPid:'))
                if parent == str(os.getpid()) and 'vllm.entrypoints.cli.main' in argv and str(weights) in argv:
                    owned.append({'pid': int(directory.name), 'start_ticks': (directory / 'stat').read_text().split()[21], 'argv': argv})
            except (FileNotFoundError, ProcessLookupError):
                continue
        assert len(owned) == 1, owned
        save(ROOT, 'model-launch.json', {**owned[0], 'expected_model_root': str(weights),
             'served': client.check_model(str(weights)), 'load_seconds': seconds,
             'assets_ready_sha256': sha(ROOT / 'assets-ready.json'),
             'model_owner_sha256': sha(source / 'docker/predict.py')})
        from run_cutoff import run_pilot
        save(ROOT, 'state.json', {'phase': 'paired_inference', 'questions_per_arm': 20})
        result = run_pilot(Namespace(source=source, split=prior / 'train100/split',
            prepared=prior / 'prepared', prior_study=prior / 'runs/pilot/study.json',
            prior_calls=prior / 'runs/pilot/base/calls.jsonl', out=ROOT / 'runs/pilot',
            base_url=owner.BASE_URL, model=owner.RELEASE['served_model_name'],
            expected_model_root=str(weights), workers=8), client=client)
        assert result['status'] == 'COMPLETE', result.get('error', result['status'])
        client.check_model(str(weights))
    save(ROOT, 'state.json', {'phase': 'COMPLETE', 'questions_per_arm': 20,
                            'model_service_cleaned_up': True})


if __name__ == '__main__':
    began = time.monotonic()
    try:
        main()
    except BaseException as error:
        save(ROOT, 'state.json', {'phase': 'FAILED', 'error_type': type(error).__name__, 'error': str(error)})
        raise
    finally:
        save(ROOT, 'worker-finish.json', {'wall_s': time.monotonic() - began})
