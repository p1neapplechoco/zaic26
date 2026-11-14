"""Restore only pinned blind TRAIN100 inputs and the frozen baseline caches."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import tarfile

REPO = 'pineapplechoco/zaic26-molab-outputs'


def archive_payload(path, expected):
    assert hashlib.file_digest(Path(path).open('rb'), 'sha256').hexdigest() == expected
    with tarfile.open(path) as archive:
        members = archive.getmembers()
        assert len({m.name for m in members}) == len(members)
        assert all(m.isfile() and not PurePosixPath(m.name).is_absolute()
                   and '..' not in PurePosixPath(m.name).parts and m.size < 256 * 1024**2 for m in members)
        return {m.name: archive.extractfile(m).read() for m in members}


def main(root):
    from huggingface_hub import hf_hub_download
    def download(path, revision):
        return hf_hub_download(REPO, path, revision=revision, token=os.environ['HF_TOKEN'])

    data = archive_payload(download('experiments/v45-intent-prefix/2026-11-14/train100-v1/inputs.tar.gz',
        '48b0b6974a357eb0ceb9bd7b7512cffb71d7322a'),
        'bee6c2b1f9f1925ef102054ad415ea9a2cff67e47851451bc86d064269443f5f')
    manifest = json.loads(data['study-inputs.json'])
    assert len(data) == 75
    assert all(hashlib.sha256(data[n]).hexdigest() == h for n, h in manifest['files_sha256'].items())
    selected = {n: b for n, b in data.items() if n.startswith('train100/')}
    assert len(selected) == 71
    selection = json.loads(selected['train100/selection-manifest.json'])
    assert all(hashlib.sha256(selected['train100/split/' + n]).hexdigest() == h
               for n, h in selection['split_file_sha256'].items())
    questions = [json.loads(line) for line in selected['train100/split/questions.jsonl'].splitlines()]
    assert len(questions) == 100 and {q['id'] for q in questions} == set(selection['selected_ids'])
    assert all(set(q) == {'id', 'business_id', 'question', 'as_of_date'} for q in questions)
    assert not (root / 'train100').exists()
    for name, value in selected.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(value)

    data = archive_payload(download('experiments/v45-intent-prefix/2026-11-14/train100-v1/checkpoints/100-100-1.tar.gz',
        'd4ac0396d4b12407e0adf959612fa239af1359c2'),
        '5bd461d1f584516d4eba85061c87f635d8ae9f06bf63d907484d0b38422db3a6')
    checkpoint = json.loads(data['checkpoint.json'])
    assert len(data) == 63
    caches = {n.removeprefix('prepared/'): b for n, b in data.items() if n.startswith('prepared/')}
    assert len(caches) == 40
    assert not (root / 'baseline-prepared').exists()
    for name, value in caches.items():
        assert hashlib.sha256(value).hexdigest() == checkpoint['files_sha256']['prepared/' + name]
        p = root / 'baseline-prepared' / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(value)
    (root / 'input-restore.json').write_text(json.dumps({'returncode': 0, 'raw_files': 70,
        'prepared_files': 40, 'selection_manifest_sha256': hashlib.sha256(selected['train100/selection-manifest.json']).hexdigest(),
        'split_sha256': selection['split_file_sha256'], 'baseline_prepared_sha256': {
            n: hashlib.sha256(v).hexdigest() for n, v in caches.items()},
        'reference_content_copied': False, 'prior_predictions_copied': False}, indent=2) + '\n')


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    try:
        main(root)
    except BaseException as error:
        (root / 'input-restore-error.json').write_text(json.dumps({'error_type': type(error).__name__}) + '\n')
        raise
