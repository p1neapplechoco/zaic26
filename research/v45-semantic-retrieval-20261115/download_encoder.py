"""Download the one pinned public encoder outside offline inference."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

MANIFEST_SHA = '1ff78d4a4f6236bae1937cd9a42fa0b3aa526c6686bb95f10c0118166506cf25'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main(root):
    from huggingface_hub import hf_hub_download
    root = Path(root).resolve()
    manifest_path = root / 'ENCODER_ASSETS.json'
    assert sha(manifest_path) == MANIFEST_SHA
    manifest = json.loads(manifest_path.read_text())
    directory = root / 'encoder'
    directory.mkdir(exist_ok=True)
    for name, pin in manifest['files'].items():
        path = directory / name
        if not path.is_file() or sha(path) != pin['sha256']:
            path = Path(hf_hub_download(manifest['model_id'], name,
                revision=manifest['revision'], local_dir=directory, token=False))
        assert path.stat().st_size == pin['bytes'] and sha(path) == pin['sha256'], name
    metadata = directory / '.cache'
    if metadata.is_dir() and not metadata.is_symlink():
        shutil.rmtree(metadata)
    assert {p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()} == set(manifest['files'])
    assert not any(p.is_symlink() for p in directory.rglob('*'))
    receipt = {'status': 'VERIFIED_ALL_ENCODER_ASSETS', 'manifest_sha256': MANIFEST_SHA,
        'model_id': manifest['model_id'], 'revision': manifest['revision'],
        'files': manifest['files'], 'downloaded_only_to_remote_experiment': True,
        'weights_modified': False}
    (root / 'encoder-ready.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps({'status': receipt['status'], 'files': len(manifest['files']),
                      'bytes': sum(p['bytes'] for p in manifest['files'].values())}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    main(parser.parse_args().root)
