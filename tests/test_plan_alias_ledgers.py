"""A supplied catalogue alias denotes one item across sales, imports, stock, and filters."""
import pytest

from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.semantic import build_semantic


def run(sem, measure, item='Cáp Type-C', **kwargs):
    plan = {'type':'number', 'measure':measure, 'where':[{'field':'item', 'value':item}],
            'period':{'kind':'until','date':'2026-06-30'} if measure.startswith('stock') else {'kind':'month','month':'2026-06'}, **kwargs}
    return evaluate(plan, sem, NameIndex.from_semantic(sem), '2026-06-30', None)


@pytest.fixture
def alias_sem(tiny_source, tmp_path):
    def make(coded=False, ambiguous=False, collision=False):
        sales = [{'Ngày':'01/06/2026', 'Hàng':'Cap C', 'SL':1, 'Giá':100, 'Thành tiền':100}]
        catalogue = [{'Ghi tắt':'Cap C, Cáp C', 'Tên hàng':'Cáp Type-C', 'Loại':'phụ kiện', 'Đơn vị cơ bản':'cái', 'Giá vốn':40}]
        stock = [{'Tên hàng':'Cap C', 'Tồn kho':12}]
        imports = [{'Mã phiếu nhập':'PN1', 'Ngày nhập':'02/06/2026', 'Tên hàng':'Cap C', 'SL nhập':2,
                    'ĐVT nhập':'hộp', 'Đơn giá nhập':400, 'Thành tiền':800}]
        readme = '# Shop\n\n## Quy ước\n- Dữ liệu có đến hết 30/06/2026.\n- Cap C: 1 hộp = 10 cái.\n'
        readme += """
## Cột trong `Stock.csv`
- **Tên hàng**: tên hàng
- **Mã hàng**: mã hàng
- **Tồn kho**: tồn kho (đơn vị cơ bản)
## Cột trong `NhapHang.csv`
- **Mã phiếu nhập**: mã phiếu nhập
- **Ngày nhập**: ngày nhập
- **Tên hàng**: tên hàng
- **Mã hàng**: mã hàng
- **SL nhập**: số lượng nhập
- **ĐVT nhập**: đơn vị nhập
- **Đơn giá nhập**: giá nhập một đơn vị (theo đơn vị nhập của dòng)
- **Thành tiền**: tiền nhập của cả dòng
## Cột trong `Catalog.csv`
- **Tên hàng**: tên hàng
- **Mã hàng**: mã hàng
- **Đơn vị cơ bản**: đơn vị cơ bản
- **Giá vốn**: giá vốn
"""
        if coded:
            # The supplied name aliases B, but each ledger explicitly identifies A: code wins.
            catalogue = [{'Mã hàng':'A','Tên hàng':'Cáp A','Đơn vị cơ bản':'cái','Giá vốn':40},
                         {'Mã hàng':'B','Tên hàng':'Cáp Type-C','Ghi tắt':'Cap C','Đơn vị cơ bản':'cái','Giá vốn':90}]
            readme = readme.replace('- Cap C: 1 hộp = 10 cái.\n', '')
            for rows in [sales, stock, imports]:
                rows[0]['Mã hàng'] = 'A'
            imports[0]['ĐVT nhập'] = 'cái'
        if collision:
            if coded:
                catalogue[0]['Ghi tắt'] = 'Cap C'
                catalogue[1].update({'Tên hàng':'Cap C','Ghi tắt':''})
            else:
                catalogue.append({'Tên hàng':'Cap C','Đơn vị cơ bản':'cái','Giá vốn':50})
        if ambiguous:
            if coded:
                catalogue[0]['Ghi tắt'] = 'Cap C'
            else:
                catalogue.append({'Tên hàng':'Cáp Lightning','Ghi tắt':'Cap C','Đơn vị cơ bản':'cái','Giá vốn':50})
        db = tiny_source('alias_ledgers', 'Sales.csv', sales, readme,
                         extra={'Catalog.csv':catalogue, 'Stock.csv':stock, 'NhapHang.csv':imports})
        sem = build_semantic('alias_ledgers', db, readme, tmp_path / ('coded' if coded else 'named'))
        if not (ambiguous or collision) or coded:
            assert sem.status == 'ok', sem.checks
        return sem
    return make


def test_named_aliases_share_keys_for_stock_imports_costs_and_conversions(alias_sem):
    sem = alias_sem()
    assert run(sem,'stock')['answer'] == 12
    assert run(sem,'stock_value')['answer'] == 480
    assert run(sem,'import_qty',args={'unit':'cái'})['answer'] == 20
    with sem.connect() as con:
        assert con.execute('SELECT DISTINCT ik FROM lines').fetchall() == [('cap type c',)]
        assert con.execute('SELECT DISTINCT ik FROM imports').fetchall() == [('cap type c',)]
        assert con.execute('SELECT ik FROM stock_now').fetchall() == [('cap type c',)]
        assert con.execute('SELECT ik FROM item_labels').fetchall() == [('cap type c',)]


def test_recorded_catalogue_alias_remains_a_valid_exact_filter(alias_sem):
    sem = alias_sem()
    assert run(sem,'stock',item='Cap C')['answer'] == 12
    assert run(sem,'revenue',item='Cáp C')['answer'] == 100


def test_explicit_item_code_takes_precedence_over_alias_name(alias_sem):
    sem = alias_sem(coded=True)
    assert run(sem,'stock',item='A')['answer'] == 12
    assert run(sem,'stock_value',item='A')['answer'] == 480
    assert run(sem,'import_qty',item='A',args={'unit':'cái'})['answer'] == 2
    with sem.connect() as con:
        assert con.execute('SELECT DISTINCT ik FROM lines').fetchall() == [('A',)]
        assert con.execute('SELECT DISTINCT ik FROM imports').fetchall() == [('A',)]
        assert con.execute('SELECT ik FROM stock_now').fetchall() == [('A',)]



def test_duplicate_alias_without_item_code_fails_closed(alias_sem):
    assert alias_sem(ambiguous=True).status == 'norm_fail'


def test_duplicate_alias_with_explicit_code_preserves_code_and_rejects_alias_filter(alias_sem):
    from src.plan.schema import PlanError
    sem = alias_sem(coded=True, ambiguous=True)
    assert run(sem,'stock',item='A')['answer'] == 12
    with pytest.raises(PlanError,match='ambiguous'):
        run(sem,'stock',item='Cap C')



def test_alias_cannot_silently_merge_a_distinct_canonical_catalogue_name(alias_sem):
    assert alias_sem(collision=True).status == 'norm_fail'


def test_alias_canonical_name_collision_preserves_explicit_codes(alias_sem):
    from src.plan.schema import PlanError

    sem = alias_sem(coded=True, collision=True)
    assert run(sem,'stock',item='A')['answer'] == 12
    assert run(sem,'import_qty',item='A',args={'unit':'cái'})['answer'] == 2
    with sem.connect() as con:
        assert con.execute('SELECT ik,label FROM item_labels ORDER BY ik').fetchall() == [('A','Cáp A'),('B','Cap C')]
        assert con.execute('SELECT ik,unit,factor FROM unit_factors ORDER BY ik,unit').fetchall() == [
            ('A','cai',1.0),('B','cai',1.0)]
    with pytest.raises(PlanError,match='ambiguous'):
        run(sem,'stock',item='Cap C')
