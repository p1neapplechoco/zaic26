"""Column-to-identity integration over synthetic source catalogs."""
import pytest

from src.plan.roles import column_roles
from src.plan.semantic import _build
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


def test_plain_staff_code_name_roster_binds_sales_and_lines():
    result, roles = resolve_source({
        'sales': [sale('O1', 'P', staff='N1'), sale('O2', 'P', staff='N2')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'},
                   {'MaNhanVien': 'N2', 'TenGoi': 'Trần Hoa'}],
    })
    assert roles['roster'] == {'MaNhanVien': 'staff_id', 'TenGoi': 'staff'}
    assert result['orders'].staff.tolist() == ['Nguyễn Bình', 'Trần Hoa']
    assert result['lines'].staff.tolist() == ['Nguyễn Bình', 'Trần Hoa']
    assert result['staff_aliases']['N1'] == ['Nguyễn Bình']


def test_colliding_staff_code_does_not_pick_one_roster_name():
    result, _ = resolve_source({
        'sales': [sale('O1', 'P', staff='N1')],
        'roster': [{'MaNhanVien': 'N1', 'TenGoi': 'Nguyễn Bình'},
                   {'MaNhanVien': 'N1', 'TenGoi': 'Trần Hoa'}],
    })
    assert result['orders'].staff.tolist() == ['N1']
    assert result['staff_aliases']['N1'] == ['Nguyễn Bình', 'Trần Hoa']


def test_order_header_generic_name_is_not_retyped_as_staff():
    _, roles = resolve_source({
        'sales': [sale('O1', 'P', staff='N1')],
        'header': [{'MaHoaDon': 'O1', 'MaNhanVien': 'N1', 'TenGoi': 'Customer One'}],
    })
    assert roles['header']['MaNhanVien'] == 'staff'
    assert roles['header']['TenGoi'] == 'customer_name'
