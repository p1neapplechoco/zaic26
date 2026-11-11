"""Explicit rulebook actions over fictional2049 tickets; no public query labels."""
import datetime as dt
from copy import deepcopy
import json
from pathlib import Path

import pandas as pd
import pytest

from src.plan import semantic_relations
from src.plan.semantic import _build, write_tables, make_profile, Semantic
from src.plan.names import NameIndex
from src.plan.engine import evaluate
from src.plan.schema import PlanError


POLICY = json.loads((Path(__file__).parent.parent / 'approved-policy-row.json').read_text())


class Source:
    def __init__(self, records):
        self.tables = {'tickets': pd.DataFrame(records)}
        self.rows = {'tickets': len(records)}
        self.raw = {'tickets': list(self.tables['tickets'])}

    def data(self, name):
        return self.tables[name]

    def calendar(self):
        return dt.date(2049, 1, 1), dt.date(2049, 12, 31)


def build_source(tmp_path_factory, policy):
    records = [dict(order_id=f'R{i}', ordered_at='2049-04-06', plate=f'59A-{11111+i}',
                    model='Fictional Lark', job=job, warranty=warranty, order_total=0 if warranty else 100)
               for i, (job, warranty) in enumerate([
                   ('nhớt + ruột', False), ('thay nhớt; thay ruột', False),
                   ('nhớt láp + vá ruột', False), ('Nhớt', True),
                   ('vá + làm điện', False), ('nhớt Motul', False), ('ruột xe', False)])]
    raw = Source(records)
    roles = {'tickets': {name: name for name in raw.raw['tickets']}}
    readme = {'files': [], 'columns': [], 'conventions': [], 'unit_conversions': []}
    if policy is not None:
        readme['repair_job_policy'] = policy
    built = _build(raw, readme, roles)
    path = tmp_path_factory.mktemp('synthetic_bare_jobs') / 'audit.duckdb'
    labels = lambda value, key: pd.DataFrame(value.items(), columns=[key, 'label'])
    write_tables(path, built['orders'], built['lines'], labels(built['item_labels'], 'ik'),
                 labels(built['cust_labels'], 'ckey'), relations=built['relations'])
    import duckdb
    with duckdb.connect(str(path), read_only=True) as con:
        profile = make_profile(con, False, False, True, dt.date(2049, 1, 1), dt.date(2049, 12, 31),
                               ticket_ledger=True, capabilities=built['capabilities'])
    semantic = Semantic('fictional_repair', path, 'ok', roles, built['checks'],
                        dt.date(2049, 1, 1), dt.date(2049, 12, 31), False, False, False, True, profile)
    return semantic, NameIndex.from_semantic(semantic)


@pytest.fixture(scope='module')
def source(tmp_path_factory):
    return build_source(tmp_path_factory, POLICY)


def count(source, job):
    semantic, names = source
    return evaluate({'type': 'number', 'measure': 'order_count', 'period': {'kind': 'month', 'month': '2049-04'},
                     'where': [{'field': 'job', 'value': job}]}, semantic, names, '2049-04-30', None)['answer']


def test_import_is_isolated():
    assert Path(semantic_relations.__file__).resolve().parent.parent == Path(__file__).parent / 'src'


@pytest.mark.parametrize('alias,key', [('nhớt', 'engine_oil'), ('NHỚT', 'engine_oil'), ('ruột', 'tube_replace')])
def test_explicit_bare_action_policy_unifies_source_keys_and_count(source, alias, key):
    semantic, names = source
    assert names.resolve('job', alias) == [key]
    assert count(source, alias) == 2
    assert count(source, key) == 2


def test_engine_oil_does_not_include_gearbox_or_branded_unknown_action(source):
    assert count(source, 'thay nhớt') == 2
    assert count(source, 'nhớt láp') == 1
    assert count(source, 'nhớt Motul') == 1


def test_new_tube_action_does_not_include_patching_or_unproved_long_name(source):
    assert count(source, 'thay ruột') == 2
    assert count(source, 'vá ruột') == 1
    assert count(source, 'ruột xe') == 1


def test_bare_patch_and_electrical_phrase_do_not_gain_unproved_synonyms(source):
    _, names = source
    assert names.resolve('job', 'vá') == ['va']
    assert names.resolve('job', 'làm điện') == ['lam dien']
    with pytest.raises(PlanError, match='not found'):
        names.resolve('job', 'sửa điện')


def test_warranty_stays_excluded_from_action_count(source):
    semantic, _ = source
    import duckdb
    with duckdb.connect(str(semantic.path), read_only=True) as con:
        assert con.execute("select count(*) from repair_jobs where job_key='engine_oil'").fetchone()[0] == 3
    assert count(source, 'engine_oil') == 2


@pytest.mark.parametrize('damage', ['absent', 'wrong_rulebook', 'wrong_row_hash', 'modified_row', 'negated_row'])
def test_independent_or_missing_policy_does_not_authorize_bare_action_aliases(tmp_path_factory, damage):
    policy = deepcopy(POLICY)
    if damage == 'absent': policy = None
    if damage == 'wrong_rulebook': policy['rulebook_sha256'] = 'independent-train-policy'
    if damage == 'wrong_row_hash': policy['row_sha256'] = 'different-policy'
    if damage == 'modified_row': policy['row'] += ' Other policy.'
    if damage == 'negated_row': policy['row'] = policy['row'].replace('là nhớt máy', 'không phải nhớt máy')
    untouched = build_source(tmp_path_factory, policy)
    assert untouched[1].resolve('job', 'nhớt') == ['nhot']
    assert untouched[1].resolve('job', 'ruột') == ['ruot']
    assert count(untouched, 'thay nhớt') == 1
    assert count(untouched, 'thay ruột') == 1


@pytest.mark.parametrize('job,expected', [
    ('nhớt; thay nhớt; Nhớt', {'engine_oil'}),
    ('ruột + thay ruột + ruột', {'tube_replace'}),
    ('không thay nhớt; không thay ruột', {'khong thay nhot', 'khong thay ruot'}),
    ('nhớt láp + ruột', {'nhot lap', 'tube_replace'}),
])
def test_compound_grain_and_negated_actions_are_preserved(job, expected):
    raw = Source([dict(order_id='C1', ordered_at='2049-04-06', plate='59A-11111',
                       model='Fictional Lark', job=job, warranty=False, order_total=100)])
    built = _build(raw, {'files': [], 'columns': [], 'conventions': [], 'unit_conversions': [],
                         'repair_job_policy': POLICY}, {'tickets': {c: c for c in raw.raw['tickets']}})
    jobs = built['relations']['repair_jobs']
    assert set(jobs.job_key) == expected
    assert len(jobs) == len(expected)
