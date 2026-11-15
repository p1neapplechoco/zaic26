"""Matched policy wrappers retain the original fictional archive/checkpoint gates."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import tarfile

import pytest

from test_resume_checkpoint import tree, put
from test_verify_resume_archive import archive_fixture, encoded, sha

HERE = Path(__file__).resolve().parent
ADDITIONS = {'runtime/matched_arm.py', 'runtime/matched_hints.py',
    'context/MATCHED_HINTS.json', 'context/VERIFIED_PARENT_AUDIT.json', 'MATCHED_PROTOCOL.md',
    'matched_compare.py', 'trace_compare.py', 'matched_checkpoint.py', 'verify_matched_archive.py',
    'matched_setup.py', 'coverage_worker.py', 'verify_resume_archive.py'}


def implementation(name):
    path = HERE / (name + '.py')
    assert path.is_file(), 'matched archive policy implementation missing'
    spec = importlib.util.spec_from_file_location('fictional_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def matched_tree(tree):
    module = implementation('matched_checkpoint')
    code = json.loads((tree / 'CODE.json').read_bytes())
    for name in module.CODE_PATHS:
        if name not in code:
            code[name] = sha((tree / name).read_bytes()) if (tree / name).is_file() else put(tree / name, b'# fictional new code\n')
    put(tree / 'CODE.json', code)
    put(tree / 'coverage-code.json', code)
    return module, tree


def test_checkpoint_admits_only_exact_new_inventory_and_preserves_exclusions(matched_tree):
    module, root = matched_tree
    original = module.original()
    assert len(module.CODE_PATHS) == 26
    assert 'INPUTS.json' in module.CODE_PATHS
    assert module.CODE_PATHS == implementation('verify_matched_archive').CODE_PATHS
    assert ADDITIONS <= module.CODE_PATHS
    payload, manifest = module.payload_at(root)
    assert module.CODE_PATHS <= set(payload)
    assert manifest['actual_worker_exit_recorded'] is False
    assert not any(b'EXCLUDED' in blob or b'RAW BUSINESS' in blob or b'PREPARED DB' in blob
                   for blob in payload.values())
    assert original.PREFIX == module.PREFIX
    assert original.CODE_PATHS == original.REQUIRED_CODE_PATHS == module.CODE_PATHS


@pytest.mark.parametrize('name', ['build_candidate.py', 'runtime/native_arm.py', 'context/MATCHED_HINTS.json', 'INPUTS.json'])
def test_checkpoint_requires_every_old_and_new_code_member(matched_tree, name):
    module, root = matched_tree
    code = json.loads((root / 'CODE.json').read_bytes())
    del code[name]
    put(root / 'CODE.json', code)
    with pytest.raises(ValueError, match='inventory'):
        module.payload_at(root)


def test_checkpoint_rejects_secret_inventory_symlinks_and_environment_leaks(matched_tree, monkeypatch):
    module, root = matched_tree
    code = json.loads((root / 'CODE.json').read_bytes())
    put(root / 'CODE.json', {**code, 'env/token.json': 'a' * 64})
    with pytest.raises(ValueError, match='inventory'):
        module.payload_at(root)
    put(root / 'CODE.json', code)
    selected = root / 'context/MATCHED_HINTS.json'
    selected.unlink()
    selected.symlink_to(root / 'secrets.json')
    with pytest.raises(ValueError, match='symlink'):
        module.payload_at(root)
    selected.unlink()
    selected.write_bytes(b'# fictional new code\n')
    secret = 'hf_fictional_matched_secret_value'
    monkeypatch.setenv('HF_TOKEN', secret)
    put(root / 'coverage-v1/state.json', {'phase': secret})
    with pytest.raises(ValueError) as error:
        module.payload_at(root)
    assert secret not in str(error.value)


@pytest.mark.parametrize('wrapper,helper', [('matched_checkpoint', 'resume_checkpoint.py'),
                                         ('verify_matched_archive', 'verify_resume_archive.py')])
def test_changed_original_helper_is_rejected_before_execution(tmp_path, monkeypatch, wrapper, helper):
    module = implementation(wrapper)
    (tmp_path / helper).write_text("raise RuntimeError('must never execute')\n")
    monkeypatch.setattr(module, 'HERE', tmp_path)
    with pytest.raises(ValueError, match='original.*pin'):
        module.original()


@pytest.fixture
def matched_archive(archive_fixture, tmp_path, monkeypatch):
    legacy, code_path, pack = archive_fixture
    module = implementation('verify_matched_archive')
    hints = implementation('matched_hints')
    baseline = {'one.py': sha(b'# baseline\n'), 'examples.jsonl': sha(b'{}\n')}
    candidate = {**baseline, 'two.py': sha(b'# helper\n')}
    runtime = {name: sha(b'# fictional code\n') for name in hints.RUNTIME}
    monkeypatch.setattr(hints, 'RUNTIME', runtime)
    monkeypatch.setattr(hints, 'FIXED', {**runtime, 'source/original-freeze': legacy.BASELINE_FREEZE_SHA,
                                      'source/config': legacy.CONFIG_SHA})
    monkeypatch.setattr(hints, 'EXTRA_FIXED', {'source/candidate-freeze': legacy.CANDIDATE_FREEZE_SHA,
                                            'source/candidate-manifest': legacy.CANDIDATE_SHA})
    monkeypatch.setattr(hints, 'SOURCE_DIGESTS', {arm: hints.sha(hints.encoded(value))
        for arm, value in (('baseline', baseline), ('candidate', candidate))})
    parent_files = {**runtime, **{'baseline-source/src/' + n: p for n, p in baseline.items()},
                    **{'source/src/' + n: p for n, p in candidate.items()}}
    locator = {'repo_id': hints.REPO, 'revision': '3' * 40, 'path_in_repo': hints.PREFIX + 'parent.tar.gz',
               'archive_sha256': 'd' * 64, 'checkpoint_sha256': 'e' * 64}
    raw = {cohort: {'questions.jsonl': 'a' * 64} for cohort in hints.COHORTS}
    prepared = {cohort: {'db/business.duckdb': 'b' * 64} for cohort in hints.COHORTS}
    parent = {**locator, 'status': 'VERIFIED_TERMINAL_SOURCE_ARCHIVE', 'phase': 'COMPLETE',
        'model_calls': 0, 'code_pins_unchanged': True, 'actual_worker_exit_recorded': True,
        'questions_completed': legacy.COUNTS, 'source_file_counts': legacy.SOURCE_COUNTS,
        'baseline_freeze_sha256': legacy.BASELINE_FREEZE_SHA, 'candidate_freeze_sha256': legacy.CANDIDATE_FREEZE_SHA,
        'candidate_manifest_sha256': legacy.CANDIDATE_SHA, 'configuration_sha256': legacy.CONFIG_SHA,
        'raw_sha256': raw, 'prepared_sha256': prepared, 'files_sha256': parent_files}
    artifact = {'format': 1, 'parent': locator, 'verified_audit_sha256': sha(encoded(parent)),
                'sources': {'baseline': baseline, 'candidate': candidate}, 'cohorts': {}}
    for cohort, count in hints.COHORTS.items():
        parents = {arm: {'study.json': 'f' * 64, 'coverage.jsonl': '1' * 64} for arm in ('baseline', 'candidate')}
        for arm, files in parents.items():
            for name, pin in files.items():
                parent_files[f'coverage-v1/runs/{cohort}-{arm}/{name}'] = pin
        rows = [{'question_metadata': {'id': f'{cohort}-{i}', 'business_id': 'fictional',
            'question': f'Fictional question {i}', 'as_of_date': '2038-02-04'}, 'candidate_hints': []}
            for i in range(count)]
        artifact['cohorts'][cohort] = {'fixed': {'baseline': hints.FIXED,
            'candidate': {**hints.FIXED, **hints.EXTRA_FIXED}}, 'split': raw[cohort], 'prepared': prepared[cohort],
            'questions_sha256': raw[cohort]['questions.jsonl'], 'question_ids': [r['question_metadata']['id'] for r in rows],
            'business_ids': ['fictional'], 'parent_files_sha256': parents, 'rows': rows}
    artifact['verified_audit_sha256'] = sha(encoded(parent))
    monkeypatch.setattr(module, 'original', lambda: legacy)
    monkeypatch.setattr(module, 'hint_helper', lambda: hints)

    def create(*, mutate=None, pointer_prefix=None, omit=(), extra=(), checkpoint_change=None, historical=False):
        def change(members):
            for name in ADDITIONS:
                members[name] = b'# fictional added code\n'
            for name in ('resume_checkpoint.py', 'verify_resume_archive.py'):
                members[name] = (HERE / name).read_bytes()
            members['runtime/matched_hints.py'] = (HERE / 'matched_hints.py').read_bytes()
            members['context/VERIFIED_PARENT_AUDIT.json'] = encoded(parent)
            members['context/MATCHED_HINTS.json'] = encoded(artifact)
            if mutate:
                mutate(members)
            paths = module.CODE_PATHS - ({'INPUTS.json'} if historical else set())
            code = {name: sha(members[name]) for name in paths if name not in omit}
            members['CODE.json'] = members['coverage-code.json'] = encoded(code)
            code_path.write_bytes(encoded(code))
        path, pointer, checkpoint = pack(change=change, omit=omit, extra=extra, checkpoint_change=checkpoint_change)
        pointer['path_in_repo'] = (pointer_prefix or module.PREFIX) + '/fictional-terminal.tar.gz'
        return path, pointer, checkpoint
    return module, code_path, create


def test_matched_verifier_retains_full_streaming_closure_and_binds_context(matched_archive):
    module, code, create = matched_archive
    archive, pointer, _ = create()
    result = module.verify(archive, pointer, code)
    assert result['status'] == 'VERIFIED_TERMINAL_SOURCE_ARCHIVE'
    assert sum(result['questions_completed'].values()) == 2200
    assert result['actual_worker_exit_recorded'] is True
    assert result['model_calls'] == 0
    assert result['matched_context']['hint_sha256'] == result['files_sha256']['context/MATCHED_HINTS.json']
    assert result['matched_context']['parent_audit_sha256'] == result['files_sha256']['context/VERIFIED_PARENT_AUDIT.json']


def test_reader_accepts_exact_historical_25_and_new_26_input_pinned_inventory(matched_archive):
    module, code, create = matched_archive
    for historical, count in ((False, 26), (True, 25)):
        archive, pointer, _ = create(historical=historical)
        receipt = json.loads(code.read_bytes())
        assert len(receipt) == count
        assert ('INPUTS.json' in receipt) is not historical
        result = module.verify(archive, pointer, code)
        assert result['code_receipt_sha256'] == sha(code.read_bytes())
        assert result['files_sha256']['INPUTS.json']


@pytest.mark.parametrize('mutation', ['hint_parent', 'parent_inputs', 'hint_inputs', 'hint_source', 'hint_shape', 'hint_order'])
def test_matched_verifier_rejects_resealed_wrong_context_bindings(matched_archive, mutation):
    module, code, create = matched_archive
    def change(members):
        name = 'context/VERIFIED_PARENT_AUDIT.json' if mutation == 'parent_inputs' else 'context/MATCHED_HINTS.json'
        value = json.loads(members[name])
        if mutation == 'hint_parent':
            value['verified_audit_sha256'] = '0' * 64
        elif mutation == 'parent_inputs':
            value['raw_sha256']['train100']['questions.jsonl'] = '0' * 64
        elif mutation == 'hint_inputs':
            value['cohorts']['train100']['prepared']['db/business.duckdb'] = '0' * 64
        elif mutation == 'hint_source':
            value['sources']['baseline']['one.py'] = '0' * 64
        elif mutation == 'hint_shape':
            value['answers'] = []
        else:
            value['cohorts']['train100']['rows'].reverse()
        members[name] = encoded(value)
    archive, pointer, _ = create(mutate=change)
    with pytest.raises(ValueError):
        module.verify(archive, pointer, code)


def test_old_epoch_and_incomplete_or_nonregular_archives_still_fail(matched_archive):
    module, code, create = matched_archive
    archive, pointer, _ = create(pointer_prefix='experiments/v45-request-contract/2026-11-15/resume-coverage-v1/checkpoints')
    with pytest.raises(ValueError, match='epoch'):
        module.verify(archive, pointer, code)
    archive, pointer, _ = create(checkpoint_change=lambda c: c.update(actual_worker_exit_recorded=False))
    with pytest.raises(ValueError, match='exit'):
        module.verify(archive, pointer, code)
    member = tarfile.TarInfo('forbidden-link'); member.type = tarfile.SYMTYPE; member.linkname = 'context/MATCHED_HINTS.json'
    archive, pointer, _ = create(extra=[(member, b'')])
    with pytest.raises(ValueError, match='regular'):
        module.verify(archive, pointer, code)


@pytest.mark.parametrize('name', ['context/MATCHED_HINTS.json', 'verify_resume_archive.py'])
def test_verifier_requires_every_new_code_pin(matched_archive, name):
    module, code, create = matched_archive
    archive, pointer, _ = create(omit=[name])
    with pytest.raises(ValueError, match='exactly|inventory'):
        module.verify(archive, pointer, code)
