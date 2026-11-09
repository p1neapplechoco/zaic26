"""Reference scoring tests use synthetic labels, never the public answer file."""
import importlib.util
import json
import hashlib
from pathlib import Path

import pytest


def module():
    path = Path(__file__).with_name('public_eval.py')
    assert path.exists(), 'automatic public-reference evaluator is missing'
    spec = importlib.util.spec_from_file_location('public_eval', path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def put(path, value, *, lines=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(v, ensure_ascii=False) + '\n' for v in value)
                    if lines else json.dumps(value, ensure_ascii=False))
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def case(tmp_path):
    refs = [{'id': 'a', 'type': 'number', 'answer': 1.234567},
            {'id': 'b', 'type': 'string', 'answer': 'Ngô Hồng Duy'},
            {'id': 'c', 'type': 'list', 'answer': ['Alpha', 3]},
            {'id': 'd', 'type': 'table', 'answer': {'columns': ['person', 'qty'], 'rows': [['A', 2], ['B', 3]]}},
            {'id': 'e', 'type': 'unanswerable', 'reason': 'source absent'},
            {'id': 'f', 'type': 'date', 'answer': '2026-04'}]
    qs = [{'id': r['id'], 'business_id': 'x' if i < 3 else 'y', 'question': 'synthetic'}
          for i, r in enumerate(refs)]
    pred = [refs[0], dict(refs[1], answer='Ngo Hong Duy'), dict(refs[2], answer=[3, 'Alpha']),
            dict(refs[3], answer={'columns': ['qty', 'person'], 'rows': [[3, 'B'], [2, 'A']]}),
            {'id': 'e', 'type': 'unanswerable'}]
    paths = {'pred': put(tmp_path / 'pred.jsonl', pred, lines=True),
             'reference': put(tmp_path / 'reference.jsonl', refs, lines=True),
             'questions': put(tmp_path / 'public/questions.jsonl', qs, lines=True)}
    paths['receipt'] = put(tmp_path / 'receipt.json', {
        'reference_sha256': sha(paths['reference']), 'questions': len(refs),
        'reference_provenance': 'owner_confirmed_max_submission', 'owner_reported_score': 1.0})
    source = put(tmp_path / 'public/data/x/catalog.json', {'source': 'synthetic'})
    paths['aliases'] = put(tmp_path / 'aliases.json', {
        'schema': 1, 'kind': 'source_verified_aliases', 'prediction_independent': True,
        'reference_sha256': sha(paths['reference']), 'questions_sha256': sha(paths['questions']),
        'source_files': [['data/x/catalog.json', sha(source)]],
        'aliases': {'b': ['Ngo Hong Duy']}})
    return paths


def evaluate(case, *, aliases=False):
    return module().evaluate(case['pred'], case['reference'], case['questions'], case['receipt'],
                             case['aliases'] if aliases else None)


def test_missing_predictions_are_scored_and_counted(case):
    report = evaluate(case)
    assert report['strict']['all'] == {
        'n': 6, 'correct': 3, 'wrong': 2, 'abstained': 1, 'PA_vs_reference': 1 / 6,
        'precision': 3 / 5, 'coverage': 5 / 6}
    assert report['completeness'] == {'expected': 6, 'recorded': 5, 'missing': 1, 'complete': False}
    assert report['strict']['per_business']['x']['wrong'] == 2
    assert report['strict']['per_type']['table']['correct'] == 1
    assert report['reference_provenance'] == 'owner_confirmed_max_submission'
    assert report['official_leaderboard_score'] is None
    assert report['hashes']['reference'] == sha(case['reference'])
    assert all(set(r) <= {'id', 'reference_type', 'missing', 'strict_score', 'alias_score'}
               for r in report['details'])


def test_source_aliases_do_not_change_strict_or_numeric_and_order_rules(case):
    report = evaluate(case, aliases=True)
    assert report['strict']['all']['wrong'] == 2
    assert report['source_alias_aware']['all']['correct'] == 4
    assert report['source_alias_aware']['all']['wrong'] == 1  # list order stays wrong
    assert report['hashes']['aliases'] == sha(case['aliases'])


def test_complete_reference_self_scores_one(case):
    case['pred'] = case['reference']
    report = evaluate(case)
    assert report['strict']['all']['PA_vs_reference'] == 1
    assert report['completeness']['complete'] is True


@pytest.mark.parametrize('content', [
    '{"id":"a","id":"b","type":"abstain"}\n',
    '{"id":"a","type":"number","answer":NaN}\n',
    '{"id":"a","type":"number","answer":1e999}\n',
    '{"id":"a","type":"abstain"}\n{"id":"a","type":"abstain"}\n',
    '{"id":"unknown","type":"abstain"}\n',
])
def test_rejects_untrustworthy_prediction_json(case, content):
    case['pred'].write_text(content)
    with pytest.raises(ValueError):
        evaluate(case)


@pytest.mark.parametrize('row,expected', [
    ({'id': 'a', 'type': 'number', 'answer': '1.234567'}, -1),
    ({'id': 'a', 'type': 'boolean', 'answer': 1}, -1),
    ({'id': 'a', 'type': 'unanswerable', 'reason': 4}, 0),
    ({'id': 'a', 'type': 'abstain', 'answer': 1}, 0),
    ({'id': 'f', 'type': 'date', 'answer': '2026-02-31'}, -1),
    ({'id': 'd', 'type': 'table', 'answer': {'columns': ['x'], 'rows': [[1, 2]]}}, -1),
])
def test_wrong_predictions_keep_official_scores_without_coercion(case, row, expected):
    put(case['pred'], [row], lines=True)
    report = evaluate(case)
    detail = next(d for d in report['details'] if d['id'] == row['id'])
    assert detail['strict_score'] == expected
    assert report['strict']['all']['wrong'] == (expected == -1)


def test_malformed_reference_is_rejected(case):
    rows = [json.loads(s) for s in case['reference'].read_text().splitlines()]
    rows[0]['answer'] = '1.234567'
    put(case['reference'], rows, lines=True)
    receipt = json.loads(case['receipt'].read_text()); receipt['reference_sha256'] = sha(case['reference'])
    put(case['receipt'], receipt)
    with pytest.raises(ValueError, match='format'):
        evaluate(case)


def test_rejects_stale_reference_receipt(case):
    receipt = json.loads(case['receipt'].read_text())
    receipt['reference_sha256'] = '0' * 64
    put(case['receipt'], receipt)
    with pytest.raises(ValueError, match='reference'):
        evaluate(case)


@pytest.mark.parametrize('mutation', ['count', 'order', 'abstain'])
def test_requires_complete_typed_reference_in_question_order(case, mutation):
    refs = [json.loads(s) for s in case['reference'].read_text().splitlines()]
    if mutation == 'count': refs.pop()
    if mutation == 'order': refs.reverse()
    if mutation == 'abstain': refs[0] = {'id': 'a', 'type': 'abstain'}
    put(case['reference'], refs, lines=True)
    receipt = json.loads(case['receipt'].read_text()); receipt['reference_sha256'] = sha(case['reference'])
    put(case['receipt'], receipt)
    with pytest.raises(ValueError):
        evaluate(case)


@pytest.mark.parametrize('key,value', [
    ('reference_sha256', '0' * 64), ('questions_sha256', '0' * 64),
    ('prediction_independent', False), ('kind', 'guessed_aliases'),
    ('aliases', {'unknown': ['X']}), ('aliases', {'a': ['1.2']}),
    ('aliases', {'c': [['Alpha']]}), ('aliases', {'b': [['Ngo Hong Duy']]}),
])
def test_rejects_stale_or_incompatible_alias_registry(case, key, value):
    aliases = json.loads(case['aliases'].read_text()); aliases[key] = value
    put(case['aliases'], aliases)
    with pytest.raises(ValueError, match='alias'):
        evaluate(case, aliases=True)


def test_rejects_alias_registry_after_its_source_changes(case):
    (case['questions'].parent / 'data/x/catalog.json').write_text('changed source')
    with pytest.raises(ValueError, match='source'):
        evaluate(case, aliases=True)
