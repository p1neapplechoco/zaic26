"""A source-declared import unit can price one proven duplicate lot."""
import pandas as pd
import pytest

from test_plan_relation_builders import build, duplicate_lot_sources, status


DECLARED_UNIT = ('`details.import_price` là giá nhập một đơn vị, '
                 'theo đơn vị nhập của dòng.')


@pytest.mark.parametrize('unlabelled_price', [10, 999])
def test_scoped_import_price_contract_prices_unique_lot_without_interpreting_other_price(unlabelled_price):
    tables, meta, readme = duplicate_lot_sources(
        detail=dict(import_price=40, import_unit='pack', qty=1),
        ledger=dict(import_price=unlabelled_price))
    readme['conventions'].append(dict(text=DECLARED_UNIT))
    r = build(tables, meta=meta, readme=readme,
              catalog={'fac': {(('id', 'P'), 'pack'): 4}})
    assert status(r, 'lots') == status(r, 'lots.cost') == 'available'
    assert r.frames['lots'].qty_base.tolist() == [4]
    assert r.frames['lots'].unit_cost_base.tolist() == [10]


@pytest.mark.parametrize('contract', ['', DECLARED_UNIT.replace('details.', 'other.')])
def test_unscoped_or_other_table_unit_contract_does_not_price_unknown_basis(contract):
    tables, meta, readme = duplicate_lot_sources(
        detail=dict(import_price=40, import_unit='pack', qty=1), ledger=dict(import_price=10))
    readme['conventions'].append(dict(text=contract))
    r = build(tables, meta=meta, readme=readme,
              catalog={'fac': {(('id', 'P'), 'pack'): 4}})
    assert status(r, 'lots.cost') == 'error'
    assert pd.isna(r.frames['lots'].unit_cost_base.iloc[0])


def test_scoped_import_cost_cannot_override_an_explicit_unknown_conversion():
    tables, meta, readme = duplicate_lot_sources(
        detail=dict(import_price=40, import_unit='pack', qty=1),
        ledger=dict(import_price=40, import_unit='unknown_unit'))
    readme['conventions'].append(dict(text=DECLARED_UNIT))
    r = build(tables, meta=meta, readme=readme,
              catalog={'fac': {(('id', 'P'), 'pack'): 4}})
    assert status(r, 'lots.cost') == 'error'
    assert pd.isna(r.frames['lots'].unit_cost_base.iloc[0])


def test_scoped_import_price_requires_matching_recorded_quantity_conversion():
    tables, meta, readme = duplicate_lot_sources(
        detail=dict(import_price=40, import_unit='pack', qty=2), ledger=dict(import_price=10))
    readme['conventions'].append(dict(text=DECLARED_UNIT))
    r = build(tables, meta=meta, readme=readme,
              catalog={'fac': {(('id', 'P'), 'pack'): 4}})
    assert status(r, 'lots') == 'error'
    assert r.capabilities['lots']['reason'] == 'conflicting_values'
