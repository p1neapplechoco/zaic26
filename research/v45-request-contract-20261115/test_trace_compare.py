"""Fictional direct traces permit only complete unordered GROUP BY row bags."""
from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SQL = ('SELECT category AS k, sum(amount) AS v FROM fictional_sales '
       'WHERE flag = ? GROUP BY 1')


def implementation():
    path = HERE / 'trace_compare.py'
    assert path.is_file(), 'direct SQL trace comparator is not implemented'
    spec = importlib.util.spec_from_file_location('fictional_trace_compare', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def record():
    answer = {'type': 'number', 'answer': 23}
    return {'status': 'source_plan', 'prediction': answer, 'latency_s': 1.25,
            'intent': {'fields': {'measure': {'value': 'revenue', 'evidence': [[8, 12], [0, 4]]}}},
            'samples': [], 'source_plan': {
                'plan': {'type': 'number', 'measure': 'revenue', 'by': 'category',
                         'pick': {'output': 'count'}},
                'answer': deepcopy(answer),
                'sql': [{'sql': SQL, 'params': [True], 'rows': [['zeta', 5], ['alpha', 18]]}]}}


def test_complete_unordered_grouped_trace_has_canonical_rows(record):
    normalized = implementation().normalize_native_result(record)
    assert normalized['source_plan']['sql'][0]['rows'] == [['alpha', 18], ['zeta', 5]]
    other = deepcopy(record)
    other['source_plan']['sql'][0]['rows'].reverse()
    assert implementation().verify_direct_trace_permutation(record, other) is True


def test_normalizer_does_not_mutate_or_share_input(record):
    original = deepcopy(record)
    normalized = implementation().normalize_native_result(record)
    assert record == original
    normalized['intent']['fields']['measure']['evidence'].append([100, 101])
    normalized['source_plan']['sql'][0]['rows'][0][0] = 'changed'
    assert record == original


def test_only_direct_sql_rows_change_and_latency_is_retained(record):
    record['prediction'] = {'type': 'table', 'answer': [['zeta', 5], ['alpha', 18]]}
    record['source_plan']['answer'] = deepcopy(record['prediction'])
    record['source_plan']['plan']['type'] = 'table'
    record['source_plan']['plan']['where'] = [{'value': ['zeta', 'alpha']}]
    record['source_plan']['sql'][0]['params'] = ['zeta', 'alpha']
    record['unrelated'] = {'sql': [{'sql': SQL, 'params': [], 'rows': [['zeta'], ['alpha']]}]}
    normalized = implementation().normalize_native_result(record)
    expected = deepcopy(record)
    expected['source_plan']['sql'][0]['rows'] = [['alpha', 18], ['zeta', 5]]
    assert normalized == expected
    assert normalized['latency_s'] == 1.25


def test_duplicate_rows_are_preserved_exactly(record):
    record['source_plan']['sql'][0]['rows'] = [['zeta', 5], ['alpha', 18], ['zeta', 5]]
    normalized = implementation().normalize_native_result(record)
    assert normalized['source_plan']['sql'][0]['rows'] == [['alpha', 18], ['zeta', 5], ['zeta', 5]]


@pytest.mark.parametrize('rows', [
    [['alpha', 18]],
    [['alpha', 18], ['zeta', 5], ['zeta', 5]],
    [['alpha', 18], ['theta', 5]],
    [['alpha', 19], ['zeta', 5]],
])
def test_truncation_count_membership_and_value_changes_remain_differences(record, rows):
    other = deepcopy(record)
    other['source_plan']['sql'][0]['rows'] = rows
    assert implementation().verify_direct_trace_permutation(record, other) is False


@pytest.mark.parametrize('field', ['prediction', 'answer', 'plan', 'intent', 'params', 'query', 'latency', 'request'])
def test_non_row_result_changes_remain_differences(record, field):
    other = deepcopy(record)
    other['source_plan']['sql'][0]['rows'].reverse()
    if field == 'prediction':
        other['prediction'] = {'type': 'number', 'answer': 99}
    elif field == 'answer':
        other['source_plan']['answer']['answer'] = 99
    elif field == 'plan':
        other['source_plan']['plan']['measure'] = 'stock'
    elif field == 'intent':
        other['intent']['fields']['measure']['evidence'].reverse()
    elif field == 'params':
        other['source_plan']['sql'][0]['params'] = [False]
    elif field == 'query':
        other['source_plan']['sql'][0]['sql'] = SQL.replace('amount', 'cost')
    elif field == 'latency':
        other['latency_s'] = 9.5
    else:
        other['request'] = {'messages': [{'role': 'user', 'content': 'Changed request'}]}
    assert implementation().verify_direct_trace_permutation(record, other) is False


@pytest.mark.parametrize('status', ['failed', 'guarded', 'source_verified', 'planner_request', 'agree', None])
def test_non_direct_success_results_are_untouched(record, status):
    record['status'] = status
    assert implementation().normalize_native_result(record) == record
    other = deepcopy(record)
    other['source_plan']['sql'][0]['rows'].reverse()
    assert implementation().verify_direct_trace_permutation(record, other) is False


@pytest.mark.parametrize('query', [
    SQL + ' ORDER BY 1', SQL + ' LIMIT 1', SQL + ' OFFSET 1', SQL + ' FETCH FIRST 1 ROW ONLY',
    SQL + ';', SQL + ' -- comment', SQL.replace('SELECT ', 'SELECT TOP 1 ', 1),
    SQL.replace('fictional_sales', '(SELECT * FROM fictional_sales ORDER BY amount)'),
    SQL.replace('fictional_sales', '(SELECT * FROM fictional_sales LIMIT 1)'),
    SQL.replace('fictional_sales', 'fictional_sales TABLESAMPLE 5'),
    SQL.replace('fictional_sales', 'fictional_sales USING SAMPLE 5'),
    SQL.replace('sum(amount)', 'sum(amount) OVER ()'),
    SQL.replace('sum(amount)', 'random()'), SQL.replace('sum(amount)', 'rand()'),
    SQL.replace('sum(amount)', 'uuid()'), SQL.replace('sum(amount)', 'now()'),
    SQL.replace('sum(amount)', 'current_timestamp'),
    SQL.replace('sum(amount)', 'sum(amount) /* comment */'),
    SQL.replace('sum(amount)', 'sum(amount) -- comment\n'),
    SQL.replace('GROUP BY 1', 'GROUP BY 10'), SQL.replace('GROUP BY 1', 'GROUP BY 1, 2'),
    SQL.replace('GROUP BY 1', 'GROUP BY category'), SQL.replace(' GROUP BY 1', ''),
    SQL.replace('WHERE flag = ?', "WHERE flag = 'incomplete"),
    SQL.replace('WHERE flag = ?', 'WHERE (flag = ?'),
    SQL.replace('WHERE flag = ?', 'WHERE flag = ?)'),
    SQL.replace('SELECT ', 'DELETE ', 1),
])
def test_ordered_partial_sampled_or_volatile_sql_is_not_normalized(record, query):
    record['source_plan']['sql'][0]['sql'] = query
    assert implementation().normalize_native_result(record) == record
    other = deepcopy(record)
    other['source_plan']['sql'][0]['rows'].reverse()
    assert implementation().verify_direct_trace_permutation(record, other) is False


def test_group_by_whitespace_and_deterministic_literals_are_accepted(record):
    record['source_plan']['sql'][0]['sql'] = (
        "  select strftime(d, '%Y-%m') AS k, sum(amount) AS v "
        'from fictional_sales where flag = ? group\nby\t1  \n')
    normalized = implementation().normalize_native_result(record)
    assert normalized['source_plan']['sql'][0]['rows'] == [['alpha', 18], ['zeta', 5]]
    assert normalized['source_plan']['sql'][0]['sql'] == record['source_plan']['sql'][0]['sql']


@pytest.mark.parametrize('mutation', [
    'source_error', 'source_extra', 'source_missing_answer', 'source_not_dict',
    'trace_extra', 'trace_missing_params', 'trace_not_dict', 'params_not_list',
    'rows_not_list', 'row_not_list', 'nested_cell', 'nonfinite_cell', 'sql_not_list',
])
def test_non_native_shapes_and_truncation_metadata_are_untouched(record, mutation):
    direct = record['source_plan']
    trace = direct['sql'][0]
    if mutation == 'source_error':
        direct['error'] = 'Fictional error'
    elif mutation == 'source_extra':
        direct['rows_total'] = 100
    elif mutation == 'source_missing_answer':
        del direct['answer']
    elif mutation == 'source_not_dict':
        record['source_plan'] = list(direct.items())
    elif mutation == 'trace_extra':
        trace['truncated'] = True
    elif mutation == 'trace_missing_params':
        del trace['params']
    elif mutation == 'trace_not_dict':
        direct['sql'][0] = list(trace.items())
    elif mutation == 'params_not_list':
        trace['params'] = (True,)
    elif mutation == 'rows_not_list':
        trace['rows'] = tuple(trace['rows'])
    elif mutation == 'row_not_list':
        trace['rows'][0] = tuple(trace['rows'][0])
    elif mutation == 'nested_cell':
        trace['rows'][0][0] = ['zeta']
    elif mutation == 'nonfinite_cell':
        trace['rows'][0][1] = float('inf')
    else:
        direct['sql'] = tuple(direct['sql'])
    assert implementation().normalize_native_result(record) == record


def test_multiple_trace_queries_keep_query_order_and_noneligible_rows(record):
    record['source_plan']['sql'].append({'sql': SQL + ' ORDER BY 1', 'params': [],
                                       'rows': [['zeta', 5], ['alpha', 18]]})
    normalized = implementation().normalize_native_result(record)
    assert normalized['source_plan']['sql'] == [
        {'sql': SQL, 'params': [True], 'rows': [['alpha', 18], ['zeta', 5]]},
        {'sql': SQL + ' ORDER BY 1', 'params': [], 'rows': [['zeta', 5], ['alpha', 18]]},
    ]


@pytest.mark.parametrize('value', [None, [], 'fictional', 17])
def test_other_input_types_are_copied_without_normalization(value):
    assert implementation().normalize_native_result(value) == value
