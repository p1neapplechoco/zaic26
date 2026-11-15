"""Fictional full-cohort matched studies retain every historical audit gate."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

HERE = Path(__file__).resolve().parent


def module_at(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


old_tests = module_at(HERE / 'test_resume_compare.py', 'matched_historical_test_helpers')
coverage = old_tests.coverage
resumed = old_tests.resumed
historical = old_tests.historical


def implementation():
    path = HERE / 'matched_compare.py'
    assert path.is_file(), 'matched input comparator is not implemented'
    return module_at(path, 'fictional_matched_comparator')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True) + '\n')


def read(path):
    return json.loads(path.read_text())


@pytest.fixture
def matched(resumed, tmp_path):
    def direct(manifest, rows):
        answer = {'type': 'number', 'answer': 23}
        rows[0].update(outcome='source_plan', request=None, native_result={
            'status': 'source_plan', 'prediction': answer, 'intent': rows[0]['contract'],
            'latency_s': 1.25, 'source_plan': {'plan': {'type': 'number', 'measure': 'revenue'},
                'answer': deepcopy(answer), 'sql': [{'sql': 'SELECT k, sum(v) FROM fictional GROUP BY 1',
                    'params': [], 'rows': [['zeta', 5], ['alpha', 18]]}]}})
    for cohort in ('train100', 'public1000'):
        for arm in ('baseline', 'candidate'):
            historical.mutate(resumed['root'], direct, arm=arm, cohort=cohort)
    root, parent = tmp_path / 'matched-study', tmp_path / 'parent-study'
    shutil.copytree(resumed['root'], parent / 'coverage-v1')
    shutil.copytree(resumed['root'], root / 'coverage-v1')
    write(parent / 'INPUTS.json', {'fictional': 'same original input metadata'})
    shutil.copyfile(parent / 'INPUTS.json', root / 'INPUTS.json')
    for source, target in [
        ('native_arm.py', 'runtime/native_arm.py'), ('matched_arm.py', 'runtime/matched_arm.py'),
        ('matched_hints.py', 'runtime/matched_hints.py'), ('CANDIDATE.json', 'CANDIDATE.json'),
        ('support/protocol.py', 'runtime/support/protocol.py'),
        ('support/run_study.py', 'runtime/support/run_study.py'),
    ]:
        destination = root / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / source, destination)
    frozen = module_at(HERE / 'matched_hints.py', 'matched_fixture_hints')
    parent_files = {'INPUTS.json': sha(parent / 'INPUTS.json')}
    for path in (parent / 'coverage-v1').rglob('*.json*'):
        parent_files[path.relative_to(parent).as_posix()] = sha(path)
    locator = {'repo_id': frozen.REPO, 'revision': '1' * 40,
               'path_in_repo': frozen.PREFIX + 'fictional.tar.gz',
               'archive_sha256': 'd' * 64, 'checkpoint_sha256': 'e' * 64}
    audit = {'status': 'VERIFIED_TERMINAL_SOURCE_ARCHIVE', **locator,
             'files_sha256': parent_files, 'actual_worker_exit_recorded': True,
             'questions_completed': {f'{c}-{a}': n for c, n in frozen.COHORTS.items() for a in frozen.ARMS},
             'phase': 'COMPLETE', 'model_calls': 0, 'code_pins_unchanged': True,
             'source_file_counts': {'baseline': 58, 'candidate': 60}}
    write(root / 'context/VERIFIED_PARENT_AUDIT.json', audit)
    artifact = {'format': 1, 'parent': locator,
                'verified_audit_sha256': sha(root / 'context/VERIFIED_PARENT_AUDIT.json'),
                'sources': {}, 'cohorts': {}}
    for cohort in frozen.COHORTS:
        manifests = {arm: read(parent / f'coverage-v1/runs/{cohort}-{arm}/study.json') for arm in frozen.ARMS}
        rows = [json.loads(line) for line in
                (parent / f'coverage-v1/runs/{cohort}-baseline/coverage.jsonl').read_text().splitlines()]
        snapshot = manifests['baseline']['protected_before']
        artifact['sources'] = {arm: manifests[arm]['protected_before']['source'] for arm in frozen.ARMS}
        artifact['cohorts'][cohort] = {
            'fixed': {arm: frozen.fixed(manifests[arm]['protected_before']['fixed'], arm) for arm in frozen.ARMS},
            'split': snapshot['split'], 'prepared': snapshot['prepared'],
            'questions_sha256': manifests['baseline']['questions_sha256'],
            'question_ids': [r['id'] for r in rows],
            'business_ids': manifests['baseline']['business_ids'],
            'parent_files_sha256': {arm: {name: parent_files[f'coverage-v1/runs/{cohort}-{arm}/{name}']
                for name in ('study.json', 'coverage.jsonl')} for arm in frozen.ARMS},
            'rows': [{'question_metadata': r['question_metadata'], 'candidate_hints': r['candidate_hints']} for r in rows]}
    write(root / 'context/MATCHED_HINTS.json', artifact)
    code = {name: sha(root / name) for name in (
        'runtime/native_arm.py', 'runtime/matched_arm.py', 'runtime/matched_hints.py',
        'runtime/support/protocol.py', 'runtime/support/run_study.py', 'CANDIDATE.json',
        'INPUTS.json', 'context/MATCHED_HINTS.json', 'context/VERIFIED_PARENT_AUDIT.json')}
    write(root / 'CODE.json', code)
    for cohort in frozen.COHORTS:
        for arm in frozen.ARMS:
            def bind(manifest, rows):
                for name in ('runtime/matched_arm.py', 'runtime/matched_hints.py', 'context/MATCHED_HINTS.json'):
                    manifest['protected_before']['fixed'][str(root / name)] = code[name]
                manifest['protected_after'] = deepcopy(manifest['protected_before'])
                rows[0]['native_result']['source_plan']['sql'][0]['rows'].reverse()
                rows[0]['native_result']['latency_s'] = 8.5
            historical.mutate(root / 'coverage-v1', bind, arm=arm, cohort=cohort)
    return dict(root=root, parent_study=parent, config_path=resumed['config_path'],
                baseline_freeze=resumed['baseline_freeze'])


def mutate(matched, change, *, arm='candidate', cohort='train100'):
    historical.mutate(matched['root'] / 'coverage-v1', change, arm=arm, cohort=cohort)


def update_code(matched, name):
    root = matched['root']
    code = read(root / 'CODE.json')
    code[name] = sha(root / name)
    write(root / 'CODE.json', code)


def test_complete_matched_study_preserves_historical_checks_and_reproduces_all_baselines(matched):
    result = implementation().compare(**matched)
    assert result['status'] == 'PASS_SOURCE_ONLY_PAIRED_COVERAGE'
    assert result['consumed_exposure_count'] == 0
    control = result['matched_input_control']
    assert control['parent_baseline_reproduction_counts'] == {'train100': 100, 'public1000': 1000}
    assert control['matched_hints_sha256'] == sha(matched['root'] / 'context/MATCHED_HINTS.json')
    assert control['verified_parent_audit_sha256'] == sha(matched['root'] / 'context/VERIFIED_PARENT_AUDIT.json')
    assert control['code_receipt_sha256'] == sha(matched['root'] / 'CODE.json')
    assert control['trace_helper_sha256'] == sha(HERE / 'trace_compare.py')
    assert control['matched_arm_sha256'] == sha(matched['root'] / 'runtime/matched_arm.py')
    assert control['matched_hints_code_sha256'] == sha(matched['root'] / 'runtime/matched_hints.py')
    assert any('one shared source-derived' in limit for limit in result['limits'])
    assert 'quality' not in control


@pytest.mark.parametrize('name', ['runtime/matched_arm.py', 'runtime/matched_hints.py', 'context/MATCHED_HINTS.json'])
@pytest.mark.parametrize('mutation', ['missing', 'wrong_hash', 'foreign_path'])
def test_every_arm_must_bind_exact_control_files(matched, name, mutation):
    def change(manifest, rows):
        fixed = manifest['protected_before']['fixed']
        value = fixed.pop(str(matched['root'] / name))
        if mutation == 'wrong_hash':
            fixed[str(matched['root'] / name)] = 'f' * 64
        elif mutation == 'foreign_path':
            fixed['/foreign/' + name] = value
        manifest['protected_after'] = deepcopy(manifest['protected_before'])
    mutate(matched, change, arm='baseline', cohort='public1000')
    with pytest.raises(ValueError):
        implementation().compare(**matched)


@pytest.mark.parametrize('name', ['../escape.py', '/absolute.py', 'runtime/../native.py', 'runtime\\native.py', './runtime/native_arm.py'])
def test_code_receipt_rejects_unsafe_relative_paths(matched, name):
    code = read(matched['root'] / 'CODE.json')
    code[name] = 'a' * 64
    write(matched['root'] / 'CODE.json', code)
    with pytest.raises(ValueError, match='path|name'):
        implementation().compare(**matched)


def test_code_receipt_cannot_follow_an_escaping_symlink(matched, tmp_path):
    outside = tmp_path / 'outside.py'
    outside.write_text('fictional outside code\n')
    (matched['root'] / 'linked.py').symlink_to(outside)
    code = read(matched['root'] / 'CODE.json')
    code['linked.py'] = sha(outside)
    write(matched['root'] / 'CODE.json', code)
    with pytest.raises(ValueError, match='path|symlink'):
        implementation().compare(**matched)


@pytest.mark.parametrize('name', ['runtime/native_arm.py', 'runtime/matched_arm.py', 'context/MATCHED_HINTS.json', 'INPUTS.json'])
def test_all_code_pinned_files_are_checked(matched, name):
    with (matched['root'] / name).open('a') as stream:
        stream.write('\n')
    with pytest.raises(ValueError, match='pin|hash'):
        implementation().compare(**matched)


@pytest.mark.parametrize('name', ['runtime/matched_hints.py', 'context/VERIFIED_PARENT_AUDIT.json'])
def test_required_receipt_bindings_cannot_be_omitted(matched, name):
    code = read(matched['root'] / 'CODE.json')
    del code[name]
    write(matched['root'] / 'CODE.json', code)
    with pytest.raises(ValueError):
        implementation().compare(**matched)


@pytest.mark.parametrize('cohort,arm,name', [
    ('train100', 'baseline', 'coverage.jsonl'), ('public1000', 'baseline', 'study.json'),
    ('public1000', 'candidate', 'coverage.jsonl'), ('train100', 'candidate', 'study.json')])
def test_all_parent_studies_and_journals_remain_bound_to_verified_receipt(matched, cohort, arm, name):
    with (matched['parent_study'] / f'coverage-v1/runs/{cohort}-{arm}/{name}').open('a') as stream:
        stream.write('\n')
    with pytest.raises(ValueError, match='parent|archive'):
        implementation().compare(**matched)


@pytest.mark.parametrize('target', ['audit_link', 'locator', 'parent_journal_binding'])
def test_artifact_must_bind_exact_parent_audit_and_archive_members(matched, target):
    path = matched['root'] / 'context/MATCHED_HINTS.json'
    artifact = read(path)
    if target == 'audit_link':
        artifact['verified_audit_sha256'] = 'a' * 64
    elif target == 'locator':
        artifact['parent']['archive_sha256'] = 'a' * 64
    else:
        artifact['cohorts']['public1000']['parent_files_sha256']['candidate']['study.json'] = 'a' * 64
    write(path, artifact)
    update_code(matched, 'context/MATCHED_HINTS.json')
    with pytest.raises(ValueError):
        implementation().compare(**matched)


@pytest.mark.parametrize('field', ['request', 'prediction', 'contract', 'hints', 'selected_examples'])
def test_baseline_reproduction_compares_full_rows_even_when_new_pair_agrees(matched, field):
    def change(manifest, rows):
        if field == 'request':
            rows[1]['request']['messages'][0]['content'] = 'Changed shared fictional request'
        elif field == 'prediction':
            native = rows[0]['native_result']
            native['prediction']['answer'] = 24
            native['source_plan']['answer']['answer'] = 24
        elif field == 'contract':
            rows[1]['contract']['changed'] = True
        elif field == 'hints':
            rows[1]['candidate_hints'] = [{'value': 'Foreign', 'score': 1, 'where': []}]
        else:
            rows[1]['selected_examples'] = [{'question': 'Foreign example'}]
    for arm in ('baseline', 'candidate'):
        mutate(matched, change, arm=arm, cohort='public1000')
    with pytest.raises(ValueError):
        implementation().compare(**matched)


@pytest.mark.parametrize('target', ['request', 'schema', 'source_map', 'worker', 'arm_exit'])
def test_historical_unproved_pairing_source_and_terminal_gates_remain_active(matched, target):
    if target == 'worker':
        write(matched['root'] / 'coverage-v1/worker-exit.json', {'returncode': 1, 'pid': 123})
    elif target == 'arm_exit':
        exits = read(matched['root'] / 'coverage-v1/arm-exits.json')
        exits.pop('train100-baseline')
        write(matched['root'] / 'coverage-v1/arm-exits.json', exits)
    else:
        def change(manifest, rows):
            if target == 'request':
                rows[1]['request']['messages'][0]['content'] = 'Unproved fictional drift'
            elif target == 'schema':
                historical.add_proof(rows[1])
                rows[1]['request']['kwargs']['response_format']['json_schema']['schema']['type'] = 'array'
            else:
                manifest['protected_before']['source']['plan/intent.py'] = 'a' * 64
                manifest['protected_after'] = deepcopy(manifest['protected_before'])
        mutate(matched, change)
    with pytest.raises(ValueError):
        implementation().compare(**matched)


def test_new_proofs_cannot_change_the_shared_hint_realization(matched):
    def change(manifest, rows):
        historical.add_proof(rows[1])
        rows[1]['candidate_hints'] = [{'value': 'Foreign', 'score': 1, 'where': []}]
    mutate(matched, change)
    with pytest.raises(ValueError, match='hint'):
        implementation().compare(**matched)


def test_native_normalization_does_not_recurse_into_unrelated_record_shaped_data(matched):
    def change(manifest, rows):
        nested = deepcopy(rows[0]['native_result'])
        if manifest['source_kind'] == 'candidate':
            nested['source_plan']['sql'][0]['rows'].reverse()
        rows[0]['native_result']['unrelated'] = nested
    for arm in ('baseline', 'candidate'):
        mutate(matched, change, arm=arm)
    with pytest.raises(ValueError, match='unexplained'):
        implementation().compare(**matched)


def test_code_pins_are_rechecked_after_comparison(matched, monkeypatch):
    module = implementation()
    original = module.historical_policy
    def mutate_after_loading(resume, trace):
        with (matched['root'] / 'runtime/matched_arm.py').open('a') as stream:
            stream.write('\n')
        return original(resume, trace)
    monkeypatch.setattr(module, 'historical_policy', mutate_after_loading)
    with pytest.raises(ValueError, match='CODE.*hash'):
        module.compare(**matched)
