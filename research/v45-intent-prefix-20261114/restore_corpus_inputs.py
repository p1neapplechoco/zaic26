"""Restore the pinned blind TRAIN100 bundle; reuse the verified pilot runtime."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tarfile


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    from huggingface_hub import hf_hub_download
    root = Path(__file__).resolve().parent
    original = Path('/marimo/v45-intent-prefix-20261114')
    path = hf_hub_download('pineapplechoco/zaic26-molab-outputs',
        'experiments/v45-intent-prefix/2026-11-14/train100-v1/inputs.tar.gz',
        revision='48b0b6974a357eb0ceb9bd7b7512cffb71d7322a', token=os.environ['HF_TOKEN'])
    assert sha(path) == 'bee6c2b1f9f1925ef102054ad415ea9a2cff67e47851451bc86d064269443f5f'
    stage = root / 'input-stage'
    stage.mkdir()
    with tarfile.open(path) as stream:
        members = stream.getmembers()
        assert len({m.name for m in members}) == len(members) == 75
        assert all(m.isfile() and not PurePosixPath(m.name).is_absolute()
                   and '..' not in PurePosixPath(m.name).parts and m.size < 256*1024*1024 for m in members)
        stream.extractall(stage, filter='data')
    manifest = json.loads((stage / 'study-inputs.json').read_text())
    for name, expected in manifest['files_sha256'].items():
        assert sha(stage / name) == expected, name
    for path in stage.iterdir():
        assert not (root / path.name).exists()
        path.rename(root / path.name)
    stage.rmdir()
    assert json.loads((original / 'bootstrap-exit.json').read_text())['returncode'] == 0
    for name in ['env', 'source', 'models', 'offline-home']:
        assert (original / name).is_dir()
        (root / name).symlink_to(original / name, target_is_directory=True)
    for name in ['bootstrap-exit.json', 'runtime-ready.json', 'assets-ready.json', 'release.json']:
        shutil.copyfile(original / name, root / name)
    (root / 'runtime-reuse.json').write_text(json.dumps({'original_runtime': str(original),
        'assets_ready_sha256': sha(root / 'assets-ready.json'),
        'runtime_ready_sha256': sha(root / 'runtime-ready.json'),
        'all_input_hashes_verified': True, 'reference_content_copied': False}, indent=2) + '\n')


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    try:
        main()
        result = {'returncode': 0}
    except BaseException as error:
        result = {'returncode': 1, 'error_type': type(error).__name__}
        raise
    finally:
        (root / 'input-restore-exit.json').write_text(json.dumps(result) + '\n')
