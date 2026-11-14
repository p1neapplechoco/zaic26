"""Restore pinned PUBLIC1000 raw inputs and original V45 CACHE8/SEM36 caches."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import tarfile
import tempfile

REPO = 'pineapplechoco/zaic26-molab-outputs'
RAW_REV = '6402b9c765f2af2af25747b56c74aad71daca7e7'
RAW_PREFIX = 'experiments/goal096/2026-11-13/exact-raw-inputs-train161-public97'
RAW_MANIFEST_SHA = '2740b09a76fbe0877ccb5b13f23e605386e1d0b5ebbea6fdea40be08fd6b5390'
RAW_SHA = 'fef7f5beec96bf37ccb7ff8399a685493fbe915eefdd4c7239636a28132351ac'
RAW_BYTES = 66930348
PREP_PREFIX = 'experiments/v45-no-examples/2026-11-14/source-25b505b93430'
PREP_MANIFEST_REV = 'd8e10b9b156de4081b5dbe53764fdcba7ae6ef9a'
PREP_MANIFEST_SHA = '0e4c4f714e44b4b4394bbfb7d53b6466c344e7cb3527f493aae2823bbcf4fb4d'
PREP_REV = 'b2ee8ec6fc561e49d9c20d823ab34d96d2e253f6'
PREP_SHA = '930525148cd7ad71233fa591029a433b7562e513275ede29372bb9b86a21da45'
PREP_BYTES = 56108569
IGNORED_PREPARED_MEMBERS = {'preparation.json': '45bef491ea7cff9f5616e528b0b91118f42438b139827f98631435caf28f9cf0'}
PREPARATION_BYTES = 334


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_name(name):
    path = PurePosixPath(name)
    return bool(path.parts) and not path.is_absolute() and '..' not in path.parts and path.as_posix() == name


def extract_verified(archive_path, archive_sha, expected, destination, *, strip_prefix='', ignored_members=None):
    """Extract an exact allowlist, separately verifying pinned metadata without copying it."""
    ignored_members = ignored_members or {}
    require(sha(archive_path) == archive_sha, 'archive checksum mismatch')
    require(expected and all(safe_name(n) and (not strip_prefix or n.startswith(strip_prefix)) for n in expected),
            'unsafe member allowlist')
    require(not set(expected) & set(ignored_members) and all(safe_name(n) for n in ignored_members),
            'unsafe ignored member allowlist')
    destination = Path(destination)
    require(not destination.exists() and not destination.is_symlink(), 'archive destination must be fresh')
    with tarfile.open(archive_path) as archive:
        members = archive.getmembers()
        inventory = set(expected) | set(ignored_members)
        require(len(members) == len({m.name for m in members}) == len(inventory)
                and {m.name for m in members} == inventory, 'archive member inventory differs')
        require(all(m.isfile() and safe_name(m.name) and 0 <= m.size < 1024**3 for m in members),
                'unsafe archive member')
        destination.mkdir(parents=True)
        ignored_payload = {}
        for member in members:
            if member.name in ignored_members:
                require(member.size <= 65536, 'ignored metadata is too large')
                with archive.extractfile(member) as incoming:
                    data = incoming.read()
                require(hashlib.sha256(data).hexdigest() == ignored_members[member.name],
                        'ignored member checksum mismatch: ' + member.name)
                ignored_payload[member.name] = data
                continue
            relative = member.name.removeprefix(strip_prefix)
            require(safe_name(relative), 'unsafe destination member')
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with archive.extractfile(member) as incoming, target.open('xb') as outgoing:
                while chunk := incoming.read(1024**2):
                    digest.update(chunk)
                    outgoing.write(chunk)
            require(digest.hexdigest() == expected[member.name], 'member checksum mismatch: ' + member.name)
    return ignored_payload


def validate_questions(split, cache_files, source=None, *, expected_count=1000, expected_businesses=14):
    questions = [json.loads(line) for line in (Path(split) / 'questions.jsonl').read_text().splitlines() if line.strip()]
    require(len(questions) == len({q['id'] for q in questions}) == expected_count,
            'public question identities/count differ')
    require(all(set(q) == {'id', 'business_id', 'question', 'as_of_date'}
                and all(isinstance(v, str) for v in q.values()) for q in questions),
            'public question fields contain non-input content')
    businesses = {q['business_id'] for q in questions}
    require(len(businesses) == expected_businesses and all('/' not in b and b not in {'.', '..'} for b in businesses),
            'public business count/identity differs')
    expected_cache = {f'prepared/{directory}/{business}{suffix}' for business in businesses for directory, suffix in
                      [('db', '.duckdb'), ('db', '.meta.json'), ('sem', '.sem.duckdb'), ('sem', '.semantic.json')]}
    require(set(cache_files) == expected_cache, 'cache inventory does not cover every public business exactly')
    if source is not None:
        examples = [json.loads(line) for line in (Path(source) / 'src/plan/examples.jsonl').read_text().splitlines() if line.strip()]
        require(len(examples) == 238 and not businesses & {r['business_id'] for r in examples},
                'original example pool overlaps public businesses or differs in size')
    return businesses


def main(root, source=None):
    from huggingface_hub import HfApi, hf_hub_download
    token = os.environ['HF_TOKEN']
    require(HfApi(token=token).repo_info(REPO).private, 'input repository must be private')
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for name in ('public1000', 'baseline-prepared', 'input-restore.json'):
        require(not (root / name).exists() and not (root / name).is_symlink(), 'public input destination must be fresh')

    def download(name, revision, expected):
        path = Path(hf_hub_download(REPO, name, revision=revision, token=token))
        require(sha(path) == expected, 'download checksum mismatch')
        return path

    raw_manifest = json.loads(download(RAW_PREFIX + '/RAW_INPUT_MANIFEST.json', RAW_REV, RAW_MANIFEST_SHA).read_text())
    raw = raw_manifest['datasets']['public']
    prep = json.loads(download(PREP_PREFIX + '/runtime/prepared-backup.json', PREP_MANIFEST_REV, PREP_MANIFEST_SHA).read_text())
    require(raw['file_count'] == len(raw['files']) == 97 and raw['archive_sha256'] == RAW_SHA
            and raw['archive_bytes'] == RAW_BYTES and raw['archive'] == 'public-raw.tar.gz', 'raw manifest differs')
    require(prep['revision'] == PREP_REV and prep['sha256'] == PREP_SHA and prep['bytes'] == PREP_BYTES
            and prep['path_in_repo'] == PREP_PREFIX + '/prepared-contexts.tar.gz'
            and len(prep['files']) == 56, 'prepared manifest differs')
    require(set(raw['files']) >= {'questions.jsonl', 'calendar.csv', 'rulebook.md'}
            and all(n in {'questions.jsonl', 'calendar.csv', 'rulebook.md'} or n.startswith('data/') for n in raw['files'])
            and not any('answer' in PurePosixPath(n).name.casefold() for n in raw['files']), 'raw allowlist is not input-only')
    raw_archive = download(RAW_PREFIX + '/public-raw.tar.gz', RAW_REV, RAW_SHA)
    prep_archive = download(prep['path_in_repo'], PREP_REV, PREP_SHA)
    require(raw_archive.stat().st_size == RAW_BYTES and prep_archive.stat().st_size == PREP_BYTES, 'archive sizes differ')
    with tempfile.TemporaryDirectory(prefix='.public-inputs-', dir=root) as temporary:
        stage = Path(temporary)
        extract_verified(raw_archive, RAW_SHA, raw['files'], stage / 'public1000/split')
        ignored = extract_verified(prep_archive, PREP_SHA, prep['files'], stage / 'baseline-prepared',
                                   strip_prefix='prepared/', ignored_members=IGNORED_PREPARED_MEMBERS)
        businesses = validate_questions(stage / 'public1000/split', prep['files'], source)
        require(len(ignored['preparation.json']) == PREPARATION_BYTES, 'preparation metadata length differs')
        preparation = json.loads(ignored['preparation.json'])
        require(preparation['cache_version'] == 8 and preparation['semantic_version'] == 36
                and preparation['llm_calls'] == 0 and len(preparation['businesses']) == len(businesses)
                and set(preparation['businesses']) == businesses, 'prepared cache provenance differs')
        (stage / 'public1000').rename(root / 'public1000')
        (stage / 'baseline-prepared').rename(root / 'baseline-prepared')
    receipt = {'returncode': 0, 'raw_files': 97, 'prepared_files': 56, 'question_count': 1000,
        'business_count': len(businesses), 'cache_version': 8, 'semantic_version': 36,
        'split_sha256': raw['files'], 'baseline_prepared_sha256': {n.removeprefix('prepared/'): h for n, h in prep['files'].items()},
        'raw_manifest_sha256': RAW_MANIFEST_SHA, 'prepared_manifest_sha256': PREP_MANIFEST_SHA,
        'verified_not_extracted_metadata_sha256': IGNORED_PREPARED_MEMBERS,
        'raw_archive': {'revision': RAW_REV, 'path': RAW_PREFIX + '/public-raw.tar.gz', 'sha256': RAW_SHA, 'bytes': RAW_BYTES},
        'prepared_archive': {'revision': PREP_REV, 'path': prep['path_in_repo'], 'sha256': PREP_SHA, 'bytes': PREP_BYTES},
        'example_business_disjointness_checked': source is not None,
        'reference_content_copied': False, 'prior_predictions_copied': False}
    (root / 'input-restore.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--source', type=Path)
    args = parser.parse_args()
    receipt = main(args.root, args.source)
    print(json.dumps({k: receipt[k] for k in ('returncode', 'raw_files', 'prepared_files', 'question_count')}))
