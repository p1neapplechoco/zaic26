"""Restore the pinned V45 runtime and assets in a task-specific Molab directory."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time

REPO = 'pineapplechoco/zaic26-molab-outputs'
SOURCE_PATH = 'experiments/v45-no-examples/2026-11-14/source-25b505b93430/code/source.tar.gz'
SOURCE_REV = '943eae9fd93bdd3378c410aff2fb0845a57a746f'
SOURCE_SHA = '25b505b93430851544295b1f2efe90761d92d95b30da165b616167e62968ba79'
DOCKER_PREFIX = 'docker/v45/2026-11-14/c9e5e2448fbf697e37045c20ce4e3e23/source'
DOCKER_REV = '1550dce62066417fb5880b790f2c18d0bb07cb47'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_asset(path, expected):
    if Path(path).stat().st_size != expected['bytes'] or sha(path) != expected['sha256']:
        raise ValueError('asset size/hash mismatch: ' + Path(path).name)


def install_asset(cached, target, expected):
    cached, target = Path(cached).resolve(strict=True), Path(target)
    verify_asset(cached, expected)
    if target.is_symlink():
        raise ValueError('destination must be a regular model file')
    if not target.exists():
        try:
            os.link(cached, target)
        except OSError:
            shutil.copyfile(cached, target)
    verify_asset(target, expected)


def extract_source(archive, destination, expected_sha):
    if sha(archive) != expected_sha:
        raise ValueError('source archive hash mismatch')
    with tarfile.open(archive) as stream:
        members = stream.getmembers()
        names = [m.name for m in members]
        if len(set(names)) != len(names) or any(
                not m.isfile() or Path(m.name).is_absolute() or '..' in Path(m.name).parts
                or m.size > 8 * 1024 * 1024 for m in members):
            raise ValueError('unsafe source archive member')
        stream.extractall(destination, filter='data')


def save(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def main():
    from huggingface_hub import hf_hub_download
    root = Path(__file__).resolve().parent
    release = json.loads((root / 'release.json').read_text())
    token = os.environ['HF_TOKEN']
    safe_env = {k: v for k, v in os.environ.items() if k not in {'HF_TOKEN', 'GH_TOKEN'}}
    began = time.monotonic()
    if sys.argv[1:] not in ([], ['--assets-only']):
        raise ValueError('expected no arguments or --assets-only')
    assets_only = sys.argv[1:] == ['--assets-only']

    def runtime():
        environment = root / 'env'
        with (root / 'runtime-install.log').open('a') as log:
            subprocess.run(['uv', 'venv', '--python', sys.executable, str(environment)],
                           stdout=log, stderr=subprocess.STDOUT, env=safe_env, check=True)
            python = str(environment / 'bin/python')
            subprocess.run(['uv', 'pip', 'sync', '--python', python, str(root / 'requirements.lock')],
                           stdout=log, stderr=subprocess.STDOUT, env=safe_env, check=True)
            subprocess.run([str(environment / 'bin/flashinfer'), 'download-kernels',
                            '--cuda-version', '13.0', '--sm', '120a'],
                           stdout=log, stderr=subprocess.STDOUT, env=safe_env, check=True)
            result = subprocess.run([python, '-c',
                "import importlib.metadata as m,json; print(json.dumps({n:m.version(n) for n in "
                "['torch','vllm','transformers','duckdb','openai','flashinfer-python']}))"],
                capture_output=True, text=True, env=safe_env, check=True)
        versions = json.loads(result.stdout)
        assert versions['torch'].split('+')[0] == '2.14.0' and versions['vllm'] == '0.33.0'
        assert versions['duckdb'] == '1.5.4'
        save(root / 'runtime-ready.json', {'versions': versions, 'requirements_sha256': sha(root / 'requirements.lock')})

    def assets():
        model = root / 'models/gemma'
        model.mkdir(parents=True, exist_ok=True)
        pins = {}
        for name, expected in release['model_files'].items():
            cached = Path(hf_hub_download(release['model_repo'], name,
                revision=release['model_revision'], token=token))
            target = model / name
            install_asset(cached, target, expected)
            pins[name] = expected
            save(root / 'model-download-progress.json', {'verified': list(pins), 'expected': len(release['model_files'])})
        source = root / 'source'
        source.mkdir(exist_ok=True)
        release_archive = hf_hub_download(REPO, DOCKER_PREFIX + '/docker/v45-source.tar.gz', revision=DOCKER_REV, token=token)
        extract_source(release_archive, source, release['archive_sha256'])
        research_archive = hf_hub_download(REPO, SOURCE_PATH, revision=SOURCE_REV, token=token)
        extract_source(research_archive, source, SOURCE_SHA)
        (source / 'docker').mkdir(exist_ok=True)
        for name in ['predict.py', 'release.json']:
            shutil.copyfile(root / name, source / 'docker' / name)
        save(root / 'assets-ready.json', {'model_revision': release['model_revision'], 'files': pins,
            'source_bundle_sha256': SOURCE_SHA, 'release_archive_sha256': release['archive_sha256']})

    try:
        if assets_only:
            ready = json.loads((root / 'runtime-ready.json').read_text())
            assert ready['requirements_sha256'] == sha(root / 'requirements.lock')
            actual = subprocess.run([str(root / 'env/bin/python'), '-c',
                "import importlib.metadata as m,json; print(json.dumps({n:m.version(n) for n in "
                "['torch','vllm','transformers','duckdb','openai','flashinfer-python']}))"],
                capture_output=True, text=True, env=safe_env, check=True)
            assert json.loads(actual.stdout) == ready['versions']
            assets()
        else:
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs = [pool.submit(runtime), pool.submit(assets)]
                for job in jobs:
                    job.result()
        save(root / 'bootstrap-exit.json', {'returncode': 0, 'wall_s': time.monotonic() - began})
    except BaseException as error:
        save(root / 'bootstrap-exit.json', {'returncode': 1, 'error_type': type(error).__name__,
            'wall_s': time.monotonic() - began})
        raise


if __name__ == '__main__':
    main()
