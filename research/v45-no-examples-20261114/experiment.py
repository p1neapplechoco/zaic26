"""Run the unchanged frozen V45 evaluator twice in the offline image runtime."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path('/result')
SOURCE = ROOT / 'source'


def save(name, value):
    path = ROOT / name
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, default=str) + '\n')
    temporary.replace(path)


def main():
    sys.path.insert(0, str(SOURCE))
    from src.plan.submit import prepare
    sys.path.insert(0, str(SOURCE / 'research/v45-goal'))
    from runner_readiness import validate_prepared

    configs = {arm: json.loads((ROOT / filename).read_text()) for arm, filename in
               [('zero', 'config-zero.json'), ('control', 'config-two.json')]}
    assert configs['zero'] == {**configs['control'], 'n_examples': 0}
    assert configs['control']['n_examples'] == 2
    split, work = ROOT / 'runtime/data/public_test', ROOT / 'prepared'
    questions = [json.loads(line) for line in (split / 'questions.jsonl').read_text().splitlines()]
    businesses = sorted({q['business_id'] for q in questions})
    assert len(questions) == 1000 and len(businesses) == 14
    save('state.json', {'phase': 'source_only_preparation', 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
    began = time.monotonic()
    dbs, failed = prepare(split, businesses, work, llm=None)
    assert not failed and set(dbs) == set(businesses), failed
    validate_prepared(split, work, businesses)
    save('preparation.json', {'llm_calls': 0, 'cache_version': 8, 'semantic_version': 36,
                            'businesses': businesses, 'seconds': time.monotonic() - began})

    spec = importlib.util.spec_from_file_location('v45_image_predict', '/code/docker/predict.py')
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    # Keep the verified model alias/path contract accepted by the unchanged research runner.
    alias = ROOT / 'google/gemma-4-12B-it'
    alias.parent.mkdir(exist_ok=True)
    if not alias.exists():
        alias.symlink_to('/code/saved_models/gemma', target_is_directory=True)
    assert alias.resolve() == Path('/code/saved_models/gemma')
    argv = [sys.executable, str(SOURCE / 'research/v45-goal/full_public.py'),
            '--root', str(SOURCE), '--parent', str(ROOT / 'runtime'), '--work', str(work),
            '--freeze', str(SOURCE / 'research/v45-goal/source-freeze.json'),
            '--base-url', 'http://127.0.0.1:8000/v1', '--workers', '32',
            '--server-max-num-seqs', '48', '--infra-retries', '2']
    for arm, filename in [('zero', 'config-zero.json'), ('control', 'config-two.json')]:
        with (ROOT / f'{arm}-preflight.json').open('w') as stream:
            subprocess.run(argv + ['--config', str(ROOT / filename), '--out', str(ROOT / arm),
                                  '--check-inputs'], check=True, stdout=stream)
    save('state.json', {'phase': 'loading_model', 'arms': list(configs)})
    with adapter.model_resources(ROOT / 'model-logs') as (_, load_seconds):
        save('model-load.json', {'seconds': load_seconds, 'model_verified_by_image_adapter': True})
        for arm, filename in [('zero', 'config-zero.json'), ('control', 'config-two.json')]:
            save('state.json', {'phase': 'inference', 'arm': arm, 'n_examples': configs[arm]['n_examples']})
            print(f'RUN {arm}: full PUBLIC1000, n_examples={configs[arm]["n_examples"]}', flush=True)
            started = time.monotonic()
            with (ROOT / f'{arm}-runner.log').open('a') as stream:
                process = subprocess.run(argv + ['--config', str(ROOT / filename), '--out', str(ROOT / arm)],
                                         stdout=stream, stderr=subprocess.STDOUT)
            save(f'{arm}-exit.json', {'returncode': process.returncode, 'wall_seconds': time.monotonic() - started})
            process.check_returncode()
    save('state.json', {'phase': 'COMPLETE', 'arms': list(configs), 'actual_runner_exit_codes': [0, 0]})


if __name__ == '__main__':
    try:
        main()
    except BaseException as error:
        save('state.json', {'phase': 'FAILED', 'error_type': type(error).__name__, 'error': str(error)})
        raise
