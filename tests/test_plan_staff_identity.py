"""Source contract cases independent of benchmark questions and labels."""
import pandas as pd
import pytest

from test_plan_attributes_debt import Source, sale
from test_plan_auxiliary import aux, answer
from src.plan.names import NameIndex
from src.plan.schema import PlanError
from src.plan.semantic import _build

CALLING = 'Sổ dùng tên gọi, danh sách nhân viên ghi họ tên đầy đủ.'
HONORIFIC = 'Tiền tố xưng hô A. hoặc a trước tên gọi là anh.'
FREE = 'Phiếu bảo hành miễn phí, tiền công và tiền phụ tùng bằng 0.'


def source(tables, conventions=()):
    src = Source(tables)
    roles = {t: {c: c for c in f} for t, f in src.tables.items()}
    return _build(src, dict(unit_conversions=[], columns=[], files=[],
                            conventions=[dict(text=x) for x in conventions]), roles)


def roster_sales(tmp_path, names, roster, conventions=()):
    tables = {'sales': [sale(f'O{i}', 'X', 100, staff=name, plate='59A-12345', warranty=False) for i, name in enumerate(names)], 'roster': roster}
    res = source(tables, conventions)
    sem = aux(tmp_path, tables, conventions)
    sem.profile['staff_aliases'] = res.get('staff_aliases', {})
    return res, sem


def test_declared_calling_names_share_roster_identity_money_and_rate_once(tmp_path):
    res, sem = roster_sales(tmp_path, ['An', 'A.An', 'a An', 'anh An', 'Đàm Lan An'],
                           [dict(staff='Đàm Lan An', commission_pct=10)], [CALLING])
    assert res['orders'].staff.tolist() == ['Đàm Lan An'] * 5
    assert res['lines'].staff.tolist() == ['Đàm Lan An'] * 5
    assert res['relations']['staff_rates'].to_dict('records') == [dict(staff='Đàm Lan An', commission_pct=10)]
    assert answer(sem, 'revenue', type='table', by='staff')['answer']['rows'] == [['Đàm Lan An', 500]]
    assert answer(sem, 'commission', type='table', by='staff')['answer']['rows'] == [['Đàm Lan An', 50]]
    index = NameIndex.from_semantic(sem)
    for spelling in ['An', 'A.An', 'a An', 'Đàm Lan An']:
        assert index.resolve('staff', spelling) == ['Đàm Lan An']


def test_recorded_aliases_need_no_calling_name_convention(tmp_path):
    res, sem = roster_sales(tmp_path, ['Mechanic 7', 'Đàm Lan An'],
                           [dict(staff='Đàm Lan An', staff_aliases='Mechanic 7; A.An', commission_pct=10)])
    assert res['orders'].staff.tolist() == ['Đàm Lan An', 'Đàm Lan An']
    assert NameIndex.from_semantic(sem).resolve('staff', 'A.An') == ['Đàm Lan An']


def test_undeclared_calling_and_honorific_rules_stay_separate(tmp_path):
    res, _ = roster_sales(tmp_path, ['An', 'A.An', 'Đàm Lan An'],
                          [dict(staff='Đàm Lan An', commission_pct=10)])
    assert res['orders'].staff.tolist() == ['An', 'A.An', 'Đàm Lan An']


def test_honorific_mapping_requires_observed_bare_calling_form(tmp_path):
    res, _ = roster_sales(tmp_path, ['A.An', 'a An'],
                          [dict(staff='Đàm Lan An', commission_pct=10)], [CALLING])
    assert res['orders'].staff.tolist() == ['A.An', 'a An']


def test_ambiguous_roster_alias_never_merges_distinct_people(tmp_path):
    res, sem = roster_sales(tmp_path, ['An', 'Đàm Lan An', 'Trần An'],
                           [dict(staff='Đàm Lan An', commission_pct=10), dict(staff='Trần An', commission_pct=10)], [CALLING])
    assert res['orders'].staff.tolist() == ['An', 'Đàm Lan An', 'Trần An']
    assert res['capabilities']['staff_rates']['status'] == 'error'
    with pytest.raises(PlanError, match='ambiguous'):
        NameIndex.from_semantic(sem).resolve('staff', 'An')


def test_colliding_recorded_alias_does_not_override_a_full_roster_name(tmp_path):
    res, sem = roster_sales(tmp_path, ['Trần An'],
                           [dict(staff='Đàm Lan An', staff_aliases='Trần An', commission_pct=10),
                            dict(staff='Trần An', commission_pct=20)])
    assert res['capabilities']['staff_rates']['status'] == 'error'
    with pytest.raises(PlanError, match='ambiguous'):
        NameIndex.from_semantic(sem).resolve('staff', 'Trần An')


def test_without_roster_staff_labels_are_preserved(tmp_path):
    res = source({'sales': [sale('O1', 'X', staff='A.An'), sale('O2', 'X', staff='An')]}, [CALLING, HONORIFIC])
    assert res['orders'].staff.tolist() == ['A.An', 'An']


def test_source_contract_free_warranty_infers_only_positive_unknown_tickets():
    rows = [dict(order_id=f'O{i}', ordered_at='2026-06-01', vehicle=f'Wave 59A-{12345+i}',
                 job='Thay nhớt', order_total=money, note=note)
            for i, (money, note) in enumerate([(100, ''), (0, ''), (0, 'bảo hành')])]
    res = source({'tickets': rows}, [FREE])
    warranty = res['relations']['repair_tickets'].warranty.tolist()
    assert warranty[0] == False
    assert pd.isna(warranty[1])
    assert warranty[2] == True
    assert res['capabilities']['repair_tickets.warranty']['status'] == 'error'


def test_positive_ticket_without_free_warranty_contract_remains_unknown():
    res = source({'tickets': [dict(order_id='O1', ordered_at='2026-06-01', vehicle='Wave 59A-12345',
                                   job='Thay nhớt', order_total=100)]})
    assert pd.isna(res['relations']['repair_tickets'].warranty.iloc[0])


@pytest.mark.parametrize('field', ['warranty', 'note'])
def test_explicit_paid_warranty_is_a_conflict(field):
    row = dict(order_id='O1', ordered_at='2026-06-01', vehicle='Wave 59A-12345', job='Thay nhớt', order_total=100)
    row[field] = True if field == 'warranty' else 'bảo hành'
    res = source({'tickets': [row]}, [FREE])
    assert res['capabilities']['repair_tickets']['status'] == 'error'
    assert res['capabilities']['repair_tickets']['reason'] == 'conflicting_values'


def test_delivery_plate_source_does_not_create_repair_ledger():
    res = source({'sales': [sale('O1', 'X')],
                  'delivery': [dict(order_id='O1', delivery_date='2026-06-02', delivery_batch='B1', plate='59A-12345', staff='Driver')]})
    assert res['capabilities']['repair_tickets']['status'] == 'absent'
    assert len(res['orders']) == len(res['lines']) == 1
    assert len(res['deliveries']) == 1


def test_labor_only_free_warranty_does_not_prove_free_ticket():
    res = source({'tickets': [dict(order_id='O1', ordered_at='2026-06-01', vehicle='Wave 59A-12345',
                                   job='Thay nhớt', order_total=100)]},
                 ['Bảo hành có tiền công bằng 0; phụ tùng vẫn tính tiền.'])
    assert pd.isna(res['relations']['repair_tickets'].warranty.iloc[0])


def test_roster_alone_cannot_supply_observed_bare_ledger_calling_form(tmp_path):
    res, _ = roster_sales(tmp_path, ['A.An'], [dict(staff='An', commission_pct=10)], [CALLING])
    assert res['orders'].staff.tolist() == ['A.An']


def test_unobserved_recorded_alias_collision_is_still_ambiguous(tmp_path):
    _, sem = roster_sales(tmp_path, ['Đàm Lan An'],
                          [dict(staff='Đàm Lan An', staff_aliases='Án', commission_pct=10),
                           dict(staff='Trần An', staff_aliases='An', commission_pct=20)])
    with pytest.raises(PlanError, match='ambiguous'):
        NameIndex.from_semantic(sem).resolve('staff', 'Án')


def test_recorded_free_warranty_note_contract_excludes_positive_ticket_money():
    convention = ('Sổ sửa xe chủ tiệm tự ghi trên Excel, mỗi tháng một sheet: mỗi dòng một lượt xe vào sửa (một phiếu), '
                  'không ghi mã phiếu, không ghi tên khách. Ô Làm gì ghi mọi việc của phiếu. Tiền là tổng cả phiếu, '
                  'không ghi tiền từng việc. File DanhSachTho.xlsx ghi họ tên, phần trăm hoa hồng các thợ; '
                  'sổ ghi thợ theo tên gọi. Phiếu ghi chú bảo hành, Tiền 0: xe quay lại bảo hành việc của một phiếu trước, '
                  'tiệm không thu tiền.')
    rows = [dict(order_id=f'O{i}', ordered_at='2026-06-01', vehicle=f'Wave 59A-{12345+i}',
                 job='Thay nhớt', order_total=money, note=note)
            for i, (money, note) in enumerate([(100, ''), (0, ''), (0, 'bảo hành')])]
    res = source({'tickets': rows}, [convention])
    warranty = res['relations']['repair_tickets'].warranty.tolist()
    assert warranty[0] == False
    assert pd.isna(warranty[1])
    assert warranty[2] == True


@pytest.mark.parametrize('convention', [
    'Không bảo hành miễn phí; mọi phiếu đều tính tiền.',
    'Bảo hành miễn phí tiền công; phụ tùng vẫn tính tiền.',
])
def test_negated_or_partial_free_contract_does_not_classify_paid_warranty(convention):
    res = source({'tickets': [dict(order_id='O1', ordered_at='2026-06-01', vehicle='Wave 59A-12345',
                                   job='Thay nhớt', order_total=100)]}, [convention])
    assert pd.isna(res['relations']['repair_tickets'].warranty.iloc[0])


def test_driver_plate_assignment_does_not_create_repair_ledger():
    res = source({'sales': [sale('O1', 'X')],
                  'truck_assignments': [dict(order_id='O1', plate='59A-12345', driver='Driver')]})
    assert res['capabilities']['repair_tickets']['status'] == 'absent'
    assert len(res['orders']) == len(res['lines']) == 1
