"""Fictional full-cohort hint artifacts; no benchmark journals or model calls."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False) + '\n').encode()


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def implementation():
    path = HERE / 'matched_hints.py'
    assert path.is_file(), 'matched hint implementation is missing'
    spec = importlib.util.spec_from_file_location('fictional_matched_hints', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def audit(tmp_path):
    root = tmp_path / 'coverage-v1'
    files = {}

    def save(relative, value, *, journal=False):
        blob = b''.join(encoded(row) for row in value) if journal else encoded(value)
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
        files['coverage-v1/' + relative] = sha(blob)

    freeze_path = HERE.parent / 'v45-goal/source-freeze.json'
    candidate_path = HERE / 'CANDIDATE.json'
    baseline = {n.removeprefix('src/'): pin for n, pin in json.loads(freeze_path.read_text()).items()
                if n.startswith('src/')}
    candidate = {n.removeprefix('src/'): pin for n, pin in json.loads(candidate_path.read_text())['files_sha256'].items()}
    code = json.loads((HERE / 'RESUME_CODE.json').read_text())
    files.update(code)
    files.update({'baseline-source/src/' + n: pin for n, pin in baseline.items()})
    files.update({'source/src/' + n: pin for n, pin in candidate.items()})
    for prefix in ('baseline-source/', 'source/'):
        files[prefix + 'research/v45-goal/source-freeze.json'] = sha(freeze_path.read_bytes())
        files[prefix + 'research/v45-goal/candidate-config.json'] = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
    files['source/source-freeze.json'] = 'c4079899d1007386fd444b3db775cda85722b6df01888261a0d712f4a734bffe'
    files['source/candidate.json'] = sha(candidate_path.read_bytes())
    raw, prepared, questions, snapshots = {}, {}, {}, {}
    counts = {'train100': 100, 'public1000': 1000}
    exits = {f'{cohort}-{arm}': {'pid': 20 + i, 'returncode': 0}
             for i, (cohort, arm) in enumerate((c, a) for c in counts for a in ('baseline', 'candidate'))}
    save('worker-launch.json', {'pid': 17, 'credential_environment_present': False,
                               'network': 'private loopback-only namespace'})
    save('worker-exit.json', {'pid': 17, 'returncode': 0})
    save('state.json', {'phase': 'COMPLETE', 'model_calls': 0, 'code_pins_unchanged': True})
    save('arm-exits.json', exits)
    save('worker-finish.json', {'wall_s': 0.5})
    save('read-only-inputs.json', {'network_interfaces': ['lo']})
    for cohort, count in counts.items():
        business = 'fictional_' + cohort
        questions[cohort] = [dict(id=f'{cohort}-{i}', business_id=business,
            question=f'Fictional Juniper question {i}', as_of_date='2038-02-04') for i in range(count)]
        raw[cohort] = {'questions.jsonl': sha(b''.join(encoded(q) for q in questions[cohort])),
                       'rulebook.md': 'a' * 64, 'calendar.csv': 'b' * 64}
        paths = {'db': f'db/{business}.duckdb', 'cache_metadata': f'db/{business}.meta.json',
                 'semantic_db': f'sem/{business}.sem.duckdb', 'semantic_metadata': f'sem/{business}.semantic.json'}
        prepared[cohort] = {name: sha(name.encode()) for name in paths.values()}
        metadata = {'cache_version': 8, 'semantic_version': 36, 'businesses': {business: {
            'files_sha256': {role: prepared[cohort][name] for role, name in paths.items()},
            'cache_metadata': {'fingerprint': [8, ['fictional.csv', 1, 'c' * 64]]},
            'semantic_metadata': {'version': 36, 'status': 'ok'}}}}
        for arm, source in (('baseline', baseline), ('candidate', candidate)):
            fixed = {'/old/runtime/native_arm.py': code['runtime/native_arm.py'],
                     '/old/support/protocol.py': code['runtime/support/protocol.py'],
                     '/old/support/run_study.py': code['runtime/support/run_study.py'],
                     '/old/source/research/v45-goal/source-freeze.json': files['baseline-source/research/v45-goal/source-freeze.json'],
                     '/old/source/research/v45-goal/candidate-config.json': files['baseline-source/research/v45-goal/candidate-config.json']}
            if arm == 'candidate':
                fixed.update({'/old/source/source-freeze.json': files['source/source-freeze.json'],
                              '/old/source/candidate.json': files['source/candidate.json']})
            snapshot = {'source': source, 'split': raw[cohort], 'prepared': prepared[cohort], 'fixed': fixed}
            snapshots[cohort, arm] = deepcopy(snapshot)
            rows = [dict(id=q['id'], business_id=business, question_metadata=q,
                question_sha256=sha(json.dumps(q, sort_keys=True, ensure_ascii=False).encode()),
                candidate_hints=[] if i else [dict(value='Juniper 007', score=0.7, where=['catalog.name']),
                    dict(value='JUNIPER 007', score=0.7, where=['catalog.name'])],
                contract={'fictional': 'excluded'}, request={'fictional': 'excluded'},
                new_proof_names=['excluded'], native_result={'answer': 'excluded'})
                for i, q in enumerate(questions[cohort])]
            if arm == 'candidate':
                rows[0]['candidate_hints'] = [dict(value='Candidate-only literal', score=1.0, where=[])]
            save(f'runs/{cohort}-{arm}/coverage.jsonl', rows, journal=True)
            manifest = {'status': 'COMPLETE', 'mode': 'coverage', 'cohort_complete': True,
                'inputs_unchanged': True, 'infrastructure_ids': [], 'model_calls': 0,
                'network_calls': 0, 'reference_blind': True, 'preparation_performed': False,
                'source_kind': arm, 'source_file_count': len(source), 'workers': 1,
                'source_freeze_sha256': files['baseline-source/research/v45-goal/source-freeze.json'],
                'config_sha256': files['baseline-source/research/v45-goal/candidate-config.json'],
                'config': {'fictional': True}, 'example_pool_sha256': baseline['plan/examples.jsonl'],
                'example_pool_rows': 238, 'protected_before': snapshot, 'protected_after': snapshot,
                'prepared_metadata': metadata, 'question_count': count,
                'question_ids': [q['id'] for q in questions[cohort]],
                'questions_sha256': raw[cohort]['questions.jsonl'], 'business_ids': [business],
                'files_sha256': {'coverage.jsonl': files[f'coverage-v1/runs/{cohort}-{arm}/coverage.jsonl']}}
            save(f'runs/{cohort}-{arm}/study.json', manifest)
    receipt = {'status': 'VERIFIED_TERMINAL_SOURCE_ARCHIVE',
        'repo_id': 'pineapplechoco/zaic26-molab-outputs', 'revision': '1' * 40,
        'path_in_repo': 'experiments/v45-request-contract/2026-11-15/resume-coverage-v1/checkpoints/fictional.tar.gz',
        'archive_sha256': 'd' * 64, 'checkpoint_sha256': 'e' * 64,
        'files_sha256': files, 'questions_completed': {name: counts[name.split('-')[0]] for name in exits},
        'actual_worker_exit_recorded': True, 'worker_exit': {'pid': 17, 'returncode': 0},
        'worker_launch': {'pid': 17, 'credential_environment_present': False,
                          'network': 'private loopback-only namespace'},
        'arm_exits': exits, 'phase': 'COMPLETE', 'model_calls': 0, 'code_pins_unchanged': True,
        'source_file_counts': {'baseline': 58, 'candidate': 60},
        'baseline_freeze_sha256': files['baseline-source/research/v45-goal/source-freeze.json'],
        'candidate_freeze_sha256': files['source/source-freeze.json'],
        'candidate_manifest_sha256': files['source/candidate.json'],
        'configuration_sha256': files['baseline-source/research/v45-goal/candidate-config.json'],
        'raw_sha256': raw, 'prepared_sha256': prepared}
    receipt_path = tmp_path / 'verified.json'
    receipt_path.write_bytes(encoded(receipt))
    return root, receipt_path, questions, snapshots


def test_build_keeps_all_baseline_hints_and_metadata_without_other_payloads(audit, tmp_path):
    module = implementation()
    root, receipt, questions, snapshots = audit
    output = tmp_path / 'hints.json'
    digest = module.build(root, receipt, output)
    assert digest == sha(output.read_bytes())
    artifact = json.loads(output.read_text())
    assert set(artifact) == {'format', 'parent', 'verified_audit_sha256', 'sources', 'cohorts'}
    assert artifact['verified_audit_sha256'] == sha(receipt.read_bytes())
    assert sum(len(c['rows']) for c in artifact['cohorts'].values()) == 1100
    assert 'Candidate-only literal' not in output.read_text()
    for cohort in ('train100', 'public1000'):
        rows = artifact['cohorts'][cohort]['rows']
        assert all(set(row) == {'question_metadata', 'candidate_hints'} for row in rows)
        assert [row['question_metadata'] for row in rows] == questions[cohort]
        cache = module.load(output, digest)
        for arm in ('baseline', 'candidate'):
            cache.validate(arm, snapshots[cohort, arm], questions[cohort], cohort)
            assert cache.hints(questions[cohort][0]) == [
                {'value': 'Juniper 007', 'score': 0.7, 'where': ['catalog.name']},
                {'value': 'JUNIPER 007', 'score': 0.7, 'where': ['catalog.name']}]
            assert cache.hints(questions[cohort][1]) == []
    with pytest.raises((ValueError, FileExistsError)):
        module.build(root, receipt, output)


def built(audit, tmp_path):
    module = implementation()
    output = tmp_path / 'hints.json'
    digest = module.build(audit[0], audit[1], output)
    return module, output, digest


def test_hint_copies_are_isolated_and_concurrent_reads_repeat_exactly(audit, tmp_path):
    module, path, digest = built(audit, tmp_path)
    cache = module.load(path, digest)
    q = audit[2]['train100'][0]
    with pytest.raises(ValueError):
        cache.hints(q)
    cache.validate('baseline', audit[3]['train100', 'baseline'], audit[2]['train100'], 'train100')
    expected = deepcopy(cache.hints(q))
    changed = cache.hints(q)
    changed.reverse()
    changed[0]['where'].append('corrupted.column')
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(cache.hints, [q] * 100)) == [expected] * 100
    with pytest.raises(ValueError):
        cache.hints(audit[2]['public1000'][0])


@pytest.mark.parametrize('field', ['id', 'business_id', 'question', 'as_of_date'])
def test_hint_lookup_requires_full_question_metadata(audit, tmp_path, field):
    module, path, digest = built(audit, tmp_path)
    cache = module.load(path, digest)
    cache.validate('baseline', audit[3]['train100', 'baseline'], audit[2]['train100'], 'train100')
    q = deepcopy(audit[2]['train100'][0])
    q[field] += 'changed'
    with pytest.raises(ValueError):
        cache.hints(q)


@pytest.mark.parametrize('kind', ['source', 'prepared', 'split', 'fixed', 'question', 'asof',
                                 'business', 'missing', 'duplicate', 'reordered', 'foreign_arm'])
def test_validation_rejects_changed_source_inputs_or_question_cohort(audit, tmp_path, kind):
    module, path, digest = built(audit, tmp_path)
    cache = module.load(path, digest)
    snapshot = deepcopy(audit[3]['train100', 'baseline'])
    questions = deepcopy(audit[2]['train100'])
    arm = 'baseline'
    if kind in {'source', 'prepared', 'split', 'fixed'}:
        snapshot[kind][next(iter(snapshot[kind]))] = '0' * 64
    elif kind in {'question', 'asof', 'business'}:
        questions[0][{'question': 'question', 'asof': 'as_of_date', 'business': 'business_id'}[kind]] += 'changed'
    elif kind == 'missing':
        questions.pop()
    elif kind == 'duplicate':
        questions[-1] = deepcopy(questions[0])
    elif kind == 'reordered':
        questions.reverse()
    else:
        arm = 'foreign'
    with pytest.raises(ValueError):
        cache.validate(arm, snapshot, questions, 'train100')


def test_fixed_bindings_accept_relocated_paths_but_not_duplicate_or_foreign_roles(audit, tmp_path):
    module, path, digest = built(audit, tmp_path)
    cache = module.load(path, digest)
    snapshot = deepcopy(audit[3]['train100', 'baseline'])
    snapshot['fixed'] = {key.replace('/old/', '/new/'): value for key, value in snapshot['fixed'].items()}
    cache.validate('baseline', snapshot, audit[2]['train100'], 'train100')
    for key in ('/extra/native_arm.py', '/extra/unrecognized.py'):
        changed = deepcopy(snapshot)
        changed['fixed'][key] = next(iter(snapshot['fixed'].values()))
        with pytest.raises(ValueError):
            cache.validate('baseline', changed, audit[2]['train100'], 'train100')


@pytest.mark.parametrize('kind', ['order', 'membership'])
def test_order_and_membership_changes_invalidate_the_bound_artifact_hash(audit, tmp_path, kind):
    module, path, digest = built(audit, tmp_path)
    artifact = json.loads(path.read_bytes())
    hints = artifact['cohorts']['train100']['rows'][0]['candidate_hints']
    if kind == 'order':
        hints.reverse()
    else:
        hints[0]['value'] = 'Juniper 010'
    blob = encoded(artifact)
    assert sha(blob) != digest
    changed = tmp_path / 'changed.json'
    changed.write_bytes(blob)
    with pytest.raises(ValueError):
        module.load(changed, digest)


@pytest.mark.parametrize('kind', ['extra', 'row_extra', 'duplicate_id', 'missing', 'parent',
    'source', 'prepared_hash', 'question_hash', 'where', 'score', 'score_bool', 'duplicate_hint',
    'fixed_shape', 'parent_files_shape', 'rows_shape'])
def test_load_rejects_resealed_invalid_artifact_shapes_and_bindings(audit, tmp_path, kind):
    module, path, _ = built(audit, tmp_path)
    artifact = json.loads(path.read_bytes())
    cohort = artifact['cohorts']['train100']
    if kind == 'extra':
        artifact['answers'] = []
    elif kind == 'row_extra':
        cohort['rows'][0]['contract'] = {}
    elif kind == 'duplicate_id':
        cohort['rows'][-1] = deepcopy(cohort['rows'][0])
    elif kind == 'missing':
        cohort['rows'].pop()
    elif kind == 'parent':
        artifact['parent']['path_in_repo'] = '../foreign.tar.gz'
    elif kind == 'source':
        artifact['sources']['baseline'][next(iter(artifact['sources']['baseline']))] = '0' * 64
    elif kind == 'prepared_hash':
        cohort['prepared'][next(iter(cohort['prepared']))] = 'bad'
    elif kind == 'question_hash':
        cohort['questions_sha256'] = '0' * 64
    elif kind == 'where':
        cohort['rows'][0]['candidate_hints'][0]['where'] = ['z.col', 'a.col']
    elif kind in {'score', 'score_bool'}:
        cohort['rows'][0]['candidate_hints'][0]['score'] = 1.1 if kind == 'score' else True
    elif kind == 'fixed_shape':
        cohort['fixed'] = None
    elif kind == 'parent_files_shape':
        cohort['parent_files_sha256'] = []
    elif kind == 'rows_shape':
        cohort['rows'] = None
    else:
        cohort['rows'][0]['candidate_hints'].append(deepcopy(cohort['rows'][0]['candidate_hints'][0]))
    blob = encoded(artifact)
    changed = tmp_path / 'changed.json'
    changed.write_bytes(blob)
    with pytest.raises(ValueError):
        module.load(changed, sha(blob))


@pytest.mark.parametrize('blob', [b'{"format":1,"format":1}', b'{"format":NaN}', b'{"format":1e999}'])
def test_load_rejects_duplicate_json_keys_and_nonfinite_values(tmp_path, blob):
    module = implementation()
    path = tmp_path / 'malformed.json'
    path.write_bytes(blob)
    with pytest.raises(ValueError):
        module.load(path, sha(blob))


def reseal_parent(root, receipt_path):
    receipt = json.loads(receipt_path.read_bytes())
    for key in list(receipt['files_sha256']):
        if key.startswith('coverage-v1/'):
            path = root / key.removeprefix('coverage-v1/')
            if path.is_file():
                receipt['files_sha256'][key] = sha(path.read_bytes())
    receipt_path.write_bytes(encoded(receipt))


def test_verified_receipt_binds_selected_launch_fields_while_full_member_hash_binds_other_fields(audit, tmp_path):
    module = implementation()
    root, receipt, _, _ = audit
    launch_path = root / 'worker-launch.json'
    launch = json.loads(launch_path.read_bytes())
    launch.update(start_ticks='123456', argv=['python', '-I', '-B', '/old/worker.py'])
    launch_path.write_bytes(encoded(launch))
    reseal_parent(root, receipt)
    output = tmp_path / 'hints.json'
    digest = module.build(root, receipt, output)
    module.load(output, digest)


@pytest.mark.parametrize('kind', ['journal_hash', 'study_hash', 'incomplete', 'worker_exit',
    'arm_exit', 'snapshot', 'runtime', 'source_map', 'raw_map', 'metadata', 'missing_row',
    'duplicate_row', 'row_question_hash', 'receipt_status', 'parent_locator'])
def test_build_rejects_unclosed_unbound_or_partial_parent_audits(audit, tmp_path, kind):
    module = implementation()
    root, receipt_path, _, _ = audit
    receipt = json.loads(receipt_path.read_bytes())
    study_path = root / 'runs/train100-baseline/study.json'
    manifest = json.loads(study_path.read_bytes())
    if kind in {'journal_hash', 'study_hash'}:
        path = root / ('runs/train100-baseline/coverage.jsonl' if kind == 'journal_hash' else 'runs/train100-baseline/study.json')
        path.write_bytes(path.read_bytes() + b' ')
    elif kind in {'incomplete', 'snapshot', 'metadata'}:
        if kind == 'incomplete':
            manifest['cohort_complete'] = False
        elif kind == 'snapshot':
            manifest['protected_after']['prepared']['foreign'] = '0' * 64
        else:
            next(iter(manifest['prepared_metadata']['businesses'].values()))['cache_metadata']['fingerprint'][0] = 9
        study_path.write_bytes(encoded(manifest))
        reseal_parent(root, receipt_path)
    elif kind in {'worker_exit', 'arm_exit'}:
        path = root / ('worker-exit.json' if kind == 'worker_exit' else 'arm-exits.json')
        value = json.loads(path.read_bytes())
        if kind == 'worker_exit':
            value['returncode'] = 1
        else:
            value['train100-baseline']['returncode'] = 1
        path.write_bytes(encoded(value))
        reseal_parent(root, receipt_path)
    elif kind in {'missing_row', 'duplicate_row', 'row_question_hash'}:
        journal = root / 'runs/train100-baseline/coverage.jsonl'
        rows = [json.loads(line) for line in journal.read_bytes().splitlines()]
        if kind == 'missing_row':
            rows.pop()
        elif kind == 'duplicate_row':
            rows[-1] = deepcopy(rows[0])
        else:
            rows[0]['question_sha256'] = '0' * 64
        journal.write_bytes(b''.join(encoded(row) for row in rows))
        manifest['files_sha256']['coverage.jsonl'] = sha(journal.read_bytes())
        study_path.write_bytes(encoded(manifest))
        reseal_parent(root, receipt_path)
    else:
        if kind == 'runtime':
            receipt['files_sha256']['runtime/native_arm.py'] = '0' * 64
        elif kind == 'source_map':
            receipt['files_sha256']['baseline-source/src/agent/grounding.py'] = '0' * 64
        elif kind == 'raw_map':
            receipt['raw_sha256']['train100']['questions.jsonl'] = '0' * 64
        elif kind == 'receipt_status':
            receipt['status'] = 'RUNNING'
        else:
            receipt['path_in_repo'] = 'unrelated/parent.tar.gz'
        receipt_path.write_bytes(encoded(receipt))
    output = tmp_path / 'must-not-exist.json'
    with pytest.raises(ValueError):
        module.build(root, receipt_path, output)
    assert not output.exists()
