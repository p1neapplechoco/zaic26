"""CPU controls: no official answer contents, service or source contexts are opened."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest


@pytest.fixture
def runner():
    path = Path(__file__).with_name('full_train.py')
    assert path.is_file(), 'the selected V45 TRAIN port is not implemented'
    spec = importlib.util.spec_from_file_location('train_v45_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def cohort():
    splits = {'dev': [f'd{i:02}' for i in range(20)], 'holdout': [f'h{i:02}' for i in range(10)]}
    questions = [{'id': str(i), 'business_id': splits['dev' if i < 1897 else 'holdout'][i % (20 if i < 1897 else 10)],
                  'question': f'fictional question {i}', 'as_of_date': '2030-01-01'} for i in range(3000)]
    return questions, splits


def record(runner, q, **extra):
    return {**q, 'run_id': 'fixed', 'data_version': '8:36', 'question_hash': runner.digest(q),
            'prediction': {'type': 'number', 'value': 1}, 'status': 'ok', 'samples': [], **extra}


def test_cohort_rejects_business_and_population_loss(runner, cohort):
    qs, splits = cohort
    assert runner.check_cohort(qs, splits) == {'all': 3000, 'dev': 1897, 'holdout': 1103}
    with pytest.raises(RuntimeError): runner.check_cohort(qs[:-1], splits)
    bad = copy.deepcopy(qs); bad[0]['business_id'] = 'foreign'
    with pytest.raises(RuntimeError): runner.check_cohort(bad, splits)


def test_projection_discards_answer_fields(runner):
    q = {'id': 'x', 'business_id': 'd', 'question': 'fictional', 'as_of_date': '2030-01-01'}
    assert runner.project_questions([{**q, 'answer': 'trap', 'type': 'number', 'value': 42}]) == [q]


def test_terminal_record_cannot_be_replaced(runner, cohort):
    qs, _ = cohort; q = qs[0]; row = record(runner, q)
    with pytest.raises(RuntimeError, match='terminal'):
        runner.strict_records([row, row], qs, 'fixed', 2)


def test_retry_only_known_infrastructure_and_maximum_three(runner, cohort):
    qs, _ = cohort; q = qs[0]
    infra = record(runner, q, prediction=None, status='solve_failed', retryable=True, error='TimeoutError: fictional')
    good = record(runner, q)
    latest, attempts = runner.strict_records([infra, infra, good], qs, 'fixed', 2)
    assert latest[q['id']] == good and attempts[q['id']] == 3
    with pytest.raises(RuntimeError, match='budget'):
        runner.strict_records([infra] * 4, qs, 'fixed', 2)
    invalid = {**infra, 'error': 'ValueError: plan validation failed'}
    with pytest.raises(RuntimeError, match='terminal'):
        runner.strict_records([invalid, good], qs, 'fixed', 2)


def test_partial_sample_failure_does_not_retry_valid_prediction(runner, cohort):
    q = cohort[0][0]
    row = record(runner, q, samples=[{'status': 'llm_error', 'errors': ['TimeoutError: one sample']}])
    assert not runner.is_transient(row)
    with pytest.raises(RuntimeError, match='terminal'):
        runner.strict_records([row, row], cohort[0], 'fixed', 2)


@pytest.mark.parametrize('change', [{'gold': {}}, {'score': 1}, {'run_id': 'foreign'},
                                   {'question_hash': 'wrong'}, {'question': 'changed'}, {'data_version': '8:37'}])
def test_foreign_or_labeled_records_rejected(runner, cohort, change):
    with pytest.raises(RuntimeError):
        runner.strict_records([record(runner, cohort[0][0], **change)], cohort[0], 'fixed', 2)


def test_reference_callback_stays_closed_until_3000_terminal(runner, cohort):
    qs, splits = cohort; called = []
    records = {q['id']: record(runner, q) for q in qs}
    attempts = {q['id']: 1 for q in qs}
    def labels(): called.append(True); return {q['id']: {'type': 'number', 'value': 1} for q in qs}
    with pytest.raises(RuntimeError):
        runner.evaluate_complete(qs, splits, dict(list(records.items())[:-1]), [], attempts, 2, labels, lambda p, r: 1)
    assert called == []
    first = qs[0]['id']; records[first] = {**records[first], 'prediction': None, 'status': 'solve_failed',
        'retryable': True, 'error': 'TimeoutError: fictional'}
    with pytest.raises(RuntimeError):
        runner.evaluate_complete(qs, splits, records, [], attempts, 2, labels, lambda p, r: 1)
    assert called == []
    attempts[first] = 3
    result = runner.evaluate_complete(qs, splits, records, [], attempts, 2, labels, lambda p, r: 1 if p else 0)
    assert called == [True] and result['all']['n'] == 3000 and result['all']['abstain'] == 1
    assert result['infrastructure_failure_questions'] == 1


def test_preparation_failure_retained_as_visible_abstention(runner, cohort):
    qs, splits = cohort; records = {q['id']: record(runner, q) for q in qs}; first = qs[0]['id']
    records[first].update(prediction=None, status='prepare_failed', retryable=False, error='fictional missing raw')
    result = runner.evaluate_complete(qs, splits, records, [], {q['id']: 1 for q in qs}, 2,
        lambda: {q['id']: {'type': 'number'} for q in qs}, lambda p, r: 1 if p else 0)
    assert result['all']['n'] == 3000 and result['all']['abstain'] == 1
    assert result['preparation_failure_questions'] == 1


def test_strict_canonical_rejects_duplicate_and_foreign_order(runner, cohort):
    qs, _ = cohort; records = {q['id']: record(runner, q) for q in qs}
    rows = list(records.values())
    runner.check_canonical(rows, qs, records)
    for bad in [rows + rows[:1], rows[::-1], rows[:-1]]:
        with pytest.raises(RuntimeError): runner.check_canonical(bad, qs, records)


def test_reference_must_be_outside_runtime_and_runtime_has_no_gold(runner, tmp_path):
    split = tmp_path/'split'; split.mkdir(); external = tmp_path/'gold.jsonl'; external.write_text('{}\n')
    runner.reference_isolation(split, external)
    (split/'answers.jsonl').symlink_to(external)
    with pytest.raises(RuntimeError): runner.reference_isolation(split, external)
    (split/'answers.jsonl').unlink()
    with pytest.raises(RuntimeError): runner.reference_isolation(split, split/'nested'/'gold.jsonl')


def test_selected_demo_audit_uses_actual_rows_and_excludes_self(runner, cohort):
    qs, _ = cohort; q = qs[0]
    bank = [{'business_id': 'other', 'question': q['question'], 'as_of_date': q['as_of_date'], 'plan': {}}]
    row = record(runner, q, samples=[{'example_audit': [{'row_index': 0, 'business_id': 'other'}]}])
    assert runner.selected_exposure(q, row, bank)['selected_exact_text'] is True
    bank[0]['business_id'] = q['business_id']
    with pytest.raises(RuntimeError): runner.selected_exposure(q, row, bank)


def test_base_identity_rejects_adapter_and_wrong_root(runner):
    card = {'id': runner.MODEL, 'root': runner.MODEL_ROOT, 'parent': None}
    runner.check_base_card(card)
    for change in [{'parent': runner.MODEL}, {'id': 'lora'}, {'root': '/foreign/model'}]:
        with pytest.raises(RuntimeError): runner.check_base_card({**card, **change})


def test_blind_plan_explicitly_passes_no_gold(runner):
    received = []
    def plan(*args, **kwargs): received.append(kwargs)
    runner.blind_plan(plan, 'pipe', [], 'config', 'journal', 32, 'fixed')
    assert received == [{'gold': None, 'run_id': 'fixed'}]


@pytest.mark.parametrize('tail', [b'{"uncommitted":true}', b'{"torn":'])
def test_unterminated_tail_is_preserved_separately_before_append(runner, tmp_path, tail):
    journal = tmp_path/'attempt-records.jsonl'; journal.write_bytes(b'{"committed":1}\n'+tail)
    runner.recover_tail(journal)
    assert journal.read_bytes() == b'{"committed":1}\n'
    assert (tmp_path/'truncated-tails.log').read_bytes() == tail+b'\n'


def test_prediction_cannot_override_question_id(runner, cohort):
    row = record(runner, cohort[0][0], prediction={'id': 'foreign', 'type': 'number', 'value': 1})
    with pytest.raises(RuntimeError): runner.strict_records([row], cohort[0], 'fixed', 2)


@pytest.fixture
def scorer():
    path = Path(__file__).with_name('score_train.py')
    assert path.is_file(), 'independent selected TRAIN scorer is not implemented'
    spec = importlib.util.spec_from_file_location('train_score_under_test', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('corruption', ['missing', 'duplicate_terminal', 'labeled', 'reordered'])
def test_independent_scorer_keeps_references_closed_on_bad_terminal(scorer, runner, cohort, corruption):
    qs, splits = cohort; canonical = [record(runner, q) for q in qs]; history = copy.deepcopy(canonical)
    if corruption == 'missing': canonical.pop(); history.pop()
    if corruption == 'duplicate_terminal': history.append(copy.deepcopy(history[0]))
    if corruption == 'labeled': history[0]['gold'] = {}
    if corruption == 'reordered': canonical.reverse()
    called = []
    with pytest.raises(RuntimeError):
        scorer.independent_result(qs, splits, canonical, history,
            {'run_id': 'fixed', 'questions': [runner.digest(q) for q in qs], 'full_train': {'infra_retry_passes': 2}},
            [], {'failed': {}}, None, lambda: called.append(True), lambda p, g: 1)
    assert called == []


def test_independent_scorer_preserves_failure_denominator(scorer, runner, cohort):
    qs, splits = cohort; canonical = [record(runner, q) for q in qs]
    canonical[0].update(prediction=None, status='prepare_failed', error='source failure', retryable=False)
    failed_biz = qs[0]['business_id']
    # Every question belonging to the failed business must be represented consistently.
    for row in canonical:
        if row['business_id'] == failed_biz: row.update(prediction=None, status='prepare_failed', error='source failure', retryable=False)
    result = scorer.independent_result(qs, splits, canonical, canonical,
        {'run_id': 'fixed', 'questions': [runner.digest(q) for q in qs], 'full_train': {'infra_retry_passes': 2}},
        [], {'failed': {failed_biz: 'source failure'}}, None,
        lambda: {q['id']: {'type': 'number', 'value': 1} for q in qs}, lambda p, g: 1 if p else 0)
    assert result['all']['n'] == 3000 and result['preparation_failure_questions'] == sum(q['business_id'] == failed_biz for q in qs)
    assert result['all']['wrong'] == 0


def test_preparation_record_cannot_be_invented_or_retried(runner, cohort):
    q = cohort[0][0]; row = record(runner, q, prediction=None, status='prepare_failed', retryable=False, error='lost')
    with pytest.raises(RuntimeError): runner.check_preparation_records({q['id']: row}, {q['id']: 1}, {})
    runner.check_preparation_records({q['id']: row}, {q['id']: 1}, {q['business_id']: 'lost'})
    with pytest.raises(RuntimeError): runner.check_preparation_records({q['id']: row}, {q['id']: 2}, {q['business_id']: 'lost'})


def test_all_failed_retries_known_infra_without_any_sample_answer(runner, scorer, cohort):
    q = cohort[0][0]
    row = record(runner, q, status='all_failed', prediction=None,
        samples=[{'status': 'llm_error', 'errors': ['TimeoutError: fictional deadline']}])
    assert runner.is_transient(row) and scorer.transient(row)
    assert runner.infrastructure_failure(row)
    mixed = {**row, 'samples': row['samples'] + [{'status': 'invalid', 'errors': ['PlanError: unsupported']} ]}
    assert runner.is_transient(mixed) and scorer.transient(mixed)
    assert runner.infrastructure_failure(mixed)
    semantic = {**row, 'samples': [{'status': 'failed', 'errors': ['PlanError: unsupported']}]}
    assert not runner.is_transient(semantic) and not scorer.transient(semantic)
    assert not runner.infrastructure_failure(semantic)
    answered = {**mixed, 'samples': mixed['samples'] + [{'status': 'answered', 'answer': {'type': 'number', 'answer': 1}}]}
    assert not runner.is_transient(answered) and not scorer.transient(answered)
    assert not runner.is_transient({**mixed, 'status': 'no_agreement'})
    assert not scorer.transient({**mixed, 'status': 'no_agreement'})
    valid = {**row, 'prediction': {'type': 'number', 'value': 1}}
    assert not runner.is_transient(valid) and not scorer.transient(valid)


def test_actual_frozen_v45_submit_stamps_mixed_and_all_llm_errors(runner, scorer, tmp_path):
    project = next(p for p in Path(__file__).resolve().parents if (p/'research/v45-goal/source-freeze.json').is_file())
    freeze_path = project/'research/v45-goal/source-freeze.json'
    assert hashlib.sha256(freeze_path.read_bytes()).hexdigest() == runner.FREEZE_SHA
    freeze = json.loads(freeze_path.read_bytes()); frozen = tmp_path/'frozen'; frozen.mkdir()
    wanted = {name: pin for name, pin in freeze.items() if name.startswith('src/')}
    with tarfile.open(project/'research/v45-goal/v45-source-1313961b8c12.tar.gz') as archive:
        for name, pin in wanted.items():
            member = archive.getmember(name); assert member.isreg()
            payload = archive.extractfile(member).read(); assert hashlib.sha256(payload).hexdigest() == pin
            target = frozen/name; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(payload)
    program = '''
import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from src.plan.submit import plan,DATA_VERSION
from src.plan.pipeline import PlanConfig
assert DATA_VERSION=='8:36'
class ScriptedPipeline:
    def solve(self,q,*args):
        samples=[{'status':'llm_error','answer':None,'errors':['TimeoutError: fictional service deadline']}]
        samples.append({'status':'llm_error','answer':None,'errors':['TimeoutError: fictional second timeout']} if q['id']=='all' else
                       {'status':'failed','answer':None,'errors':['PlanError: fictional semantic failure']})
        return {'status':'all_failed','prediction':None,'samples':samples}
qs=[{'id':key,'business_id':'fictional','question':'fictional','as_of_date':'2030-01-01'} for key in ['mixed','all']]
plan(ScriptedPipeline(),qs,PlanConfig(),Path(sys.argv[2]),1,gold=None,run_id='fixed',log=lambda _:None)
'''
    journal = tmp_path/'actual-stamps.jsonl'
    result = subprocess.run([sys.executable, '-B', '-c', program, str(frozen), str(journal)], capture_output=True, text=True,
                            env={**os.environ, 'CUDA_VISIBLE_DEVICES': '', 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1'})
    assert result.returncode == 0, result.stderr
    rows = {r['id']: r for r in runner.read(journal)}
    assert rows['mixed']['status'] == 'all_failed' and rows['all']['status'] == 'solve_failed'
    assert all(runner.is_transient(r) and scorer.transient(r) and 'gold' not in r for r in rows.values())
