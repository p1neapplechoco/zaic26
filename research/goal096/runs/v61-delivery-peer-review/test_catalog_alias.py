"""Independent fictional catalog alias ownership; no DB, question or answer data."""
from pathlib import Path
import sys
import pytest
from src.plan import delivery_quantity
sys.path.insert(0,str(Path(__file__).resolve().parents[4]/'outputs/worktrees/v61-delivery-catalog-identity/tests'))
from test_plan_delivery_catalog_identity import build,capability

def declared_alias(source,readme,roles):
 roles['catalog']['alias_names']='alias_names'
 readme['columns'].append({'file':'catalog.csv','sheet':None,'column':'alias_names','description':'tên gọi khác của mặt hàng'})
def catalog(collapse=False):
 rows=[dict(item_id='C1',item_name='Aster',base_unit='kg',big_unit='bag',factor=2,alias_names='Birch')]
 if collapse:rows.append(dict(item_id='C2',item_name='Birch',base_unit='kg',big_unit='bag',factor=2,alias_names=None))
 return rows

def physical(code,name):return [dict(order_id='O1',delivery_batch='B1',delivery_date='2038-04-03',item_id=code,item_name=name,qty_base=2,base_unit='kg')]

def test_one_code_unique_alias_still_reaches_the_original_parent_key():
 assert 'v61-delivery-catalog-identity' in str(Path(delivery_quantity.__file__).resolve())
 result=build(catalog=catalog(),delivery=physical('C1','Birch'),alter=declared_alias)
 assert capability(result)['status']=='available'
 assert set(result['relations']['delivery_lines']['ik'])=={'aster'}

@pytest.mark.parametrize('physical_code',['C1','C2'])
def test_alias_collapsed_catalog_codes_are_not_a_proven_one_to_one_bridge(physical_code):
 result=build(catalog=catalog(True),delivery=physical(physical_code,'Birch'),alter=declared_alias)
 assert capability(result)['status']=='error'
