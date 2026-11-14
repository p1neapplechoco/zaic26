"""Fake-only checks for a matched cutoff recovery pilot; no model or labels."""
from collections import Counter
from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture(scope='module')
def runner():
    path = Path(__file__).with_name('run_cutoff.py')
    assert path.exists(), 'The cutoff experiment runner is not implemented yet'
    spec = importlib.util.spec_from_file_location('run_cutoff_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def questions():
    return [{'id':f'q{i:02}', 'business_id':f'biz{i//10:02}', 'question':'Câu hỏi giả lập.',
             'as_of_date':'2057-06-15'} for i in range(100)]


def prior(qid, finish='stop'):
    return {'id':qid, 'samples':[{'attempts':[{'finish_reason':finish}]}]}


def test_pilot_keeps_every_length_event_then_fills_by_pinned_hash(runner, questions):
    records = [prior('q01'), prior('q04','length'), prior('q27','length'), prior('q96','length')]
    records[0]['samples'].append({'attempts':[{'finish_reason':'stop'}, {'finish_reason':'length'}]})
    selected = runner.select_pilot(questions, records)
    assert {q['id'] for q in selected} == {
        'q01','q04','q18','q19','q22','q27','q37','q38','q41','q46',
        'q52','q58','q62','q66','q72','q75','q81','q84','q96','q97'}
    assert Counter(q['business_id'] for q in selected) == {f'biz{i:02}':2 for i in range(10)}
    assert all(q in questions and set(q)=={'id','business_id','question','as_of_date'} for q in selected)
    assert [q['id'] for q in selected] == [q['id'] for q in runner.select_pilot(questions[::-1], records[::-1])]


def test_selection_does_not_read_scores_predictions_or_reference_fields(runner, questions):
    class BlindRecord(dict):
        def __getitem__(self, key):
            assert key not in {'score','prediction','answer','reference'}, 'selection inspected a label or outcome'
            return super().__getitem__(key)

        def get(self, key, default=None):
            assert key not in {'score','prediction','answer','reference'}, 'selection inspected a label or outcome'
            return super().get(key,default)

    record = BlindRecord({**prior('q01','length'),'score':object(),'prediction':object(),
                          'answer':object(),'reference':object()})
    selected = runner.select_pilot(questions,[record])
    assert len(selected)==20 and any(q['id']=='q01' for q in selected)


@pytest.mark.parametrize('records', [
    [prior('unknown_question','length')], [prior('q01'),prior('q01','length')],
    [{'samples':[]}], [prior('q00','length'),prior('q01','length'),prior('q02','length')]])
def test_invalid_prior_identity_or_excess_cutoffs_cannot_be_silently_dropped(runner, questions, records):
    with pytest.raises(ValueError):
        runner.select_pilot(questions, records)


def original_config():
    return {'cutoff_recovery':'legacy', 'n_examples':2, 'n_samples':3, 'max_tokens':4096,
            'thinking':True, 'max_repairs':2, 'temperature':0.6, 'retrieval':'lexical'}


def test_matched_configs_change_only_cutoff_recovery_and_preserve_input(runner):
    original = original_config()
    unchanged = deepcopy(original)
    configs = runner.paired_configs(original)
    assert configs == {'legacy':unchanged, 'larger':{**unchanged,'cutoff_recovery':'larger'}}
    assert original == unchanged
    assert configs['legacy'] is not original and configs['larger'] is not original


@pytest.mark.parametrize('field,value', [('cutoff_recovery','short'),('n_examples',3),('n_samples',2),
                                       ('max_tokens',8192),('thinking',False),('max_repairs',1)])
def test_config_guard_rejects_unmatched_native_v45_settings(runner, field, value):
    original = original_config()
    original[field] = value
    with pytest.raises(ValueError):
        runner.paired_configs(original)


def test_order_is_reproducible_adjacent_paired_and_counterbalanced(runner, questions):
    cohort = questions[:20]
    tasks = runner.task_order(cohort)
    assert tasks == runner.task_order(cohort[::-1])
    assert len(tasks) == 40
    assert Counter((arm,q['id']) for arm,q in tasks) == {
        (arm,q['id']):1 for q in cohort for arm in ('legacy','larger')}
    for index in range(0,len(tasks),2):
        assert tasks[index][1] == tasks[index+1][1]
        assert {tasks[index][0],tasks[index+1][0]} == {'legacy','larger'}
    assert {tasks[index][0] for index in range(0,len(tasks),2)} == {'legacy','larger'}


def terminal_records(questions):
    states = ('agree','all_failed','no_agreement','source_verified','source_plan')
    return {arm:[{'id':q['id'],'status':states[i%len(states)],'samples':[]} for i,q in enumerate(questions)]
            for arm in ('legacy','larger')}


def test_terminal_disagreements_and_abstentions_still_complete_both_arms(runner, questions):
    cohort = questions[:5]
    assert runner.complete(terminal_records(cohort),cohort) is True


@pytest.mark.parametrize('failure', ['missing','duplicate','unknown','nonterminal','infra','retryable','sample_infra'])
def test_incomplete_duplicate_or_infrastructure_records_never_claim_completion(runner, questions, failure):
    cohort = questions[:5]
    records = terminal_records(cohort)
    if failure == 'missing':
        records['larger'].pop()
    elif failure == 'duplicate':
        records['larger'].append(deepcopy(records['larger'][0]))
    elif failure == 'unknown':
        records['larger'][-1]['id'] = 'unknown_question'
    elif failure == 'nonterminal':
        records['larger'][0]['status'] = 'running'
    elif failure == 'infra':
        records['larger'][0]['status'] = 'prepare_failed'
    elif failure == 'retryable':
        records['larger'][0]['retryable'] = True
    else:
        records['larger'][0]['samples'] = [{'status':'llm_error'}]
    assert runner.complete(records,cohort) is False
