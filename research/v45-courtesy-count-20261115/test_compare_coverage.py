"""Fictional full cohorts permit only a consumed courtesy debt-count proof."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'v45-request-contract-20261115'
BASE = next(p / 'research/goal096/frozen-v45' for p in HERE.parents
            if (p / 'research/goal096/frozen-v45').is_dir())
COUNTS = {'train100': (100, 10, 70, 40), 'public1000': (1000, 14, 97, 56)}


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def implementation():
    path = HERE / 'compare_coverage.py'
    assert path.is_file(), 'courtesy comparator is not implemented'
    return module(path, 'fictional_courtesy_comparator')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False) + '\n')


def read(path):
    return json.loads(path.read_text())


def seal(row):
    row['question_sha256'] = digest(row['question_metadata'])
    row['contract_sha256'] = digest(row['contract'])
    request = row['request']
    row['request_sha256'] = digest(request) if request else None
    row['messages_sha256'] = digest(request['messages']) if request else None
    row['schema_sha256'] = digest(request['kwargs'].get('response_format')) if request else None
    return row


def save_run(path, manifest, rows):
    path.mkdir(parents=True, exist_ok=True)
    (path / 'coverage.jsonl').write_text(''.join(json.dumps(seal(r), ensure_ascii=False) + '\n' for r in rows))
    manifest['files_sha256'] = {'coverage.jsonl': sha(path / 'coverage.jsonl')}
    manifest['outcome_counts'] = {k: sum(r['outcome'] == k for r in rows) for k in {r['outcome'] for r in rows}}
    manifest['new_proof_counts'] = {k: sum(k in r['new_proof_names'] for r in rows)
                                    for k in {k for r in rows for k in r['new_proof_names']}}
    write(path / 'study.json', manifest)


def unknown():
    return {'version': 1, 'origin': 'deterministic', 'fields': {k: {'state': 'unknown', 'value': None, 'evidence': []}
        for k in ('measure', 'entities', 'period', 'unit', 'grouping', 'operation', 'output', 'predicates', 'comparison')}}


def direct(row, *, courtesy=False, source_id=None):
    q = row['question_metadata']
    answer = {'type': 'number', 'answer': 2}
    if courtesy:
        evidence = [{'source': 'question', 'start': 0, 'end': len(q['question']), 'text': q['question']},
                    {'source': 'semantic', 'pointer': '/source_bindings/0', 'source_id': source_id}]
        values = {'measure': 'debt_left', 'period': {'kind': 'until', 'date': q['as_of_date']},
                  'grouping': 'customer', 'output': {'type': 'number', 'output': 'count'}, 'predicates': []}
        row['contract']['fields'].update({k: {'state': 'known', 'value': v, 'evidence': deepcopy(evidence)} for k, v in values.items()})
        row['contract']['fields']['predicates'].update(exact=True, debt_snapshot_cutoff=q['as_of_date'])
        row['new_proof_names'] = ['courtesy.debt_count']
        plan = {'type': 'number', 'measure': 'debt_left', 'period': values['period'], 'where': [],
                'by': 'customer', 'pick': {'output': 'count'}}
        query = 'SELECT ckey AS k, coalesce(sum(owed), 0) AS v FROM fictional WHERE owed > 0 GROUP BY 1'
        params = [q['as_of_date']]
    else:
        plan = {'type': 'number', 'measure': 'order_count', 'by': 'item'}
        query, params = 'SELECT ik AS k, count(*) AS v FROM fictional GROUP BY 1', []
    row.update(request=None, outcome='source_plan', selected_examples=[], example_audit=[], native_result={
        **q, 'status': 'source_plan', 'intent': deepcopy(row['contract']), 'prediction': answer,
        'samples': [], 'entities': [], 'latency_s': 1.25,
        'source_plan': {'plan': plan, 'answer': deepcopy(answer),
                        'sql': [{'sql': query, 'params': params, 'rows': [['zeta', 7], ['alpha', 11]]}]}})


@pytest.fixture
def study(tmp_path):
    root, parent = tmp_path / 'courtesy', tmp_path / 'origin'
    root.mkdir(); parent.mkdir()
    baseline = tmp_path / 'baseline'
    freeze = read(BASE / 'research/v45-goal/source-freeze.json')
    for name in [n for n in freeze if n.startswith('src/')] + ['research/v45-goal/source-freeze.json', 'research/v45-goal/candidate-config.json']:
        target = baseline / name; target.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(BASE / name, target)
    runtime = root / 'runtime'; runtime.mkdir()
    for source, target in [(OLD / 'native_arm.py', 'native_arm.py'), (OLD / 'matched_arm.py', 'matched_arm.py'),
            (OLD / 'matched_hints.py', 'matched_hints.py'), (HERE / 'native_control.py', 'native_control.py'),
            (OLD / 'compare_coverage.py', 'original_compare_coverage.py')]:
        shutil.copyfile(source, runtime / target)
    shutil.copytree(OLD / 'support', runtime / 'support', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(OLD / 'trace_compare.py', root / 'trace_compare.py')
    shutil.copyfile(HERE / 'CANDIDATE.json', root / 'CANDIDATE.json')
    builder = module(HERE / 'build_candidate.py', 'fictional_courtesy_builder')
    builder.build(root / 'source', baseline)
    native = module(runtime / 'native_arm.py', 'fictional_original_native')
    hints = module(runtime / 'matched_hints.py', 'fictional_original_hints')
    source_maps = {'baseline': native.validate_source(baseline)['source_files'],
                   'candidate': {n.removeprefix('src/'): pin for n, pin in read(root / 'CANDIDATE.json')['files_sha256'].items()}}
    original_candidate = read(OLD / 'CANDIDATE.json')
    artifact = {'format': 1, 'parent': {'repo_id': hints.REPO, 'revision': '1' * 40,
        'path_in_repo': hints.PREFIX + 'fictional.tar.gz', 'archive_sha256': 'd' * 64, 'checkpoint_sha256': 'e' * 64},
        'verified_audit_sha256': 'a' * 64,
        'sources': {'baseline': source_maps['baseline'], 'candidate': {
            n.removeprefix('src/'): pin for n, pin in original_candidate['files_sha256'].items()}}, 'cohorts': {}}
    datasets, original_rows, original_manifests = {}, {}, {}
    source_id = {'identity': 'fictional-sheet', 'declared': 'Sales.xlsx', 'extracted': 'sales', 'transform': 'identity'}
    for cohort, (count, businesses, raw_count, prepared_count) in COUNTS.items():
        split, prepared = tmp_path / cohort / 'split', tmp_path / cohort / 'prepared'
        split.mkdir(parents=True); prepared.mkdir()
        questions = [dict(id=f'{cohort}-{i}', business_id=f'fictional_{cohort}_{i % businesses}',
            question='Cho hỏi đến hết ngày 04/02/2038, số khách còn công nợ với cửa hàng là bao nhiêu?' if i == 0 else f'Fictional request {i}?',
            as_of_date='2038-02-04') for i in range(count)]
        (split / 'questions.jsonl').write_text(''.join(json.dumps(q, ensure_ascii=False) + '\n' for q in questions))
        for i in range(raw_count - 1): (split / f'raw-{i}.txt').write_text('fictional raw source\n')
        for business in sorted({q['business_id'] for q in questions}):
            for directory, suffix in [('db', '.duckdb'), ('sem', '.sem.duckdb')]:
                target = prepared / directory / (business + suffix); target.parent.mkdir(exist_ok=True); target.write_text('fictional cache\n')
            write(prepared / 'db' / (business + '.meta.json'), {'fingerprint': [8, ['fictional', 1]]})
            write(prepared / 'sem' / (business + '.semantic.json'), {'version': 36, 'status': 'ok',
                'profile': {'source_bindings': [{'roles': {'ID': 'order_id', 'Date': 'ordered_at', 'Customer': 'customer_id', 'Balance': 'debt_left'},
                                               'source_identities': [source_id]}]}})
        snapshot = native.snapshot(baseline, split, prepared, runtime / 'support')
        metadata = native.prepared_inputs(prepared, sorted({q['business_id'] for q in questions}))
        receipt = tmp_path / cohort / 'input-restore.json'
        write(receipt, {'returncode': 0, 'reference_content_copied': False, 'prior_predictions_copied': False,
                       'split_sha256': snapshot['split'], 'baseline_prepared_sha256': snapshot['prepared']})
        datasets[cohort] = {'split': str(split), 'prepared': str(prepared), 'receipt': str(receipt), 'receipt_sha256': sha(receipt),
                            'questions': count, 'businesses': businesses, 'raw_files': raw_count, 'prepared_files': prepared_count}
        rows = [dict(id=q['id'], business_id=q['business_id'], question_metadata=q, contract=unknown(), candidate_hints=[],
            new_proof_names=[], request={'messages': [{'role': 'user', 'content': 'Fictional original planner request'}],
            'kwargs': {'response_format': {'type': 'json_schema'}, 'seed': 17}}, outcome='planner_request',
            selected_examples=[{'question': 'Fictional example'}], example_audit=[{'row_index': 0}]) for q in questions]
        direct(rows[1]); original_rows[cohort] = deepcopy(rows)
        manifest = {'status': 'COMPLETE', 'mode': 'coverage', 'cohort_complete': True, 'inputs_unchanged': True,
            'infrastructure_ids': [], 'model_calls': 0, 'network_calls': 0, 'reference_blind': True, 'preparation_performed': False,
            'source_root': str(baseline), 'source_kind': 'baseline', 'source_file_count': 58,
            'source_freeze_sha256': native.FREEZE_SHA, 'config_sha256': native.CONFIG_SHA, 'config': read(baseline / 'research/v45-goal/candidate-config.json'),
            'example_pool_sha256': native.POOL_SHA, 'example_pool_rows': 238,
            'split_root': str(split), 'prepared_root': str(prepared), 'workers': 1, 'prepared_metadata': metadata,
            'question_count': count, 'question_ids': [q['id'] for q in questions], 'questions_sha256': snapshot['split']['questions.jsonl'],
            'business_ids': sorted({q['business_id'] for q in questions}), 'protected_before': snapshot, 'protected_after': deepcopy(snapshot)}
        original_manifests[cohort] = deepcopy(manifest)
        fixed = {arm: hints.fixed(snapshot['fixed'], 'baseline') for arm in ('baseline', 'candidate')}
        fixed['candidate'].update(hints.EXTRA_FIXED)
        artifact['cohorts'][cohort] = {'fixed': fixed, 'split': snapshot['split'], 'prepared': snapshot['prepared'],
            'questions_sha256': manifest['questions_sha256'], 'question_ids': manifest['question_ids'], 'business_ids': manifest['business_ids'],
            'parent_files_sha256': {arm: {'study.json': 'b' * 64, 'coverage.jsonl': 'c' * 64} for arm in ('baseline', 'candidate')},
            'rows': [{'question_metadata': q, 'candidate_hints': []} for q in questions]}
    write(root / 'context/MATCHED_HINTS.json', artifact)
    hint_sha = sha(root / 'context/MATCHED_HINTS.json')
    parent_files = {}
    for cohort in COUNTS:
        for arm in ('baseline', 'candidate'):
            m = deepcopy(original_manifests[cohort])
            path = parent / f'coverage-v1/runs/{cohort}-{arm}'
            save_run(path, m, deepcopy(original_rows[cohort]))
            for name in ('study.json', 'coverage.jsonl'): parent_files[f'coverage-v1/runs/{cohort}-{arm}/{name}'] = sha(path / name)
        parent_files[f'receipts/{cohort}.json'] = datasets[cohort]['receipt_sha256']
    parent_code = {'runtime/native_arm.py': sha(runtime / 'native_arm.py')}
    write(parent / 'CODE.json', parent_code)
    audit = {'status': 'VERIFIED_TERMINAL_SOURCE_ARCHIVE', 'phase': 'COMPLETE', 'actual_worker_exit_recorded': True,
        'model_calls': 0, 'code_pins_unchanged': True, 'source_file_counts': {'baseline': 58, 'candidate': 60},
        'questions_completed': {f'{c}-{a}': n[0] for c, n in COUNTS.items() for a in ('baseline', 'candidate')},
        'code_receipt_sha256': sha(parent / 'CODE.json'), 'files_sha256': {**parent_files, 'context/MATCHED_HINTS.json': hint_sha},
        'raw_sha256': {c: original_manifests[c]['protected_before']['split'] for c in COUNTS},
        'prepared_sha256': {c: original_manifests[c]['protected_before']['prepared'] for c in COUNTS},
        'matched_context': {'hint_sha256': hint_sha, 'matched_hints_sha256': sha(runtime / 'matched_hints.py')}}
    comparison = {'status': 'PASS_SOURCE_ONLY_PAIRED_COVERAGE', 'model_calls': 0, 'network_calls': 0,
        'coverage_code_pins_sha256': audit['code_receipt_sha256'],
        'input_files_sha256': {n.removeprefix('coverage-v1/'): pin for n, pin in parent_files.items() if n.startswith('coverage-v1/')},
        'cohorts': {c: {'question_count': n[0]} for c, n in COUNTS.items()},
        'matched_input_control': {'matched_hints_sha256': hint_sha, 'parent_baseline_reproduction_counts': {c: n[0] for c, n in COUNTS.items()}}}
    write(root / 'context/ORIGIN_AUDIT.json', audit); write(root / 'context/ORIGIN_COMPARISON.json', comparison)
    write(root / 'INPUTS.json', {'baseline_source': str(baseline), 'parent_study': str(parent), 'datasets': datasets,
        'candidate_freeze_sha256': sha(root / 'source/source-freeze.json'), 'candidate_manifest_sha256': sha(root / 'CANDIDATE.json')})
    code_names = ['runtime/native_arm.py', 'runtime/matched_arm.py', 'runtime/matched_hints.py', 'runtime/native_control.py',
        'runtime/original_compare_coverage.py', 'runtime/support/protocol.py', 'runtime/support/run_study.py', 'trace_compare.py',
        'CANDIDATE.json', 'INPUTS.json', 'context/MATCHED_HINTS.json', 'context/ORIGIN_AUDIT.json', 'context/ORIGIN_COMPARISON.json']
    code = {n: sha(root / n) for n in code_names}; write(root / 'CODE.json', code)
    for cohort in COUNTS:
        for arm, source in [('baseline', baseline), ('candidate', root / 'source')]:
            manifest = deepcopy(original_manifests[cohort]); manifest.update(source_root=str(source), source_kind=arm)
            before = native.snapshot(source, Path(datasets[cohort]['split']), Path(datasets[cohort]['prepared']), runtime / 'support')
            before['fixed'].update({str(root / n): code[n] for n in ('runtime/matched_arm.py', 'runtime/matched_hints.py',
                'runtime/native_control.py', 'context/MATCHED_HINTS.json', 'CANDIDATE.json')})
            before['fixed'][str(baseline / 'research/v45-goal/source-freeze.json')] = native.FREEZE_SHA
            manifest['protected_before'] = before; manifest['protected_after'] = deepcopy(before)
            rows = deepcopy(original_rows[cohort]); rows[1]['native_result']['source_plan']['sql'][0]['rows'].reverse()
            rows[1]['native_result']['latency_s'] = 8.5
            if arm == 'candidate' and cohort == 'train100': direct(rows[0], courtesy=True, source_id=source_id)
            save_run(root / f'coverage-v1/runs/{cohort}-{arm}', manifest, rows)
    job = root / 'coverage-v1'
    write(job / 'worker-launch.json', {'pid': 123, 'credential_environment_present': False, 'network': 'private loopback-only namespace'})
    write(job / 'worker-exit.json', {'pid': 123, 'returncode': 0})
    write(job / 'state.json', {'phase': 'COMPLETE', 'model_calls': 0, 'code_pins_unchanged': True})
    write(job / 'arm-exits.json', {f'{c}-{a}': {'pid': 200 + i, 'returncode': 0} for i, (c, a) in enumerate(
        (c, a) for c in COUNTS for a in ('baseline', 'candidate'))})
    write(job / 'worker-finish.json', {'wall_s': 1.0}); write(job / 'read-only-inputs.json', {'network_interfaces': ['lo']})
    return root


def mutate(root, change, arm='candidate', cohort='train100'):
    path = root / f'coverage-v1/runs/{cohort}-{arm}'
    manifest = read(path / 'study.json'); rows = [json.loads(line) for line in (path / 'coverage.jsonl').read_text().splitlines()]
    change(manifest, rows); save_run(path, manifest, rows)


def test_full_pure58_pair_has_one_consumed_train_proof_and_no_public_requirement(study):
    result = implementation().compare(study)
    assert result['status'] == 'PASS_SOURCE_ONLY_PAIRED_COVERAGE'
    assert result['cohorts']['train100']['consumed_exposure_count'] == 1
    assert result['cohorts']['public1000']['consumed_exposure_count'] == 0
    assert result['baseline_reproduction_counts'] == {'train100': 100, 'public1000': 1000}
    assert result['source_file_counts'] == {'baseline': 58, 'candidate': 58}
    assert result['model_calls'] == result['network_calls'] == 0
    assert result['code_receipt_sha256'] == sha(study / 'CODE.json')


@pytest.mark.parametrize('field', ['contract', 'candidate_hints', 'selected_examples', 'example_audit', 'request', 'outcome', 'native_result'])
def test_unproved_row_drift_is_rejected(study, field):
    def change(m, rows):
        r = rows[2]
        if field == 'contract': r['contract']['fields']['unit'] = {'state': 'known', 'value': 'foreign', 'evidence': []}
        elif field == 'candidate_hints': r[field] = [{'value': 'Foreign', 'score': 1, 'where': []}]
        elif field == 'selected_examples': r[field] = []
        elif field == 'example_audit': r[field] = []
        elif field == 'request': r[field]['messages'][0]['content'] = 'Changed prompt'
        elif field == 'outcome': r[field] = 'native_no_request'
        else: r[field] = {'status': 'failed'}
    mutate(study, change)
    with pytest.raises(ValueError): implementation().compare(study)


@pytest.mark.parametrize('damage', ['money_measure', 'scalar', 'filter', 'group', 'compare', 'child', 'answer', 'query_truncation', 'extra_contract', 'cutoff', 'unconsumed'])
def test_courtesy_exposure_requires_exact_count_execution(study, damage):
    def change(m, rows):
        r = rows[0]; native = r['native_result']; p = native['source_plan']['plan']
        if damage == 'money_measure': p['measure'] = 'revenue'
        elif damage == 'scalar': p.pop('by'); p.pop('pick')
        elif damage == 'filter': p['where'] = [{'field': 'customer', 'value': 'Foreign'}]
        elif damage == 'group': p['by'] = 'order'
        elif damage == 'compare': p['compare'] = {'kind': 'diff', 'vs': 'previous'}
        elif damage == 'child': p['items'] = [{'type': 'number', 'measure': 'debt_left'}]
        elif damage == 'answer': native['prediction']['answer'] = native['source_plan']['answer']['answer'] = 999
        elif damage == 'query_truncation': native['source_plan']['sql'][0]['truncated'] = True
        elif damage == 'extra_contract': r['contract']['fields']['operation'] = {'state': 'known', 'value': 'aggregate', 'evidence': []}; native['intent'] = deepcopy(r['contract'])
        elif damage == 'cutoff': r['contract']['fields']['predicates']['debt_snapshot_cutoff'] = '2038-02-03'; native['intent'] = deepcopy(r['contract'])
        else:
            r.pop('native_result'); r.update(outcome='planner_request', request={'messages': [], 'kwargs': {}})
    mutate(study, change)
    with pytest.raises(ValueError): implementation().compare(study)


@pytest.mark.parametrize('damage', ['metadata', 'question_hash', 'native_metadata', 'source_map', 'fixed', 'missing_row', 'duplicate_row'])
def test_foreign_metadata_or_input_snapshot_cannot_be_resealed(study, damage):
    def change(m, rows):
        if damage == 'metadata': rows[2]['question_metadata']['question'] = 'Foreign question'
        elif damage == 'question_hash': rows[2]['question_sha256'] = 'f' * 64
        elif damage == 'native_metadata': rows[0]['native_result']['business_id'] = 'foreign'
        elif damage == 'source_map': m['protected_before']['source']['plan/intent.py'] = 'f' * 64; m['protected_after'] = deepcopy(m['protected_before'])
        elif damage == 'fixed': m['protected_before']['fixed']['/foreign/native_control.py'] = 'f' * 64; m['protected_after'] = deepcopy(m['protected_before'])
        elif damage == 'missing_row': rows.pop()
        else: rows[-1] = deepcopy(rows[-2])
    mutate(study, change)
    if damage == 'question_hash':
        # save_run normally repairs hashes; preserve this explicit invalid journal.
        path = study / 'coverage-v1/runs/train100-candidate'; rs = [json.loads(l) for l in (path / 'coverage.jsonl').read_text().splitlines()]
        rs[2]['question_sha256'] = 'f' * 64
        (path / 'coverage.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rs))
        m = read(path / 'study.json'); m['files_sha256']['coverage.jsonl'] = sha(path / 'coverage.jsonl'); write(path / 'study.json', m)
    with pytest.raises(ValueError): implementation().compare(study)


@pytest.mark.parametrize('damage', ['worker', 'pid', 'arm', 'state', 'parent', 'code', 'unsafe_code'])
def test_terminal_parent_and_code_gates_are_fail_closed(study, damage):
    job = study / 'coverage-v1'
    if damage == 'worker': write(job / 'worker-exit.json', {'pid': 123, 'returncode': 1})
    elif damage == 'pid': write(job / 'worker-exit.json', {'pid': 999, 'returncode': 0})
    elif damage == 'arm': write(job / 'arm-exits.json', {})
    elif damage == 'state': write(job / 'state.json', {'phase': 'RUNNING', 'model_calls': 0})
    elif damage == 'parent':
        parent = Path(read(study / 'INPUTS.json')['parent_study'])
        with (parent / 'coverage-v1/runs/public1000-baseline/coverage.jsonl').open('a') as stream: stream.write('\n')
    elif damage == 'code':
        with (study / 'runtime/native_control.py').open('a') as stream: stream.write('\n')
    else:
        code = read(study / 'CODE.json'); code['../escape'] = 'f' * 64; write(study / 'CODE.json', code)
    with pytest.raises(ValueError): implementation().compare(study)


def test_baseline_must_reproduce_all_parent_rows_even_when_new_pair_agrees(study):
    for arm in ('baseline', 'candidate'):
        mutate(study, lambda m, rows: rows[2]['request']['messages'][0].__setitem__('content', 'Shared changed prompt'), arm=arm, cohort='public1000')
    with pytest.raises(ValueError, match='baseline'): implementation().compare(study)


def test_train_proof_is_required_for_continuation(study):
    path = study / 'coverage-v1/runs/train100-baseline/coverage.jsonl'
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    target = study / 'coverage-v1/runs/train100-candidate'
    save_run(target, read(target / 'study.json'), rows)
    with pytest.raises(ValueError, match='TRAIN|train'): implementation().compare(study)
