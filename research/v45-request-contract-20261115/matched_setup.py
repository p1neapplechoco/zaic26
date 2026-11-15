"""Stage a fresh matched-hint epoch from the closed native source-only audit."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

WORKER_SHA = '51315ca83e7602e8aa9b070e092a6b3131ee5a33f411c033476225a420f368d4'
LAUNCHER_SHA = 'e1f01274643143ecc1207a72e4226d206adad3267ad7ae81e20e236687ad7c7d'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def setup(root, parent, assets):
    root, parent, assets = (Path(p).resolve() for p in (root, parent, assets))
    if root == parent or (root / 'CODE.json').exists():
        raise ValueError('matched epoch must be fresh')
    for name in ('INPUTS.json', 'RESTORE_CODE.json', 'restore-state.json', 'restore-exit.json',
                 'restore-job.json', 'CANDIDATE.json', 'RESUME_PROTOCOL.md', 'resume_compare.py',
                 'compare_coverage.py', 'resume_checkpoint.py', 'build_candidate.py', 'rolling.py', 'statistic.py'):
        shutil.copyfile(parent / name, root / name)
    (root / 'context').mkdir(exist_ok=True)
    shutil.copyfile(parent / 'HF_RESUME_SOURCE_AUDIT.json', root / 'context/VERIFIED_PARENT_AUDIT.json')
    shutil.copytree(parent / 'source', root / 'source',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
    runtime = root / 'runtime'; runtime.mkdir(exist_ok=True)
    shutil.copyfile(parent / 'runtime/native_arm.py', runtime / 'native_arm.py')
    shutil.copytree(parent / 'runtime/support', runtime / 'support')
    native = load('_matched_setup_native', runtime / 'native_arm.py')
    inputs = json.loads((root / 'INPUTS.json').read_text())
    assert native.validate_source(Path(inputs['baseline_source']))['kind'] == 'baseline'
    assert native.validate_source(root / 'source')['kind'] == 'candidate'
    helper = load('_matched_setup_hints', runtime / 'matched_hints.py')
    hint_sha = helper.build(parent / 'coverage-v1', root / 'context/VERIFIED_PARENT_AUDIT.json',
                            root / 'context/MATCHED_HINTS.json')
    worker = parent / 'coverage-v1/worker.py'
    assert sha(worker) == WORKER_SHA
    text = worker.read_text()
    changes = [
        ('protected=[*sources.values(),CODE]', "protected=[*sources.values(),CODE,STUDY/'context']"),
        ("str(CODE/'native_arm.py'),'--source',str(source),",
         "str(CODE/'matched_arm.py'),'--hints',str(STUDY/'context/MATCHED_HINTS.json'),\n"
         "                    '--hints-sha256',pins['context/MATCHED_HINTS.json'],'--cohort',cohort,\n"
         "                    '--source',str(source),"),
    ]
    for old, new in changes:
        assert text.count(old) == 1, 'worker derivation is not exact'
        text = text.replace(old, new)
    job = root / 'coverage-v1'; job.mkdir()
    (job / 'worker.py').write_text(text)
    shutil.copyfile(worker, root / 'coverage_worker.py')
    launcher = parent / 'coverage-v1/launcher.py'
    assert sha(launcher) == LAUNCHER_SHA
    shutil.copyfile(launcher, job / 'launcher.py')
    for directory in (root, job):
        for name in ('env', 'models'):
            (directory / name).symlink_to(assets / name, target_is_directory=True)
    paths = load('_matched_setup_checkpoint', root / 'matched_checkpoint.py').CODE_PATHS
    assert all((root / name).is_file() and not (root / name).is_symlink() for name in paths)
    receipt = {name: sha(root / name) for name in sorted(paths)}
    rendered = json.dumps(receipt, indent=2) + '\n'
    for name in ('CODE.json', 'coverage-code.json'):
        (root / name).write_text(rendered)
    result = {'phase': 'READY_FOR_MATCHED_COVERAGE', 'parent_study': str(parent),
              'hints_sha256': hint_sha, 'code_sha256': sha(root / 'CODE.json'),
              'code_files': len(paths), 'model_calls': 0,
              'source58_and_source60_verified': True,
              'worker_derivation': {'parent_sha256': WORKER_SHA, 'exact_replacements': len(changes)}}
    (root / 'MATCHED_SETUP.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'parent', 'assets'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(setup(args.root, args.parent, args.assets), indent=2))
