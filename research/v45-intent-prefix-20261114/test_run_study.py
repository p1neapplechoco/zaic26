"""Offline trust-boundary checks; no network or pretrained model loading."""
import json
from pathlib import Path

import pytest

import run_study as study


Q = {'id': 'fiction_1', 'business_id': 'fictional', 'question': 'How many orders?', 'as_of_date': '2054-03-01'}


def split_at(tmp_path, rows=None):
    split = tmp_path / 'split'
    (split / 'data' / 'fictional').mkdir(parents=True)
    (split / 'questions.jsonl').write_text(''.join(json.dumps(q) + '\n' for q in (rows or [Q])))
    (split / 'rulebook.md').write_text('Business rules')
    (split / 'calendar.csv').write_text('date\n2054-03-01\n')
    (split / 'data' / 'fictional' / 'Sales.csv').write_text('OrderID\n1\n')
    return split


@pytest.mark.parametrize('rows', [[Q, Q], [{**Q, 'gold': 12}], [{**Q, 'id': ''}], [{**Q, 'business_id': '../outside'}], [{**Q, 'as_of_date': 'tomorrow'}]])
def test_reject_invalid_cohort(tmp_path, rows):
    with pytest.raises(ValueError):
        study.load_questions(split_at(tmp_path, rows))


@pytest.mark.parametrize('name', ['answers.jsonl', 'labels.json', 'annotations.jsonl', 'reference_plans.jsonl', 'expected.csv'])
def test_forbidden_split_artifacts_rejected_before_contents_read(tmp_path, name, monkeypatch):
    split = split_at(tmp_path)
    forbidden = split / name
    forbidden.write_text('secret labels')
    original = Path.read_text
    def guarded(self, *args, **kwargs):
        assert self != forbidden, 'runner opened forbidden annotation contents'
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', guarded)
    with pytest.raises(ValueError):
        study.load_questions(split)


def test_protected_snapshot_detects_changed_removed_and_added_files(tmp_path):
    split = split_at(tmp_path)
    before = study.tree_hashes(split)
    (split / 'data' / 'fictional' / 'Sales.csv').write_text('OrderID\n2\n')
    assert study.tree_hashes(split) != before
    (split / 'rulebook.md').unlink()
    assert study.tree_hashes(split) != before
    (split / 'new.csv').write_text('new')
    assert study.tree_hashes(split) != before


@pytest.mark.parametrize('record', [
    {'retryable': True, 'status': 'answered'},
    {'status': 'prepare_failed'}, {'status': 'solve_failed'}, {'status': 'llm_error'},
    {'status': 'no_valid', 'samples': [{'status': 'llm_error'}]},
])
def test_infrastructure_is_never_a_terminal_success(record):
    assert study.infrastructure(record)


def test_semantic_abstention_and_success_are_not_infrastructure():
    assert not study.infrastructure({'status': 'all_failed', 'prediction': None, 'samples': [{'status': 'failed', 'errors': ['bad plan']} ]})
    assert not study.infrastructure({'status': 'agree', 'prediction': {'type': 'number', 'answer': 2}})


@pytest.mark.parametrize('failure,study_kind', [(f, k) for f in (None, 'input_drift', 'transport')
                                             for k in ('declaration', 'corpus')] + [('pool_drift', 'corpus')])
def test_real_frozen_pipeline_preserves_both_arms_and_failures(tmp_path, failure, study_kind):
    from argparse import Namespace
    import cases

    root = Path('/home/pineapple/Desktop/projects/zaic26')
    split = tmp_path / 'native-split'
    world = cases._worlds()[0]
    world['cases'] = [{**Q, 'business_id': world['id'], 'as_of_date': '2054-06-30',
                       'question': 'Tổng doanh thu tháng 6/2054 là bao nhiêu?'}]
    cases._write_split(split, [world], root / 'data/public_test/rulebook.md')

    class FakeClient:
        def check_model(self, expected_root=None):
            return {'id': 'offline-fake', 'root': 'offline-fake', 'parent': None}

        def chat(self, messages, **kwargs):
            if failure == 'transport':
                raise ConnectionError('offline injected transport failure')
            if failure == 'input_drift':
                (split / 'rulebook.md').write_text('mutated during inference')
            if failure == 'pool_drift':
                with args.examples.open('ab') as stream:
                    stream.write(b'\n')
            plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2054-06'}}
            if 'plan' in kwargs['response_format']['json_schema']['schema'].get('properties', {}):
                plan = {'request': {'measure': 'revenue', 'output': 'number', 'grain': 'aggregate',
                                   'grouping': None, 'target_period': '2054-06-01..2054-06-30', 'comparison_period': None}, 'plan': plan}
            return {'content': json.dumps(plan), 'raw_content': json.dumps(plan), 'finish_reason': 'stop',
                    'prompt_tokens': 10, 'completion_tokens': 10, 'request_id': 'offline-fake'}

    args = Namespace(source=root / 'research/goal096/frozen-v45', split=split, prepared=tmp_path / 'prepared',
                     out=tmp_path / 'paired', config=None, model='offline-fake', base_url='offline://fake',
                     expected_model_root=None, workers=2, study_kind=study_kind, examples=None)
    if study_kind == 'corpus':
        original, augmented = augmented_rows()
        args.examples = tmp_path / 'R2.jsonl'
        args.examples.write_bytes((args.source / 'src/plan/examples.jsonl').read_bytes() +
            ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in augmented[238:]).encode())
    result = study.run_pair(args, client=FakeClient())
    assert result['status'] == ('COMPLETE' if failure is None else 'FAILED')
    assert result['study_kind'] == study_kind
    for arm in result['arms']:
        records = study.read_rows(args.out / arm / 'records.jsonl')
        calls = study.read_rows(args.out / arm / 'calls.jsonl')
        assert len(records) == 1 and records[0]['id'] == Q['id']
        assert len(records[0]['samples']) >= 2 and len(calls) >= 2
        assert {c['question_id'] for c in calls} == {Q['id']}
        assert {c['mode'] for c in calls} == {arm if study_kind == 'declaration' else 'base'}
        assert result['arms'][arm]['pool_rows'] == (262 if arm == 'augmented' else 238)
        assert result['arms'][arm]['records_sha256'] == study.sha(args.out / arm / 'records.jsonl')
        if failure == 'transport':
            assert result['arms'][arm]['infrastructure_ids'] == [Q['id']]
    assert result['inputs_unchanged'] is (failure not in {'input_drift', 'pool_drift'})


def augmented_rows():
    from copy import deepcopy
    root = Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
    original = study.read_rows(root / 'src/plan/examples.jsonl')
    added = [{'business_id': 'fictional_teachers_2054', 'question': f'Synthetic total revenue {i}',
              'as_of_date': '2054-06-30', 'plan': {'type': 'number', 'measure': 'revenue',
              'period': {'kind': 'month', 'month': '2054-06'}}} for i in range(24)]
    return original, deepcopy(original) + added


@pytest.mark.parametrize('mutation', ['prefix', 'size', 'receiver', 'r0_business', 'unsupported', 'label'])
def test_reject_invalid_augmented_corpus(mutation, monkeypatch):
    monkeypatch.syspath_prepend('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
    original, augmented = augmented_rows()
    if mutation == 'prefix':
        augmented[0]['question'] = 'changed baseline row'
    elif mutation == 'size':
        augmented.pop()
    elif mutation == 'receiver':
        augmented[-1]['business_id'] = 'fictional_receiver'
    elif mutation == 'r0_business':
        augmented[-1]['business_id'] = original[0]['business_id']
    elif mutation == 'unsupported':
        augmented[-1]['plan'] = {'type': 'unsupported', 'reason': 'not a teacher'}
    else:
        augmented[-1]['answer'] = 10
    with pytest.raises(ValueError):
        study.check_augmented(original, augmented, {'fictional_receiver'})


def test_corpus_rejects_changed_original_prefix_bytes_before_preparing(tmp_path):
    from argparse import Namespace
    original, augmented = augmented_rows()
    pool = tmp_path / 'R2.jsonl'
    pool.write_text(''.join(' ' + json.dumps(row, ensure_ascii=False) + '\n' for row in augmented))
    args = Namespace(source=Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45'),
                     split=split_at(tmp_path), prepared=tmp_path / 'prepared', out=tmp_path / 'out',
                     config=None, workers=2, study_kind='corpus', examples=pool)
    with pytest.raises(ValueError, match='original R0 bytes'):
        study.run_pair(args)
    assert not args.out.exists() and not args.prepared.exists()
