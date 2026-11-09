"""Column-to-identity integration over synthetic source catalogs."""
import pytest

from src.plan.roles import column_roles
from src.plan.semantic import _build, build_semantic
from src.plan.names import NameIndex
from src.plan.schema import PlanError
from test_plan_attributes_debt import Source, sale


def resolve_source(tables):
    source = Source(tables)
    readme = dict(columns=[], conventions=[], files=[], unit_conversions=[])
    roles = column_roles(readme, source.raw, {})
    return _build(source, readme, roles), roles


@pytest.mark.parametrize('code,name,group', [
    ('Mã KH mua', 'Khách hàng mua', 'Kiểu khách'),
    ('MaKhachHang', 'TenGoi', 'LoaiKhachHang'),
])
def test_customer_catalog_group_joins_by_recorded_code(code, name, group):
    result, roles = resolve_source({
        'sales': [sale('O1', 'P', customer_id='C1'), sale('O2', 'P', customer_id='C2'),
                  sale('O3', 'P', customer_id=None)],
        'customers': [{code: 'C1', name: 'Customer One', group: 'sỉ', 'Đối tượng KH': 'Cá nhân'},
                      {code: 'C2', name: 'Customer Two', group: 'lẻ', 'Đối tượng KH': 'Cá nhân'}],
    })
    assert roles['customers'][group] == 'customer_group'
    assert roles['customers']['Đối tượng KH'] == 'customer_type'
    assert result['orders'].customer_group.tolist() == ['sỉ', 'lẻ', None]
    assert result['cust_labels'] == {'C1': 'Customer One', 'C2': 'Customer Two'}


@pytest.mark.parametrize('code', ['MaNhanVien', 'Mã NV'])
def test_plain_staff_code_name_roster_binds_sales_and_lines(code):
    result, roles = resolve_source({
        'sales': [sale('O1', 'P', staff='N1'), sale('O2', 'P', staff='N2')],
        'roster': [{code: 'N1', 'TenGoi': 'Nguyễn Bình'},
                   {code: 'N2', 'TenGoi': 'Trần Hoa'}],
    })
    assert roles['roster'] == {code: 'staff_id', 'TenGoi': 'staff'}
    assert result['orders'].staff.tolist() == ['Nguyễn Bình', 'Trần Hoa']
    assert result['lines'].staff.tolist() == ['Nguyễn Bình', 'Trần Hoa']
    assert result['staff_aliases']['N1'] == ['Nguyễn Bình']


def test_staff_namesakes_keep_distinct_codes_and_money():
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', 100, staff='N1'), sale('O2', 'P', 200, staff='N2')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'},
                   {'MaNhanVien': 'N2', 'TenGoi': 'Nguyễn Bình'}],
    })
    assert result['orders'].staff.tolist() == ['N1', 'N2']
    assert result['lines'].staff.tolist() == ['N1', 'N2']
    index = NameIndex({'staff': [('N1', 'N1'), ('N2', 'N2')]}, set(), set())
    index.staff_aliases = result['staff_aliases']
    for code, amount in [('N1', 100), ('N2', 200)]:
        keys = index.resolve('staff', code)
        assert result['orders'].loc[result['orders'].staff.isin(keys), 'order_total'].sum() == amount
    with pytest.raises(PlanError, match='ambiguous'):
        index.resolve('staff', 'Nguyễn Bình')


def test_staff_namesake_commissions_join_the_recorded_codes():
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', 100, staff='N1'), sale('O2', 'P', 200, staff='N2')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình', 'commission_pct': 10},
                   {'MaNhanVien': 'N2', 'TenGoi': 'Nguyễn Bình', 'commission_pct': 20}],
    })
    assert result['orders'].staff.tolist() == ['N1', 'N2']
    assert result['capabilities']['staff_rates']['status'] == 'available'
    assert result['relations']['staff_rates'].to_dict('records') == [
        {'staff': 'N1', 'commission_pct': 10}, {'staff': 'N2', 'commission_pct': 20}]


@pytest.mark.parametrize('second_name,keys', [('Trần Hoa', ['Nguyễn Bình', 'Trần Hoa']),
                                             ('Nguyễn Bình', ['N1', 'N2'])])
def test_separate_code_only_commission_roster_uses_full_catalog_identity(second_name, keys):
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', 100, staff='N1'), sale('O2', 'P', 200, staff='N2')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'},
                   {'MaNhanVien': 'N2', 'TenGoi': second_name}],
        'rates': [{'MaNhanVien': 'N1', 'commission_pct': 10},
                  {'MaNhanVien': 'N2', 'commission_pct': 20}],
    })
    assert result['orders'].staff.tolist() == keys
    assert result['capabilities']['staff_rates']['status'] == 'available'
    assert result['relations']['staff_rates'].to_dict('records') == [
        {'staff': keys[0], 'commission_pct': 10}, {'staff': keys[1], 'commission_pct': 20}]


def test_name_only_commission_cannot_choose_between_staff_namesakes():
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', staff='N1'), sale('O2', 'P', staff='N2')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'},
                   {'MaNhanVien': 'N2', 'TenGoi': 'Nguyễn Bình'}],
        'rates': [{'staff': 'Nguyễn Bình', 'commission_pct': 10}],
    })
    assert result['orders'].staff.tolist() == ['N1', 'N2']
    assert result['capabilities']['staff_rates']['status'] == 'error'


def test_mixed_valid_and_ambiguous_staff_rates_fail_the_capability():
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', 100, staff='N1'), sale('O2', 'P', 200, staff='N2')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'},
                   {'MaNhanVien': 'N2', 'TenGoi': 'Nguyễn Bình'}],
        'rates': [{'staff_id': 'N1', 'commission_pct': 10},
                  {'staff': 'Nguyễn Bình', 'commission_pct': 20}],
    })
    assert result['capabilities']['staff_rates']['status'] == 'error'
    assert result['capabilities']['staff_rates']['reason'] == 'ambiguous_key'


def test_colliding_staff_code_does_not_pick_one_roster_name():
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', staff='N1')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'},
                   {'MaNhanVien': 'N1', 'TenGoi': 'Trần Hoa'}],
    })
    assert result['orders'].staff.tolist() == ['N1']
    assert result['staff_aliases']['N1'] == ['Nguyễn Bình', 'Trần Hoa']
    index = NameIndex({'staff': [('N1', 'N1')]}, set(), set())
    index.staff_aliases = result['staff_aliases']
    index.staff_codes = result.get('staff_codes', {})
    with pytest.raises(PlanError, match='ambiguous'):
        index.resolve('staff', 'N1')


def test_conflicting_names_stay_ambiguous_when_both_need_code_fallback():
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', 100, staff='N1')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'N2'},
                   {'MaNhanVien': 'N1', 'TenGoi': 'N3'},
                   {'MaNhanVien': 'N2', 'TenGoi': 'Trần Hoa'},
                   {'MaNhanVien': 'N3', 'TenGoi': 'Nguyễn Bình'}],
        'rates': [{'staff_id': 'N1', 'commission_pct': 10}],
    })
    assert result['orders'].staff.tolist() == ['N1']
    index = NameIndex({'staff': [('N1', 'N1')]}, set(), set())
    index.staff_aliases = result['staff_aliases']
    index.staff_codes = result.get('staff_codes', {})
    with pytest.raises(PlanError, match='ambiguous'):
        index.resolve('staff', 'N1')
    assert result['capabilities']['staff_rates']['status'] == 'error'
    assert result['capabilities']['staff_rates']['reason'] == 'ambiguous_key'


@pytest.mark.parametrize('roster,second_code,keys', [
    ([{'MaNhanVien': 'N1', 'TenGoi': 'N2'},
      {'MaNhanVien': 'N2', 'TenGoi': 'Trần Hoa'}], 'N2', ['N1', 'Trần Hoa']),
    ([{'MaNhanVien': 'N1', 'TenGoi': 'N2'},
      {'MaNhanVien': 'N2', 'TenGoi': 'N1'}], 'N2', ['N1', 'N2']),
    ([{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'},
      {'MaNhanVien': 'Nguyễn Bình', 'TenGoi': None}], 'Nguyễn Bình', ['N1', 'Nguyễn Bình']),
    ([{'MaNhanVien': 'Nguyễn Bình', 'TenGoi': None},
      {'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'}], 'Nguyễn Bình', ['N1', 'Nguyễn Bình']),
    ([{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'}], 'Nguyễn Bình', ['N1', 'Nguyễn Bình']),
])
def test_staff_display_names_cannot_merge_reserved_code_money_or_rates(roster, second_code, keys):
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', 100, staff='N1'), sale('O2', 'P', 200, staff=second_code)],
        'roster': roster,
        'rates': [{'staff_id': 'N1', 'commission_pct': 10},
                  {'staff_id': second_code, 'commission_pct': 20}],
    })
    assert result['orders'].staff.tolist() == keys
    assert result['lines'].staff.tolist() == keys
    index = NameIndex({'staff': [(key, key) for key in keys]}, set(), set())
    index.staff_aliases = result['staff_aliases']
    index.staff_codes = result.get('staff_codes', {})
    for code, amount in [('N1', 100), (second_code, 200)]:
        selected = result['orders'].staff.isin(index.resolve('staff', code))
        assert result['orders'].loc[selected, 'order_total'].sum() == amount
    assert result['capabilities']['staff_rates']['status'] == 'available'
    assert result['relations']['staff_rates'].to_dict('records') == [
        {'staff': keys[0], 'commission_pct': 10}, {'staff': keys[1], 'commission_pct': 20}]


@pytest.mark.parametrize('second_code,second_name,ambiguous', [
    ('N2', 'Trần Hoa', 'N2'),
    ('Nguyễn Bình', None, 'Nguyễn Bình'),
])
def test_name_only_rates_cannot_take_exact_code_precedence(second_code, second_name, ambiguous):
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', 100, staff='N1'), sale('O2', 'P', 200, staff=second_code)],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': ambiguous},
                   {'MaNhanVien': second_code, 'TenGoi': second_name}],
        'rates': [{'staff_id': 'N1', 'commission_pct': 10},
                  {'staff': ambiguous, 'commission_pct': 20}],
    })
    assert result['capabilities']['staff_rates']['status'] == 'error'
    assert result['capabilities']['staff_rates']['reason'] == 'ambiguous_key'


def test_missing_staff_does_not_match_a_literal_none_code():
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', 100, staff=None), sale('O2', 'P', 200, staff='None')],
        'roster': [{'MaNhanVien': 'None', 'TenGoi': 'Trần Hoa'}],
    })
    assert result['orders'].staff.isna().tolist() == [True, False]
    assert result['orders'].staff.iloc[1] == 'Trần Hoa'
    index = NameIndex({'staff': [('Trần Hoa', 'Trần Hoa')]}, set(), set())
    index.staff_aliases = result['staff_aliases']
    index.staff_codes = result.get('staff_codes', {})
    with pytest.raises(PlanError, match='not found'):
        index.resolve('staff', None)


def test_exact_staff_code_bindings_reach_semantic_queries(tiny_source, tmp_path):
    from test_plan_auxiliary import answer

    readme = '# Shop\n'
    db = tiny_source('staff_codes', 'Sales.csv', [
        sale('O1', 'P', 100, staff='N1', plate='59A-12345', job='Thay nhớt', warranty=False),
        sale('O2', 'P', 200, staff='N2', plate='59B-12345', job='Thay nhớt', warranty=False)], readme,
        extra={'Staff.csv': [{'MaNhanVien': 'N1', 'TenGoi': 'N2', 'commission_pct': 10},
                             {'MaNhanVien': 'N2', 'TenGoi': 'Trần Hoa', 'commission_pct': 20}]})
    sem = build_semantic('staff_codes', db, readme, tmp_path / 'sem')
    assert sem.status == 'ok'
    index = NameIndex.from_semantic(sem)
    assert index.resolve('staff', 'N1') == ['N1']
    assert index.resolve('staff', 'N2') == ['Trần Hoa']
    for code, revenue, commission in [('N1', 100, 10), ('N2', 200, 40)]:
        where = [dict(field='staff', value=code)]
        assert answer(sem, 'revenue', where=where)['answer'] == revenue
        assert answer(sem, 'commission', where=where)['answer'] == commission


def test_order_header_generic_name_is_not_retyped_as_staff():
    _, roles = resolve_source({
        'sales': [sale('O1', 'P', staff='N1')],
        'header': [{'MaHoaDon': 'O1', 'MaNhanVien': 'N1', 'TenGoi': 'Customer One'}],
    })
    assert roles['header']['MaNhanVien'] == 'staff'
    assert roles['header']['TenGoi'] == 'customer_name'
