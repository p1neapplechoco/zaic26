"""Source-row identity and bounded pandas work for auxiliary loading."""
import cProfile
import hashlib
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from pandas.core.indexing import _LocIndexer

from src.plan.semantic_relations import _Builder, _Invalid


def loader(raw, roles=None, order_ids=()):
    source = SimpleNamespace(meta={}, data=lambda table: raw)
    roles = {c: c for c in raw if not c.startswith('_')} if roles is None else roles
    return _Builder(source, {'events': roles}, {'conventions': [], 'intro': ''},
                    pd.DataFrame({'order_id': list(order_ids)}),
                    pd.DataFrame(columns=['ik', 'item_name', 'i_base_unit']), {}, True, {'name': {}})


def test_load_preserves_index_scoped_order_and_group_local_filldown():
    raw = pd.DataFrame([
        dict(order_id='O1', import_id='I1', item_name='One', amount=10, _source='A.csv', _sheet='S1'),
        dict(order_id=None, import_id=None, item_name='Two', amount=20, _source='A.csv', _sheet='S1'),
        dict(order_id=None, import_id=None, item_name='Three', amount=30, _source='B.csv', _sheet='S2'),
        dict(order_id='O2', import_id='I2', item_name='Four', amount=40, _source='B.csv', _sheet='S2'),
        dict(order_id=None, import_id=None, item_name='Five', amount=50, _source='A.csv', _sheet='S1'),
    ], index=[7, 3, 20, 4, 12])
    rows = loader(raw, order_ids=['A.csv|S1|O1', 'B.csv|S2|O2']).load('events')
    assert [r['_index'] for r in rows] == [7, 3, 20, 4, 12]
    assert [r['order_id'] for r in rows] == ['A.csv|S1|O1', 'A.csv|S1|O1', None, 'B.csv|S2|O2', 'A.csv|S1|O1']
    assert [r['import_id'] for r in rows] == ['I1', 'I1', None, 'I2', 'I1']
    assert [r['_group'] for r in rows] == ['A.csv|S1', 'A.csv|S1', 'B.csv|S2', 'B.csv|S2', 'A.csv|S1']
    assert len({r['_row_key'] for r in rows}) == 5


@pytest.mark.parametrize('amount,conflict', [(10, False), (11, True)])
def test_recorded_source_row_wins_over_index_and_row_fallback(amount, conflict):
    raw = pd.DataFrame([
        dict(order_id='O1', amount=10, _source='A.csv', _source_row='9', _row=100),
        dict(order_id='O1', amount=amount, _source='A.csv', _source_row='9', _row=200),
    ], index=[41, 17])
    builder = loader(raw, order_ids=['A.csv|O1'])
    if conflict:
        with pytest.raises(_Invalid, match='conflicting contents at source row') as error:
            builder.load('events')
        assert error.value.reason == 'conflicting_values'
    else:
        rows = builder.load('events')
        assert len(rows) == 1 and rows[0]['_index'] == 41
        assert rows[0]['order_id'] == 'A.csv|O1'
        assert builder.load('events') is rows


def test_numeric_provenance_keeps_existing_row_scalar_boxing():
    raw = pd.DataFrame({'expense_amount': [1.5], '_source_row': [2**53 + 1]})
    row = loader(raw).load('events')[0]
    # Whole-row pandas selection already promotes this numeric source ID to float.
    payload = json.dumps(('events', 'events', '', '9007199254740992'), ensure_ascii=False).encode()
    assert row['_row_key'] == hashlib.sha256(payload).hexdigest()[:24]
    assert row['expense_amount'] == '1.5'


def test_resolved_rows_preserve_pandas_missing_value_boxing():
    from src.plan.semantic import _resolve
    raw = pd.DataFrame({'plate': ['A', None], 'model': [None, 'X']})
    roles = {c: c for c in raw}
    expected = [row.to_dict() for _, row in _resolve(raw, roles).iterrows()]
    rows = loader(raw, roles=roles).load('events')
    values = [{key: row[key] for key in roles} for row in rows]
    assert json.dumps(values, default=str) == json.dumps(expected, default=str)


def test_resolved_numeric_rows_preserve_whole_row_promotion():
    raw = pd.DataFrame({'amount': [2**53 + 1], 'qty': [1.5]})
    row = loader(raw).load('events')[0]
    assert row['amount'] == float(2**53) and isinstance(row['amount'], float)
    assert row['qty'] == 1.5


def test_zero_bound_roles_preserve_source_rows():
    raw = pd.DataFrame({'_source': ['A.csv', 'B.csv']}, index=[3, 9])
    rows = loader(raw, roles={}).load('events')
    assert [(row['_index'], row['_source_id']) for row in rows] == [(3, 'A.csv'), (9, 'B.csv')]


@pytest.mark.parametrize('dtype', ['float16', 'float32', 'Float32', 'category'])
@pytest.mark.parametrize('value', [1.0, 1.1])
def test_object_row_provenance_preserves_low_precision_scalar_text(dtype, value):
    source_rows = pd.Series(np.array([value], dtype='float32') if dtype == 'category' else [value], dtype=dtype)
    raw = pd.DataFrame({'order_id': ['O1'], 'amount': [10], '_source': ['A.csv'],
                        '_source_row': source_rows})
    row = loader(raw, order_ids=['A.csv|O1']).load('events')[0]
    payload = json.dumps(('events', 'A.csv', '', str(value)), ensure_ascii=False).encode()
    assert row['_row_key'] == hashlib.sha256(payload).hexdigest()[:24]


def test_provenance_follows_resolved_index_when_order_changes(monkeypatch):
    from src.plan import semantic
    resolve = semantic._resolve
    monkeypatch.setattr(semantic, '_resolve', lambda *a, **k: resolve(*a, **k).iloc[::-1])
    raw = pd.DataFrame([
        dict(order_id='O1', amount=10, _source='First.csv'),
        dict(order_id='O2', amount=20, _source='Second.csv'),
    ], index=[9, 2])
    rows = loader(raw, order_ids=['First.csv|O1', 'Second.csv|O2']).load('events')
    assert [(r['_index'], r['_source_id'], r['order_id']) for r in rows] == [
        (2, 'Second.csv', 'Second.csv|O2'), (9, 'First.csv', 'First.csv|O1')]


def test_boolean_frame_index_is_aligned_by_label():
    raw = pd.DataFrame([
        dict(order_id='O1', amount=10, _source='First.csv'),
        dict(order_id='O2', amount=20, _source='Second.csv'),
    ], index=[True, False])
    rows = loader(raw, order_ids=['First.csv|O1', 'Second.csv|O2']).load('events')
    assert [(r['_index'], r['_source_id'], r['order_id']) for r in rows] == [
        (True, 'First.csv', 'First.csv|O1'), (False, 'Second.csv', 'Second.csv|O2')]


def test_duplicate_frame_index_keeps_existing_ambiguous_provenance_error():
    raw = pd.DataFrame([dict(order_id='O1', amount=10, _source='A.csv')]*2, index=[0, 0])
    with pytest.raises(ValueError, match='truth value of a Series'):
        loader(raw, order_ids=['O1']).load('events')


def test_duplicate_provenance_columns_keep_existing_ambiguous_error():
    raw = pd.DataFrame([[10, 'A.csv', 'B.csv']], columns=['amount', '_source', '_source'])
    with pytest.raises(ValueError, match='truth value of a Series'):
        loader(raw, roles={'amount': 'amount'}).load('events')


def test_large_load_uses_bounded_labeled_frame_lookups():
    def labeled_lookups(size):
        raw = pd.DataFrame([dict(order_id='O1', item_name='Item', amount=1, _source='A.csv', _row=i)
                            for i in range(size)])
        builder = loader(raw, order_ids=['A.csv|O1'])
        profile = cProfile.Profile()
        profile.enable()
        rows = builder.load('events')
        profile.disable()
        assert len(rows) == size and len({row['_row_key'] for row in rows}) == size
        return sum(entry.callcount for entry in profile.getstats()
                   if entry.code is _LocIndexer.__getitem__.__code__)

    small, large = labeled_lookups(32), labeled_lookups(500)
    assert large <= small, f'labeled frame lookups grew from {small} to {large} with row count'
