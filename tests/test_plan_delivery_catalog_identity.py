"""Fictional catalog joins: catalog codes need not be name-keyed sale keys."""
import json
import pytest

from src.plan import semantic
from src.plan.readme import parse_readme
from test_plan_delivered_qty import DESCRIPTIONS, Source


def build(*, coded=False, catalog=None, delivery=None, sales=None, alter=None):
    sales = sales or [dict(order_id='O1', ordered_at='2038-04-02', item_name='Aster',
                          qty=4, amount=12, **({'item_id':'C1'} if coded else {}))]
    catalog = catalog if catalog is not None else [dict(item_id='C1', item_name='Aster', base_unit='kg')]
    delivery = delivery or [dict(order_id='O1', delivery_batch='B1', delivery_date='2038-04-03',
                                item_name='Aster', qty_base=2, base_unit='kg')]
    source = Source(dict(sales=sales, delivery=delivery, catalog=catalog))
    roles = {t:{c:c for c in f if c in DESCRIPTIONS} for t,f in source.tables.items()}
    text = '# Fictional source\n## File\n' + ''.join('- `'+t+'.csv` (csv)\n' for t in roles)
    for table,columns in roles.items():
        text += '\n## Cột trong `'+table+'.csv`\n'
        text += ''.join('- **'+c+'**: '+DESCRIPTIONS[r]+'\n' for c,r in columns.items())
    text += '\n## Quy ước\n- Dữ liệu có đến hết 30/06/2038.\n'
    readme = parse_readme(text)
    if alter: alter(source, readme, roles)
    return semantic._build(source, readme, roles)


def capability(result):
    return result['capabilities']['delivery_lines']


def assert_available(result, key='aster'):
    assert capability(result)['status'] == 'available', capability(result)
    assert set(result['relations']['delivery_lines']['ik']) == {key}


def test_name_keyed_sales_join_declared_code_and_name_catalog():
    assert_available(build())


def test_name_keyed_catalog_identity_is_independent_of_code_spelling():
    assert_available(build(catalog=[dict(item_id='SKU-91',item_name='Aster',base_unit='kg')]))


def test_catalog_only_unsold_item_does_not_poison_other_delivery_units():
    catalog=[dict(item_id='C1',item_name='Aster',base_unit='kg'),
             dict(item_id='C2',item_name='Birch',base_unit='m')]
    assert_available(build(catalog=catalog))


def test_duplicate_agreeing_catalog_identity_is_not_ambiguity():
    row=dict(item_id='C1',item_name='Aster',base_unit='kg')
    assert_available(build(catalog=[row,row.copy()]))


def test_explicit_physical_code_can_join_declared_unique_name_keyed_catalog():
    delivery=[dict(order_id='O1',delivery_batch='B1',delivery_date='2038-04-03',
                   item_id='C1',item_name='Aster',qty_base=2,base_unit='kg')]
    assert_available(build(delivery=delivery))


def test_missing_physical_name_can_use_declared_unique_catalog_code():
    delivery=[dict(order_id='O1',delivery_batch='B1',delivery_date='2038-04-03',
                   item_id='C1',qty_base=2,base_unit='kg')]
    assert_available(build(delivery=delivery))


def test_coded_sales_keep_their_original_code_key():
    assert_available(build(coded=True), 'C1')


def test_missing_physical_code_in_coded_shop_uses_unique_name():
    assert_available(build(coded=True), 'C1')


def test_uncoded_catalog_without_codes_keeps_existing_behavior():
    assert_available(build(catalog=[dict(item_name='Aster',base_unit='kg')]))


@pytest.mark.parametrize('catalog', [
    [dict(item_id='C1',item_name='Aster',base_unit='kg'),dict(item_id='C1',item_name='Birch',base_unit='m')],
    [dict(item_id='C1',item_name='Aster',base_unit='kg'),dict(item_id='C2',item_name='Aster',base_unit='kg')],
    [dict(item_id='C1',base_unit='kg')],
])
def test_conflicting_or_missing_catalog_identity_withholds(catalog):
    assert capability(build(catalog=catalog))['status'] == 'error'


@pytest.mark.parametrize('code,name', [('C1','Birch'),('UNKNOWN','Aster')])
def test_physical_code_name_disagreement_or_undeclared_code_withholds(code,name):
    delivery=[dict(order_id='O1',delivery_batch='B1',delivery_date='2038-04-03',
                   item_id=code,item_name=name,qty_base=2,base_unit='kg')]
    assert capability(build(delivery=delivery))['status'] == 'error'


def test_unsold_catalog_item_cannot_be_attached_to_a_different_original_order():
    catalog=[dict(item_id='C1',item_name='Aster',base_unit='kg'),dict(item_id='C2',item_name='Birch',base_unit='kg')]
    delivery=[dict(order_id='O1',delivery_batch='B1',delivery_date='2038-04-03',
                   item_id='C2',item_name='Birch',qty_base=2,base_unit='kg')]
    assert capability(build(catalog=catalog,delivery=delivery))['status'] == 'error'


def test_same_name_in_two_coded_sales_is_still_ambiguous():
    sales=[dict(order_id='O1',ordered_at='2038-04-02',item_id=k,item_name='Aster',qty=4,amount=12)
           for k in ['C1','C2']]
    assert capability(build(coded=True,sales=sales,catalog=[]))['status'] == 'error'


def test_catalog_code_description_must_be_source_proven():
    def erase(source,readme,roles):
        for column in readme['columns']:
            if column['file']=='catalog.csv' and column['column']=='item_id': column['description']='opaque value'
    delivery=[dict(order_id='O1',delivery_batch='B1',delivery_date='2038-04-03',
                   item_id='C1',item_name='Aster',qty_base=2,base_unit='kg')]
    assert capability(build(alter=erase,delivery=delivery))['status'] == 'error'


@pytest.mark.parametrize('extra_code,physical_code', [(False,'C1'),(True,'C1'),(True,'C2')])
def test_declared_alias_cannot_merge_two_catalog_codes_into_one_sale_key(extra_code,physical_code):
    catalog=[dict(item_id='C1',item_name='Aster',base_unit='kg',
                  big_unit='bag',factor=2,aliases='Birch')]
    if extra_code:
        catalog.append(dict(item_id='C2',item_name='Birch',base_unit='kg',
                            big_unit='bag',factor=2,aliases=None))
    delivery=[dict(order_id='O1',delivery_batch='B1',delivery_date='2038-04-03',
                   item_id=physical_code,item_name='Birch',qty_base=2,base_unit='kg')]
    def declare_alias(source,readme,roles):
        roles['catalog']['aliases']='alias_names'
        readme['columns'].append(dict(file='catalog.csv',sheet=None,column='aliases',
                                     description='tên gọi khác của mặt hàng'))
    result=build(catalog=catalog,delivery=delivery,alter=declare_alias)
    if extra_code: assert capability(result)['status']=='error'
    else: assert_available(result)


@pytest.mark.parametrize('cached_version', [36,37,38])
def test_semantic_cache_rebuilds_older_versions_without_relabeling(tiny_source,tmp_path,monkeypatch,cached_version):
    assert semantic.SEM_VERSION == 38
    readme='''# Fictional cache source
## Cột trong `Sales.csv`
- **Order**: mã đơn
- **Date**: ngày bán
- **Item**: tên hàng
- **Qty**: số lượng
- **Amount**: thành tiền sau giảm
## Quy ước
- Dữ liệu có đến hết 30/06/2038.
'''
    db=tiny_source('cache_identity','Sales.csv',[
        dict(Order='O1',Date='2038-04-02',Item='Aster',Qty=4,Amount=12)],readme)
    out=tmp_path/'semantic'
    current=semantic.build_semantic('cache_identity',db,readme,out)
    record=out/'cache_identity.semantic.json'
    payload=json.loads(record.read_bytes());payload['version']=cached_version
    record.write_text(json.dumps(payload))
    class Rebuild(Exception): pass
    def stop_rebuild(*args,**kwargs): raise Rebuild
    monkeypatch.setattr(semantic,'_try_build',stop_rebuild)
    if cached_version < semantic.SEM_VERSION:
        with pytest.raises(Rebuild): semantic.build_semantic('cache_identity',db,readme,out)
    else:
        assert semantic.build_semantic('cache_identity',db,readme,out).path == current.path
