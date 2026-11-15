"""Fictional streaming archives only; no network, model, or real journals."""
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

HERE = Path(__file__).resolve().parent


def implementation():
    path = HERE / 'verify_resume_archive.py'
    assert path.is_file(), 'streaming archive verifier is not implemented'
    spec = importlib.util.spec_from_file_location('fictional_resume_archive_verifier', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def encoded(value):
    return (json.dumps(value, indent=2) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def archive_fixture(tmp_path, monkeypatch):
    verifier = implementation()
    payload = {}
    code_names = (
        'runtime/native_arm.py', 'runtime/support/protocol.py', 'runtime/support/run_study.py',
        'coverage-v1/worker.py', 'coverage-v1/launcher.py', 'build_candidate.py', 'rolling.py',
        'statistic.py', 'CANDIDATE.json', 'RESUME_PROTOCOL.md', 'resume_compare.py',
        'resume_checkpoint.py', 'compare_coverage.py')
    baseline = {'src/one.py': sha(b'# baseline\n'), 'src/examples.jsonl': sha(b'{}\n')}
    candidate = {**baseline, 'src/two.py': sha(b'# helper\n')}
    baseline_freeze = encoded({**baseline, 'README.md': 'a' * 64})
    candidate_freeze = encoded(candidate)
    config = encoded({'samples': 1})
    candidate_manifest = encoded({'baseline_freeze_sha256': sha(baseline_freeze),
        'configuration_sha256': sha(config), 'corpus_sha256': sha(b'{}\n'),
        'files_sha256': candidate, 'production_files': 3, 'cache_version': 8,
        'semantic_version': 36})
    for name in code_names:
        payload[name] = candidate_manifest if name == 'CANDIDATE.json' else b'# fictional code\n'
    code = encoded({name: sha(payload[name]) for name in code_names})
    payload.update({'CODE.json': code, 'coverage-code.json': code,
        'RESTORE_CODE.json': encoded({'restore.py': 'd' * 64}),
        'restore-state.json': encoded({'phase': 'COMPLETE', 'source58_and_source60_verified': True,
                                      'model_calls': 0}),
        'restore-exit.json': encoded({'returncode': 0}), 'restore-job.json': encoded({'pid': 101}),
        'coverage-v1/state.json': encoded({'phase': 'COMPLETE', 'model_calls': 0,
                                         'code_pins_unchanged': True}),
        'coverage-v1/worker-exit.json': encoded({'pid': 123, 'returncode': 0}),
        'coverage-v1/worker-launch.json': encoded({'pid': 123,
            'credential_environment_present': False, 'network': 'private loopback-only namespace'}),
        'coverage-v1/worker-finish.json': encoded({'wall_s': 1}),
        'coverage-v1/job.json': encoded({'pid': 122}),
        'coverage-v1/read-only-inputs.json': encoded({'paths': ['/baseline', '/source'],
            'mountinfo': 'fictional read-only mounts', 'network_interfaces': ['lo']})})
    runs = ('train100-baseline', 'train100-candidate', 'public1000-baseline', 'public1000-candidate')
    counts = dict(zip(runs, (100, 100, 1000, 1000)))
    payload['coverage-v1/arm-exits.json'] = encoded({run: {'pid': 200 + i, 'returncode': 0}
                                                  for i, run in enumerate(runs)})
    for run, count in counts.items():
        payload[f'coverage-v1/runs/{run}/coverage.jsonl'] = b''.join(
            json.dumps({'id': str(i), 'question': 'fictional'}).encode() + b'\n' for i in range(count))
        payload[f'coverage-v1/runs/{run}/study.json'] = b'{"status":"COMPLETE","large":"' + b'x' * 4096 + b'"}'
        payload[f'coverage-v1/runs/{run}/admission.json'] = encoded({'status': 'PASS'})
    for prefix in ('baseline-source/', 'source/'):
        payload[prefix + 'research/v45-goal/source-freeze.json'] = baseline_freeze
        payload[prefix + 'research/v45-goal/candidate-config.json'] = config
        payload[prefix + 'src/one.py'] = b'# baseline\n'
        payload[prefix + 'src/examples.jsonl'] = b'{}\n'
    payload['source/source-freeze.json'] = candidate_freeze
    payload['source/candidate.json'] = candidate_manifest
    payload['source/src/two.py'] = b'# helper\n'
    datasets = {}
    raw, prepared, raw_parents, prepared_parents = {}, {}, {}, {}
    for cohort in ('train100', 'public1000'):
        receipt = {'returncode': 0, 'reference_content_copied': False, 'prior_predictions_copied': False,
            'split_sha256': {'questions.jsonl': 'a' * 64},
            'baseline_prepared_sha256': {'db/business.duckdb': 'b' * 64},
            'raw_archive': {'revision': 'c' * 40, 'path': 'raw.tar.gz', 'sha256': 'd' * 64},
            'prepared_archive': {'revision': 'e' * 40, 'path': 'prepared.tar.gz', 'sha256': 'f' * 64}}
        data = encoded(receipt)
        payload[f'receipts/{cohort}.json'] = data
        datasets[cohort] = {'receipt': f'/fictional/{cohort}/input-restore.json',
            'receipt_sha256': sha(data), 'questions': 100 if cohort == 'train100' else 1000,
            'raw_files': 1, 'prepared_files': 1}
        raw[cohort], prepared[cohort] = receipt['split_sha256'], receipt['baseline_prepared_sha256']
        raw_parents[cohort], prepared_parents[cohort] = receipt['raw_archive'], receipt['prepared_archive']
    payload['INPUTS.json'] = encoded({'baseline_source': '/baseline', 'datasets': datasets,
                                    'candidate_freeze_sha256': sha(candidate_freeze)})
    manifest = {'questions_completed': counts, 'actual_worker_exit_recorded': True,
        'raw_sha256': raw, 'prepared_sha256': prepared, 'parent_raw_archive': raw_parents,
        'parent_prepared_checkpoint': prepared_parents}
    code_receipt = tmp_path / 'RESUME_CODE.json'
    code_receipt.write_bytes(code)
    for name, value in {'BASELINE_FREEZE_SHA': sha(baseline_freeze),
        'CANDIDATE_FREEZE_SHA': sha(candidate_freeze), 'CANDIDATE_SHA': sha(candidate_manifest),
        'CONFIG_SHA': sha(config), 'POOL_SHA': sha(b'{}\n'),
        'SOURCE_COUNTS': {'baseline': 2, 'candidate': 3}}.items():
        monkeypatch.setattr(verifier, name, value)

    def pack(*, change=None, omit=(), extra=(), stale_manifest=False, checkpoint_change=None):
        members = deepcopy(payload)
        if change:
            change(members)
        for name in omit:
            members.pop(name)
        checkpoint = {**manifest, 'files_sha256': {name: sha(data) for name, data in members.items()}}
        if stale_manifest:
            checkpoint['files_sha256']['runtime/native_arm.py'] = '0' * 64
        if checkpoint_change:
            checkpoint_change(checkpoint)
        members['checkpoint.json'] = encoded(checkpoint)
        path = tmp_path / 'checkpoint.tar.gz'
        with tarfile.open(path, 'w:gz') as archive:
            for name, data in members.items():
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
            for member, data in extra:
                archive.addfile(member, io.BytesIO(data))
        pointer = {'revision': '1' * 40,
            'path_in_repo': verifier.PREFIX + '/fictional-terminal.tar.gz',
            'archive_sha256': sha(path.read_bytes()), **checkpoint}
        return path, pointer, checkpoint
    return verifier, code_receipt, pack


def test_terminal_archive_returns_bound_hashes_counts_and_closure(archive_fixture):
    verifier, code, pack = archive_fixture
    path, pointer, checkpoint = pack()
    result = verifier.verify(path, pointer, code)
    assert result['revision'] == '1' * 40
    assert result['path_in_repo'] == pointer['path_in_repo']
    assert result['archive_sha256'] == pointer['archive_sha256']
    assert result['checkpoint_sha256'] == sha(encoded(checkpoint))
    assert result['files_sha256'] == checkpoint['files_sha256']
    assert result['archive_member_count'] == len(checkpoint['files_sha256']) + 1
    assert result['questions_completed'] == {'train100-baseline': 100, 'train100-candidate': 100,
        'public1000-baseline': 1000, 'public1000-candidate': 1000}
    assert result['source_file_counts'] == {'baseline': 2, 'candidate': 3}
    assert result['actual_worker_exit_recorded'] is True
    assert result['worker_exit'] == {'pid': 123, 'returncode': 0}
    assert result['model_calls'] == 0
    assert 'quality' not in result and 'grade' not in result


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'source/./file', 'source//file', 'a\\b'])
def test_unsafe_tar_paths_are_rejected(archive_fixture, name):
    verifier, code, pack = archive_fixture
    member = tarfile.TarInfo(name); member.size = 1
    path, pointer, _ = pack(extra=[(member, b'x')])
    with pytest.raises(ValueError, match='unsafe'):
        verifier.verify(path, pointer, code)


@pytest.mark.parametrize('kind', [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.DIRTYPE, tarfile.FIFOTYPE])
def test_nonregular_members_are_rejected(archive_fixture, kind):
    verifier, code, pack = archive_fixture
    member = tarfile.TarInfo('forbidden'); member.type = kind
    path, pointer, _ = pack(extra=[(member, b'')])
    with pytest.raises(ValueError, match='regular'):
        verifier.verify(path, pointer, code)


def test_duplicate_tar_member_is_rejected(archive_fixture):
    verifier, code, pack = archive_fixture
    member = tarfile.TarInfo('CODE.json'); member.size = 2
    path, pointer, _ = pack(extra=[(member, b'{}')])
    with pytest.raises(ValueError, match='duplicate'):
        verifier.verify(path, pointer, code)


def test_archive_and_per_file_hashes_are_checked(archive_fixture):
    verifier, code, pack = archive_fixture
    path, pointer, _ = pack()
    pointer['archive_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='archive.*hash'):
        verifier.verify(path, pointer, code)
    path, pointer, _ = pack(stale_manifest=True)
    with pytest.raises(ValueError, match='member.*hash'):
        verifier.verify(path, pointer, code)


def test_extra_or_missing_checkpoint_members_are_rejected(archive_fixture):
    verifier, code, pack = archive_fixture
    path, pointer, _ = pack()
    member = tarfile.TarInfo('unlisted'); member.size = 5
    path, pointer, _ = pack(extra=[(member, b'extra')])
    with pytest.raises(ValueError, match='inventory'):
        verifier.verify(path, pointer, code)
    path, pointer, _ = pack(omit=['coverage-v1/worker-finish.json'])
    with pytest.raises(ValueError, match='missing'):
        verifier.verify(path, pointer, code)


@pytest.mark.parametrize('name,record', [
    ('coverage-v1/worker-exit.json', {'pid': 123, 'returncode': True}),
    ('coverage-v1/worker-exit.json', {'pid': True, 'returncode': 0}),
    ('coverage-v1/worker-exit.json', {'pid': 999, 'returncode': 0}),
    ('coverage-v1/worker-launch.json', {'pid': 123, 'credential_environment_present': True}),
    ('coverage-v1/state.json', {'phase': 'RUNNING', 'model_calls': 0, 'code_pins_unchanged': True}),
    ('coverage-v1/state.json', {'phase': 'COMPLETE', 'model_calls': True, 'code_pins_unchanged': True}),
    ('coverage-v1/state.json', {'phase': 'COMPLETE', 'model_calls': 0, 'code_pins_unchanged': False}),
    ('coverage-v1/arm-exits.json', {'train100-baseline': {'pid': 201, 'returncode': 0}}),
])
def test_resealed_incomplete_closure_is_rejected(archive_fixture, name, record):
    verifier, code, pack = archive_fixture
    path, pointer, _ = pack(change=lambda members: members.__setitem__(name, encoded(record)))
    with pytest.raises(ValueError):
        verifier.verify(path, pointer, code)


def test_code_receipt_must_match_bytes_and_every_listed_file(archive_fixture):
    verifier, code, pack = archive_fixture
    path, pointer, _ = pack(change=lambda members: members.__setitem__('runtime/native_arm.py', b'drift'))
    with pytest.raises(ValueError, match='code'):
        verifier.verify(path, pointer, code)
    path, pointer, _ = pack(change=lambda members: members.__setitem__('CODE.json', code.read_bytes() + b' '))
    with pytest.raises(ValueError, match='code'):
        verifier.verify(path, pointer, code)


@pytest.mark.parametrize('name', ['baseline-source/src/one.py', 'source/src/two.py',
    'baseline-source/research/v45-goal/source-freeze.json', 'source/source-freeze.json',
    'source/research/v45-goal/candidate-config.json', 'source/candidate.json'])
def test_resealed_source_and_lineage_drift_is_rejected(archive_fixture, name):
    verifier, code, pack = archive_fixture
    path, pointer, _ = pack(change=lambda members: members.__setitem__(
        name, encoded({'drift': True}) if name.endswith('.json') else b'drift'))
    with pytest.raises(ValueError, match='source|freeze|configuration|candidate'):
        verifier.verify(path, pointer, code)


def test_journal_counts_come_from_streamed_rows_not_claimed_checkpoint(archive_fixture):
    verifier, code, pack = archive_fixture
    name = 'coverage-v1/runs/train100-baseline/coverage.jsonl'
    path, pointer, _ = pack(change=lambda members: members.__setitem__(name, b'{"id":"only-one"}\n'))
    with pytest.raises(ValueError, match='journal.*count'):
        verifier.verify(path, pointer, code)


def test_large_study_is_streamed_and_metadata_is_bounded(archive_fixture, monkeypatch):
    verifier, code, pack = archive_fixture
    monkeypatch.setattr(verifier, 'MAX_METADATA_BYTES', 1024 * 32)
    path, pointer, _ = pack(change=lambda members: members.__setitem__(
        'coverage-v1/runs/train100-baseline/study.json', b'x' * (1024 * 128)))
    def no_extract(*args, **kwargs):
        pytest.fail('archive extraction is forbidden')
    monkeypatch.setattr(tarfile.TarFile, 'extractall', no_extract)
    monkeypatch.setattr(tarfile.TarFile, 'extract', no_extract)
    verifier.verify(path, pointer, code)
    path, pointer, _ = pack(change=lambda members: members.__setitem__(
        'coverage-v1/state.json', b' ' * (1024 * 64)))
    with pytest.raises(ValueError, match='metadata.*large'):
        verifier.verify(path, pointer, code)


def test_member_size_limit_rejects_before_reading_large_payload(archive_fixture, monkeypatch):
    verifier, code, pack = archive_fixture
    monkeypatch.setattr(verifier, 'MAX_MEMBER_BYTES', 1024 * 8)
    path, pointer, _ = pack(change=lambda members: members.__setitem__(
        'coverage-v1/runs/train100-baseline/study.json', b'x' * (1024 * 9)))
    with pytest.raises(ValueError, match='member.*large'):
        verifier.verify(path, pointer, code)


def test_cli_strict_defaults_reject_fictional_lineage(archive_fixture, tmp_path):
    _, code, pack = archive_fixture
    path, pointer, _ = pack()
    pointer_path = tmp_path / 'pointer.json'; pointer_path.write_bytes(encoded(pointer))
    result = subprocess.run([sys.executable, str(HERE / 'verify_resume_archive.py'), str(path),
        '--pointer', str(pointer_path), '--code-receipt', str(code)], capture_output=True, text=True)
    assert result.returncode != 0
    assert 'Traceback' not in result.stderr


def test_concatenated_gzip_tar_members_cannot_hide_from_inventory(archive_fixture):
    verifier, code, pack = archive_fixture
    path, pointer, _ = pack()
    hidden = io.BytesIO()
    with tarfile.open(fileobj=hidden, mode='w:gz') as archive:
        member = tarfile.TarInfo('../hidden'); member.size = 1
        archive.addfile(member, io.BytesIO(b'x'))
    with path.open('ab') as stream:
        stream.write(hidden.getvalue())
    pointer['archive_sha256'] = sha(path.read_bytes())
    with pytest.raises(ValueError, match='unsafe|invalid'):
        verifier.verify(path, pointer, code)


@pytest.mark.parametrize('replacement', [b'{"id":"duplicate"}\n' * 100, b'{"id":"unterminated"}',
                                        b'{"id":true}\n'])
def test_invalid_journal_identity_or_unterminated_row_is_rejected(archive_fixture, replacement):
    verifier, code, pack = archive_fixture
    name = 'coverage-v1/runs/train100-baseline/coverage.jsonl'
    path, pointer, _ = pack(change=lambda members: members.__setitem__(name, replacement))
    with pytest.raises(ValueError, match='journal'):
        verifier.verify(path, pointer, code)


@pytest.mark.parametrize('field,value', [('revision', 'floating-main'), ('repo_id', 'somebody/public'),
    ('path_in_repo', 'experiments/wrong-epoch/terminal.tar.gz'), ('actual_worker_exit_recorded', False)])
def test_pointer_identity_and_terminal_claim_are_bound(archive_fixture, field, value):
    verifier, code, pack = archive_fixture
    path, pointer, _ = pack()
    pointer[field] = value
    with pytest.raises(ValueError, match='pointer'):
        verifier.verify(path, pointer, code)


def test_checkpoint_counts_require_integers(archive_fixture):
    verifier, code, pack = archive_fixture
    def change(checkpoint):
        checkpoint['questions_completed'] = {key: float(value)
                                            for key, value in checkpoint['questions_completed'].items()}
    path, pointer, _ = pack(checkpoint_change=change)
    with pytest.raises(ValueError, match='counts'):
        verifier.verify(path, pointer, code)


@pytest.mark.parametrize('field', ['raw_sha256', 'prepared_sha256', 'parent_raw_archive',
                                 'parent_prepared_checkpoint'])
def test_malformed_checkpoint_parent_maps_raise_validation_errors(archive_fixture, field):
    verifier, code, pack = archive_fixture
    path, pointer, _ = pack(checkpoint_change=lambda checkpoint: checkpoint.__setitem__(field, []))
    with pytest.raises(ValueError, match='input'):
        verifier.verify(path, pointer, code)


def test_journal_id_storage_is_bounded(archive_fixture):
    verifier, code, pack = archive_fixture
    name = 'coverage-v1/runs/train100-baseline/coverage.jsonl'
    rows = b''.join(json.dumps({'id': str(i) + 'x' * 2048}).encode() + b'\n' for i in range(100))
    path, pointer, _ = pack(change=lambda members: members.__setitem__(name, rows))
    with pytest.raises(ValueError, match='journal id'):
        verifier.verify(path, pointer, code)
