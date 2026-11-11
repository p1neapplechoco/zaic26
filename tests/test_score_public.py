import pytest

from scripts.score_public import compare, read_jsonl


def fixtures():
    refs = [{'id': 'a', 'type': 'number', 'answer': 7}, {'id': 'b', 'type': 'boolean', 'answer': True},
            {'id': 'c', 'type': 'unanswerable', 'reason': 'Absent source'}]
    qs = [{'id': 'a', 'business_id': 'shop1'}, {'id': 'b', 'business_id': 'shop1'},
          {'id': 'c', 'business_id': 'shop2'}]
    return refs, qs


def test_nested_records_missing_and_wrong_formats_keep_full_denominator():
    refs, qs = fixtures()
    preds = [{'id': 'a', 'prediction': {'type': 'number', 'answer': 7}},
             {'id': 'b', 'prediction': {'type': 'boolean', 'answer': 1}}]
    result = compare(preds, refs, qs)
    assert result['all'] == {'n': 3, 'correct': 1, 'wrong': 1, 'abstain': 1, 'PA': 0.0}
    assert result['by_business']['shop2']['abstain'] == 1
    assert result['by_type']['unanswerable']['n'] == 1
    assert result['missing_predictions_scored_as_abstain'] == 1


def test_recorded_scope_is_explicit_subset_and_null_is_abstain():
    refs, qs = fixtures()
    result = compare([{'id': 'a', 'prediction': None}], refs, qs, scope='recorded')
    assert result['reference_n'] == 3 and result['evaluated_n'] == 1
    assert result['missing_outside_scope_ignored'] == 2
    assert result['all']['abstain'] == 1
    assert result['missing_predictions_scored_as_abstain'] == 0


def test_existing_scorer_preserves_alias_and_unordered_table_semantics():
    refs = [{'id': 'a', 'type': 'table', 'answer': {'columns': ['name', 'amount'], 'rows': [['One', 5], ['Two', 9]]}},
            {'id': 'b', 'type': 'string', 'answer': 'Original', 'alias': ['Alternative']}]
    qs = [{'id': qid, 'business_id': 'shop'} for qid in ['a', 'b']]
    preds = [{'id': 'a', 'type': 'table', 'answer': {'columns': ['amount', 'name'], 'rows': [[9, 'Two'], [5, 'One']]}},
             {'id': 'b', 'type': 'string', 'answer': 'Alternative'}]
    assert compare(preds, refs, qs)['all']['PA'] == 1


@pytest.mark.parametrize('kind', ['duplicate_prediction', 'unknown_prediction', 'duplicate_reference', 'incomplete_reference'])
def test_reject_ambiguous_or_out_of_dataset_ids(kind):
    refs, qs = fixtures()
    preds = [{'id': 'a', 'type': 'abstain'}]
    if kind == 'duplicate_prediction': preds *= 2
    if kind == 'unknown_prediction': preds = [{'id': 'dev_only', 'type': 'abstain'}]
    if kind == 'duplicate_reference': refs.append(refs[0])
    if kind == 'incomplete_reference': refs.pop()
    with pytest.raises(ValueError):
        compare(preds, refs, qs, scope='recorded')


@pytest.mark.parametrize('value', ['NaN', 'Infinity', '-Infinity', '1e999'])
def test_reject_nonfinite_json_including_overflow_and_nested_records(tmp_path, value):
    path = tmp_path / 'pred.jsonl'
    path.write_text('{"id":"a","prediction":{"type":"number","answer":' + value + '}}\n')
    with pytest.raises(ValueError, match='nonfinite'):
        read_jsonl(path)


def test_wrong_answers_reduce_pa_and_unanswerable_is_not_omitted():
    refs, qs = fixtures()
    result = compare([{'id': 'a', 'type': 'number', 'answer': 8},
                      {'id': 'b', 'type': 'abstain'}, {'id': 'c', 'type': 'unanswerable'}], refs, qs)
    assert result['all'] == {'n': 3, 'correct': 1, 'wrong': 1, 'abstain': 1, 'PA': 0.0}
