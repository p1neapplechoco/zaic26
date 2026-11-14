"""One native, offline pilot using the original release's verified model owner."""
from argparse import Namespace
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import time


def save(root, name, value):
    temporary = root / (name + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(root / name)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def initialize(root):
    source = root / 'source'
    assert json.loads((root / 'bootstrap-exit.json').read_text())['returncode'] == 0
    assert not any(os.environ.get(k) for k in ['HF_TOKEN', 'GH_TOKEN', 'OPENAI_API_KEY'])
    assert [n for _, n in socket.if_nameindex()] == ['lo']
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(source))
    import torch
    assert torch.cuda.is_available() and torch.cuda.device_count() == 1
    save(root, 'gpu-info.json', {'name': torch.cuda.get_device_name(0),
        'memory_bytes': torch.cuda.get_device_properties(0).total_memory,
        'versions': {n: importlib.metadata.version(n) for n in ['torch', 'vllm', 'transformers', 'duckdb']},
        'network_interfaces': [n for _, n in socket.if_nameindex()]})


def run_owned_study(root, cohort, *, study_kind='declaration', examples=None):
    source, weights = root / 'source', root / 'models/gemma'
    spec = importlib.util.spec_from_file_location('frozen_v45_model_owner', source / 'docker/predict.py')
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    save(root, 'state.json', {'phase': 'loading_model'})
    with adapter.model_resources(root / 'model-logs') as (client, seconds):
        owned = []
        for directory in Path('/proc').iterdir():
            if not directory.name.isdigit():
                continue
            try:
                args = (directory / 'cmdline').read_bytes().decode().strip('\0').split('\0')
                parent = next(l.split()[1] for l in (directory / 'status').read_text().splitlines() if l.startswith('PPid:'))
                if parent == str(os.getpid()) and 'vllm.entrypoints.cli.main' in args and str(weights) in args:
                    owned.append({'pid': int(directory.name), 'start_ticks': (directory / 'stat').read_text().split()[21], 'argv': args})
            except (FileNotFoundError, ProcessLookupError):
                continue
        assert len(owned) == 1, owned
        save(root, 'model-launch.json', {**owned[0], 'expected_model_root': str(weights),
            'served': client.check_model(str(weights)), 'load_seconds': seconds,
            'assets_ready_sha256': sha(root / 'assets-ready.json'), 'release_sha256': sha(root / 'release.json'),
            'model_owner_sha256': sha(source / 'docker/predict.py'), 'source_freeze_sha256': sha(source / 'research/v45-goal/source-freeze.json')})
        from run_study import run_pair
        save(root, 'state.json', {'phase': 'paired_inference', 'questions_per_arm': cohort['case_count']})
        args = Namespace(source=source, split=Path(cohort['split_dir']), prepared=root / 'prepared',
            out=root / 'runs/pilot', config=None, base_url=adapter.BASE_URL,
            model=adapter.RELEASE['served_model_name'], expected_model_root=str(weights), workers=8,
            study_kind=study_kind, examples=examples)
        result = run_pair(args, client=client)
        assert result['status'] == 'COMPLETE', result.get('error', result['status'])
        client.check_model(str(weights))
    save(root, 'state.json', {'phase': 'COMPLETE', 'questions_per_arm': cohort['case_count'], 'model_service_cleaned_up': True})


def main():
    root = Path(__file__).resolve().parent
    initialize(root)
    from cases import build_cases
    save(root, 'state.json', {'phase': 'native_source_certification'})
    cohort = build_cases(root / 'cohort', root / 'source', root / 'rulebook.md')
    save(root, 'cohort.json', cohort)
    run_owned_study(root, cohort)


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    began = time.monotonic()
    try:
        main()
    except BaseException as error:
        save(root, 'state.json', {'phase': 'FAILED', 'error_type': type(error).__name__, 'error': str(error)})
        raise
    finally:
        save(root, 'worker-finish.json', {'wall_s': time.monotonic() - began})
