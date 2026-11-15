"""Verify a terminal resumed source archive locally, without extraction or network."""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import tarfile
import zlib

REPO = 'pineapplechoco/zaic26-molab-outputs'
PREFIX = 'experiments/v45-request-contract/2026-11-15/resume-coverage-v1/checkpoints'
MAX_MEMBER_BYTES = 256 * 1024**2
MAX_METADATA_BYTES = 2 * 1024**2
MAX_JOURNAL_LINE_BYTES = 8 * 1024**2
MAX_MEMBERS = 4096
CHUNK_BYTES = 1024 * 1024
BASELINE_FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CANDIDATE_FREEZE_SHA = 'c4079899d1007386fd444b3db775cda85722b6df01888261a0d712f4a734bffe'
CANDIDATE_SHA = '987c620fabf8ea54e7b0ffc02b102819c27ea2da216105e3c90a671b7268bd0f'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL_SHA = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
SOURCE_COUNTS = {'baseline': 58, 'candidate': 60}
COUNTS = {f'{cohort}-{arm}': count for cohort, count in (('train100', 100), ('public1000', 1000))
          for arm in ('baseline', 'candidate')}
CODE_PATHS = {
    'runtime/native_arm.py', 'runtime/support/protocol.py', 'runtime/support/run_study.py',
    'coverage-v1/worker.py', 'coverage-v1/launcher.py', 'build_candidate.py', 'rolling.py',
    'statistic.py', 'CANDIDATE.json', 'RESUME_PROTOCOL.md', 'resume_compare.py',
    'resume_checkpoint.py', 'compare_coverage.py',
}
CLOSURE_NAMES = {
    'coverage-v1/' + name for name in ('state.json', 'worker-launch.json', 'worker-exit.json',
        'arm-exits.json', 'worker-finish.json', 'job.json', 'read-only-inputs.json')
} | {'restore-state.json', 'restore-exit.json', 'restore-job.json'}
CAPTURE_NAMES = CLOSURE_NAMES | {
    'checkpoint.json', 'CODE.json', 'coverage-code.json', 'INPUTS.json', 'RESTORE_CODE.json',
    'CANDIDATE.json', 'baseline-source/research/v45-goal/source-freeze.json',
    'source/research/v45-goal/source-freeze.json', 'source/source-freeze.json',
    'source/candidate.json', 'receipts/train100.json', 'receipts/public1000.json',
}
RUN_NAMES = {f'coverage-v1/runs/{run}/{name}' for run in COUNTS
             for name in ('coverage.jsonl', 'study.json', 'admission.json')}
FIXED_PINS = {
    'baseline-source/research/v45-goal/source-freeze.json': 'BASELINE_FREEZE_SHA',
    'source/research/v45-goal/source-freeze.json': 'BASELINE_FREEZE_SHA',
    'baseline-source/research/v45-goal/candidate-config.json': 'CONFIG_SHA',
    'source/research/v45-goal/candidate-config.json': 'CONFIG_SHA',
    'source/source-freeze.json': 'CANDIDATE_FREEZE_SHA',
    'CANDIDATE.json': 'CANDIDATE_SHA', 'source/candidate.json': 'CANDIDATE_SHA',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_name(name):
    require(isinstance(name, str) and bool(name) and '\\' not in name
            and not PurePosixPath(name).is_absolute()
            and all(part not in {'', '.', '..'} for part in name.split('/')),
            'unsafe archive member name')


def pin_map(value):
    require(isinstance(value, dict), 'invalid hash inventory')
    for name, pin in value.items():
        safe_name(name)
        require(isinstance(pin, str) and re.fullmatch('[0-9a-f]{64}', pin) is not None,
                'invalid hash inventory pin')
    return value


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bounded_file(path):
    with Path(path).open('rb') as stream:
        data = stream.read(MAX_METADATA_BYTES + 1)
    require(len(data) <= MAX_METADATA_BYTES, 'metadata file too large')
    return data


def json_object(data):
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError('invalid JSON metadata') from None
    require(isinstance(value, dict), 'metadata must be a JSON object')
    return value


def _journal_line(line, ids, expected):
    require(len(line) <= MAX_JOURNAL_LINE_BYTES, 'journal line too large')
    if not line.strip():
        return
    row = json_object(line)
    identifier = row.get('id')
    require(isinstance(identifier, str) and 0 < len(identifier) <= 1024 and identifier not in ids,
            'invalid or duplicate journal id')
    ids.add(identifier)
    require(len(ids) <= expected, 'journal question count exceeds cohort')


def stream_members(archive_path):
    hashes, metadata, journal_counts = {}, {}, {}
    journals = {f'coverage-v1/runs/{run}/coverage.jsonl': count for run, count in COUNTS.items()}
    try:
        with gzip.open(archive_path, 'rb') as compressed, tarfile.open(
                fileobj=compressed, mode='r|', ignore_zeros=True) as archive:
            for member in archive:
                safe_name(member.name)
                require(member.name not in hashes, 'duplicate archive member')
                require(member.type in (tarfile.REGTYPE, tarfile.AREGTYPE)
                        and not member.linkname and not member.sparse, 'archive member must be regular')
                require(0 <= member.size <= MAX_MEMBER_BYTES, 'archive member too large')
                require(len(hashes) < MAX_MEMBERS, 'archive member inventory too large')
                capture = member.name in CAPTURE_NAMES
                require(not capture or member.size <= MAX_METADATA_BYTES, 'metadata member too large')
                blob = bytearray() if capture else None
                ids, pending = set(), bytearray()
                checksum, size = hashlib.sha256(), 0
                stream = archive.extractfile(member)
                require(stream is not None, 'regular archive member is unreadable')
                with stream:
                    while chunk := stream.read(CHUNK_BYTES):
                        checksum.update(chunk)
                        size += len(chunk)
                        if capture:
                            blob.extend(chunk)
                        if member.name in journals:
                            pending.extend(chunk)
                            while (end := pending.find(b'\n')) >= 0:
                                _journal_line(pending[:end], ids, journals[member.name])
                                del pending[:end + 1]
                            require(len(pending) <= MAX_JOURNAL_LINE_BYTES, 'journal line too large')
                require(size == member.size, 'archive member length differs')
                if member.name in journals:
                    require(not pending, 'journal has an incomplete final line')
                    journal_counts[member.name] = len(ids)
                hashes[member.name] = checksum.hexdigest()
                if capture:
                    metadata[member.name] = json_object(blob)
    except (tarfile.TarError, EOFError, OSError, zlib.error) as error:
        raise ValueError('archive stream is invalid') from error
    return hashes, metadata, journal_counts


def _check_closure(metadata):
    launch, closed, state, exits = (metadata['coverage-v1/' + name] for name in
        ('worker-launch.json', 'worker-exit.json', 'state.json', 'arm-exits.json'))
    require(type(closed.get('returncode')) is int and closed['returncode'] == 0
            and type(closed.get('pid')) is int and closed['pid'] > 0
            and type(launch.get('pid')) is int and closed['pid'] == launch['pid']
            and launch.get('credential_environment_present') is False,
            'actual worker exit or credential closure differs')
    require(launch.get('network') == 'private loopback-only namespace'
            and metadata['coverage-v1/read-only-inputs.json'].get('network_interfaces') == ['lo'],
            'worker network closure differs')
    require(state.get('phase') == 'COMPLETE' and type(state.get('model_calls')) is int
            and state['model_calls'] == 0 and state.get('code_pins_unchanged') is True,
            'worker state closure differs')
    require(set(exits) == set(COUNTS) and all(isinstance(row, dict)
            and type(row.get('returncode')) is int and row['returncode'] == 0
            and type(row.get('pid')) is int and row['pid'] > 0 for row in exits.values()),
            'four successful actual arm exits are required')
    finish = metadata['coverage-v1/worker-finish.json'].get('wall_s')
    require(type(finish) in (int, float) and math.isfinite(finish) and finish >= 0,
            'worker finish closure differs')
    restored, restore_exit = metadata['restore-state.json'], metadata['restore-exit.json']
    require(restored.get('phase') == 'COMPLETE'
            and restored.get('source58_and_source60_verified') is True
            and type(restored.get('model_calls')) is int and restored['model_calls'] == 0
            and type(restore_exit.get('returncode')) is int and restore_exit['returncode'] == 0,
            'input restoration closure differs')
    return closed, launch, state, exits


def _check_sources(hashes, metadata):
    for name, constant in FIXED_PINS.items():
        require(hashes.get(name) == globals()[constant], 'source freeze, configuration or candidate pin differs')
    original = pin_map(metadata['baseline-source/research/v45-goal/source-freeze.json'])
    require(metadata['source/research/v45-goal/source-freeze.json'] == original,
            'candidate original source freeze differs')
    sources = {'baseline': {name: pin for name, pin in original.items() if name.startswith('src/')},
               'candidate': pin_map(metadata['source/source-freeze.json'])}
    candidate = metadata['source/candidate.json']
    require(candidate == metadata['CANDIDATE.json']
            and candidate.get('files_sha256') == sources['candidate']
            and candidate.get('production_files') == SOURCE_COUNTS['candidate']
            and candidate.get('baseline_freeze_sha256') == BASELINE_FREEZE_SHA
            and candidate.get('configuration_sha256') == CONFIG_SHA
            and candidate.get('corpus_sha256') == POOL_SHA
            and candidate.get('cache_version') == 8 and candidate.get('semantic_version') == 36,
            'candidate source lineage differs')
    for arm, prefix in (('baseline', 'baseline-source/'), ('candidate', 'source/')):
        source = sources[arm]
        require(len(source) == SOURCE_COUNTS[arm] and all(name.startswith('src/') for name in source),
                'source inventory count differs')
        actual = {name.removeprefix(prefix): pin for name, pin in hashes.items()
                  if name.startswith(prefix + 'src/')}
        require(actual == source, 'source inventory or file hash differs')
    return {arm: len(source) for arm, source in sources.items()}


def _check_input_receipts(metadata, hashes, checkpoint):
    inputs = metadata['INPUTS.json']
    require(inputs.get('candidate_freeze_sha256') == CANDIDATE_FREEZE_SHA,
            'input candidate freeze pin differs')
    datasets = inputs.get('datasets')
    require(isinstance(datasets, dict) and set(datasets) == {'train100', 'public1000'},
            'input dataset inventory differs')
    for name in ('raw_sha256', 'prepared_sha256', 'parent_raw_archive', 'parent_prepared_checkpoint'):
        require(isinstance(checkpoint.get(name), dict) and set(checkpoint[name]) == set(datasets),
                'input checkpoint receipt inventory differs')
    for cohort, count in (('train100', 100), ('public1000', 1000)):
        dataset, receipt = datasets[cohort], metadata[f'receipts/{cohort}.json']
        require(isinstance(dataset, dict) and dataset.get('receipt_sha256') == hashes[f'receipts/{cohort}.json']
                and type(dataset.get('questions')) is int and dataset['questions'] == count,
                'input restoration receipt pin or count differs')
        raw, prepared = pin_map(receipt.get('split_sha256')), pin_map(receipt.get('baseline_prepared_sha256'))
        require(type(receipt.get('returncode')) is int and receipt['returncode'] == 0
                and receipt.get('reference_content_copied') is False
                and receipt.get('prior_predictions_copied') is False,
                'blind input restoration closure differs')
        require(bool(raw) and bool(prepared) and type(dataset.get('raw_files')) is int
                and type(dataset.get('prepared_files')) is int
                and len(raw) == dataset['raw_files'] and len(prepared) == dataset['prepared_files']
                and checkpoint.get('raw_sha256', {}).get(cohort) == raw
                and checkpoint.get('prepared_sha256', {}).get(cohort) == prepared
                and checkpoint.get('parent_raw_archive', {}).get(cohort) == receipt.get('raw_archive')
                and checkpoint.get('parent_prepared_checkpoint', {}).get(cohort) == receipt.get('prepared_archive'),
                'input parent receipt inventory differs')


def verify(archive_path, pointer, expected_code_receipt):
    """Return a hash-bound source-only closure receipt; never load or grade a model."""
    pointer = json_object(bounded_file(pointer)) if not isinstance(pointer, dict) else pointer
    revision, remote_path = pointer.get('revision'), pointer.get('path_in_repo')
    require(isinstance(revision, str) and re.fullmatch('[0-9a-f]{40}', revision) is not None,
            'invalid checkpoint pointer revision')
    safe_name(remote_path)
    require(remote_path.startswith(PREFIX + '/') and remote_path.endswith('.tar.gz')
            and pointer.get('repo_id', REPO) == REPO, 'checkpoint pointer repository or epoch differs')
    with Path(archive_path).open('rb') as stream:
        archive_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    require(archive_sha == pointer.get('archive_sha256'), 'archive hash differs from pointer')
    code_bytes = bounded_file(expected_code_receipt)
    code = pin_map(json_object(code_bytes))
    require(set(code) == CODE_PATHS, 'expected code receipt must list exactly thirteen files')
    hashes, metadata, journal_counts = stream_members(archive_path)
    required = CAPTURE_NAMES | CLOSURE_NAMES | RUN_NAMES | set(FIXED_PINS) | CODE_PATHS
    require(required <= set(hashes), 'required archive closure member is missing')
    checkpoint = metadata['checkpoint.json']
    files = pin_map(checkpoint.get('files_sha256'))
    require('checkpoint.json' not in files and set(files) == set(hashes) - {'checkpoint.json'},
            'checkpoint member inventory differs')
    require(all(hashes[name] == pin for name, pin in files.items()), 'checkpoint member hash differs')
    require(checkpoint.get('questions_completed') == COUNTS
            and all(type(value) is int for value in checkpoint['questions_completed'].values())
            and checkpoint.get('actual_worker_exit_recorded') is True,
            'terminal checkpoint counts or actual exit differs')
    require(all(journal_counts.get(f'coverage-v1/runs/{run}/coverage.jsonl') == count
                for run, count in COUNTS.items()), 'journal question count differs')
    for name in checkpoint:
        if name in pointer:
            require(pointer[name] == checkpoint[name], 'checkpoint pointer manifest differs')
    require(hashes['CODE.json'] == digest(code_bytes) and metadata['CODE.json'] == code
            and metadata['coverage-code.json'] == code
            and all(hashes.get(name) == pin for name, pin in code.items()),
            'expected code receipt bytes or pinned code differs')
    closed, launch, state, exits = _check_closure(metadata)
    source_counts = _check_sources(hashes, metadata)
    _check_input_receipts(metadata, hashes, checkpoint)
    return {'status': 'VERIFIED_TERMINAL_SOURCE_ARCHIVE', 'repo_id': REPO,
        'revision': revision, 'path_in_repo': remote_path, 'archive_sha256': archive_sha,
        'checkpoint_sha256': hashes['checkpoint.json'], 'files_sha256': files,
        'archive_member_count': len(hashes), 'questions_completed': dict(COUNTS),
        'actual_worker_exit_recorded': True, 'worker_exit': closed,
        'worker_launch': {name: launch[name] for name in ('pid', 'credential_environment_present', 'network')},
        'arm_exits': exits, 'phase': state['phase'], 'model_calls': state['model_calls'],
        'code_pins_unchanged': True, 'code_receipt_sha256': digest(code_bytes),
        'source_file_counts': source_counts, 'baseline_freeze_sha256': BASELINE_FREEZE_SHA,
        'candidate_freeze_sha256': CANDIDATE_FREEZE_SHA, 'candidate_manifest_sha256': CANDIDATE_SHA,
        'configuration_sha256': CONFIG_SHA,
        **{name: checkpoint[name] for name in ('raw_sha256', 'prepared_sha256',
            'parent_raw_archive', 'parent_prepared_checkpoint')}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--pointer', type=Path, required=True)
    parser.add_argument('--code-receipt', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.archive, args.pointer, args.code_receipt)
    except (ValueError, OSError) as error:
        parser.exit(1, f'Archive verification failed: {error}\n')
    rendered = json.dumps(result, indent=2, allow_nan=False) + '\n'
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end='')


if __name__ == '__main__':
    main()
