"""Fresh-process capsule checks using only hand-computed fictional inventory."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


HERE = Path(__file__).resolve().parent
PYTHON = Path('/home/pineapple/Desktop/projects/zaic26/.venv/bin/python')
PARENT = Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')


def load_builder():
    spec = importlib.util.spec_from_file_location('lot_candidate_builder', HERE / 'build_candidate.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def capsule(tmp_path_factory):
    target = tmp_path_factory.mktemp('lot-candidate') / 'source'
    result = subprocess.run([str(PYTHON), str(HERE / 'build_candidate.py'), '--output', str(target)],
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return target


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_capsule_records_exact_derivative_and_preserves_parent_manifest(capsule):
    original = json.loads((PARENT / 'research/v45-goal/source-freeze.json').read_text())
    parent_sources = {k: v for k, v in original.items() if k.startswith('src/')}
    actual = {str(p.relative_to(capsule)): checksum(p) for p in (capsule / 'src').rglob('*')
              if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    assert len(parent_sources) == 58 and len(actual) == 59
    assert set(actual) - set(parent_sources) == {'src/plan/lot_stock.py'}
    assert {k for k in parent_sources if actual[k] != parent_sources[k]} == {
        'src/plan/compiler.py', 'src/plan/semantic.py'}
    derivation = json.loads((capsule / 'DERIVATION.json').read_text())
    assert derivation['source_files'] == actual
    assert json.loads((capsule / 'source-freeze.json').read_text()) == actual
    assert checksum(capsule / 'research/v45-goal/source-freeze.json') == checksum(PARENT / 'research/v45-goal/source-freeze.json')
    assert derivation['configuration_sha256'] == checksum(capsule / 'research/v45-goal/candidate-config.json') == '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
    assert derivation['parent_semantic_version'] == 36 and derivation['semantic_version'] == 37
    assert not list(capsule.rglob('*.orig'))


def test_parent_source_extra_is_rejected_before_writing(tmp_path):
    parent = tmp_path / 'parent'
    shutil.copytree(PARENT / 'src', parent / 'src', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (parent / 'research').mkdir()
    shutil.copytree(PARENT / 'research/v45-goal', parent / 'research/v45-goal')
    (parent / 'src/extra.orig').write_text('foreign source')
    target = tmp_path / 'candidate'
    with pytest.raises(ValueError, match='parent source'):
        load_builder().build_candidate(target, parent=parent)
    assert not target.exists()


# The process creates every standard semantic table, profiles it freshly, and
# exercises the real compiler/engine; no imported production modules are reused.
INVENTORY = r'''
import datetime as dt
import inspect
import json
from pathlib import Path
import sys
import duckdb
from src.plan.semantic import SCHEMA, Semantic, make_profile
from src.plan.compiler import ExecError, Unanswerable, compile_value, run
from src.plan.engine import evaluate
from src.plan.names import NameIndex

mode = sys.argv[1]
path = Path('fictional.sem.duckdb')
con = duckdb.connect(str(path))
for table, columns in SCHEMA.items():
    con.execute('CREATE TABLE "' + table + '" (' + ','.join('"' + c + '" ' + t for c,t in columns) + ')')
con.execute("INSERT INTO lots VALUES ('old','A','R1','2031-01-01','2031-01-31',20,NULL), ('new','A','R2','2031-03-01','2032-01-01',12,NULL), ('other','B','R3','2031-02-01','2032-01-01',8,NULL)")
con.execute("INSERT INTO orders(order_id,d,status,counted,walk_in) VALUES ('sale','2031-02-10','returned',false,true), ('later','2031-03-20','completed',true,true), ('cancel','2031-03-21','cancelled',false,true)")
con.execute("INSERT INTO lines(order_id,d,status,counted,ik,item_name,qty,qty_base,service,i_base_unit,unit) VALUES ('sale','2031-02-10','returned',false,'A','Amber',9,9,false,'Piece','piece'), ('later','2031-03-20','completed',true,'A','Amber',2,2,false,'Piece','piece'), ('cancel','2031-03-21','cancelled',false,'A','Amber',99,99,false,'Piece','piece')")
con.execute("INSERT INTO lot_sales VALUES ('x','sale','old',9,3,NULL), ('y','later','new',2,0,NULL)")
con.execute("INSERT INTO item_labels VALUES ('A','Amber'), ('B','Blue')")
con.execute("INSERT INTO unit_factors VALUES ('A','piece',1), ('A','pack',4), ('A','case',12), ('B','piece',1)")
con.execute("INSERT INTO item_cost VALUES ('A',2),('B',3)")
caps = {
    'lots': dict(status='available', sources=[dict(table='receipts', source_id=['receipts.csv'], columns={r:r for r in ['import_id','lot_id','item_id','qty_base']})]),
    'lot_sales': dict(status='available', sources=[dict(table='allocations', source_id=['allocations.csv'], columns={r:r for r in ['order_id','lot_id','qty_base','returned_qty']})]),
}
contract = {'base_return_tables':['allocations']}
if mode in {'snapshot','ledger','invalid'}:
    con.execute("UPDATE lot_sales SET qty_base=10 WHERE allocation_key='x'")
if mode in {'snapshot','ledger'}:
    con.execute("INSERT INTO stock_now VALUES ('A',91),('B',7)")
    contract = {'missing_declared_sources': ['adjustments.csv']}
if mode == 'ledger':
    con.execute("INSERT INTO stock_ledger VALUES ('A','2031-03-31 10:00',55,1),('B','2031-03-31 10:00',1,2)")
if mode == 'dated':
    con.execute("UPDATE lot_sales SET returned_at='2031-03-15' WHERE allocation_key='x'")
if mode == 'missing': contract = {'missing_declared_sources': ['adjustments.csv']}
if mode == 'movement': contract = {'unrepresented_movements': ['disposal']}
if mode == 'absent': caps = {}
if mode.startswith('producer_'):
    from src.plan.lot_stock import derive_base_quantity_tables
    from src.plan.readme import parse_readme
    for cap in caps.values():
        columns = cap['sources'][0]['columns']
        columns.pop('qty_base')
        columns['qty'] = 'Số lượng'
    base = 'Số lượng (đơn vị cơ bản).'
    other = 'Số lượng theo đơn vị bán.'
    readme = '# Fictional inventory\n## Cột trong `receipts.csv`\n- **Số lượng**: ' + base + '\n'
    if mode != 'producer_foreign':
        readme += '## Cột trong `allocations.csv`\n- **Số lượng**: ' + (other if mode == 'producer_nonbase' else base) + '\n'
    if mode == 'producer_conflicting': readme += '- **Số lượng**: ' + other + '\n'
    if mode == 'producer_wrong_column': readme = readme.replace('**Số lượng**', '**Other quantity**')
    meta = {'tables':[{'name':name, 'source':name + '.csv', 'source_identities':[
        dict(identity=name+'.csv',declared=name+'.csv',extracted=name+'.csv',transform='identity')]}
        for name in ('receipts','allocations')]}
    contract = {'base_quantity_tables':derive_base_quantity_tables(parse_readme(readme),meta,caps),
                'base_return_tables':['allocations']}
end = dt.date(2031,3,31)
kwargs = {'capabilities':caps,'stock_unreadable':mode == 'unreadable'}
if 'source_contract' in inspect.signature(make_profile).parameters:
    kwargs['source_contract'] = contract
profile = make_profile(con, True, False, False, dt.date(2031,1,1), end, **kwargs)
con.close()
if len(sys.argv) > 2 and sys.argv[2] == 'profile':
    print(json.dumps(profile,default=str))
    sys.exit()
sem = Semantic(biz='fictional',path=path,status='ok',roles={},checks=[],data_min=dt.date(2031,1,1),data_end=end,
               coded_items=True,coded_customers=False,has_customers=False,no_items=False,profile=profile)
names = NameIndex.from_semantic(sem)
def query(measure='stock', where=None, top=end):
    try:
        q=compile_value(measure,{},where or [],(None,top),None,sem,names,end)
        return run(sem,q)[0][0]
    except Unanswerable:
        return 'unanswerable'
    except ExecError:
        return 'error'
out = {'status':profile['capabilities'].get('lot_stock',{}).get('status'), 'stock':query(), 'value':query('stock_value'),
       'history':query(top=dt.date(2031,2,28)), 'advertised':'stock' in profile['measures']}
if out['advertised']:
    item = [{'field':'item','value':'Amber'}]
    out['amber'] = query(where=item)
    for unit in ('pack','case'):
        out[unit] = evaluate({'type':'list','measure':'stock_big','where':item,'args':{'unit':unit}},sem,names,str(end),None)['answer']
print(json.dumps(out))
'''


def exercise(capsule, tmp_path, mode):
    env = {**os.environ, 'PYTHONPATH': str(capsule), 'PYTHONDONTWRITEBYTECODE': '1'}
    result = subprocess.run([str(PYTHON), '-c', INVENTORY, mode], cwd=tmp_path, env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_fresh_profile_and_compiler_use_recorded_lots_without_inventing_value(capsule, tmp_path):
    assert exercise(capsule, tmp_path, 'valid') == {
        'status':'available','stock':32.0,'value':'unanswerable','history':'error','advertised':True,
        'amber':24.0,'pack':[6,0],'case':[2,0]}


def test_dated_return_allows_historical_balance(capsule, tmp_path):
    out = exercise(capsule, tmp_path, 'dated')
    assert out['history'] == 19.0 and out['stock'] == 32.0


@pytest.mark.parametrize('mode', ['invalid','missing','movement','unreadable'])
def test_unknown_or_unusable_lot_balance_is_error_never_zero(capsule, tmp_path, mode):
    out = exercise(capsule, tmp_path, mode)
    assert out['stock'] == 'error' and out['advertised'] is False


def test_absent_lot_sources_remain_unanswerable(capsule, tmp_path):
    out = exercise(capsule, tmp_path, 'absent')
    assert out['status'] is None and out['stock'] == 'unanswerable'


def test_formal_base_quantity_contract_reaches_fresh_profile_and_compiler(capsule, tmp_path):
    out = exercise(capsule, tmp_path, 'producer_base')
    assert out['status'] == 'available' and out['stock'] == 32.0 and out['pack'] == [6,0]


@pytest.mark.parametrize('mode', ['producer_foreign','producer_nonbase','producer_conflicting','producer_wrong_column'])
def test_foreign_ambiguous_or_nonbase_quantity_declarations_cannot_authorize_balance(capsule, tmp_path, mode):
    out = exercise(capsule, tmp_path, mode)
    assert out['status'] == 'error' and out['stock'] == 'error' and not out['advertised']


@pytest.mark.parametrize('mode,stock,value,amber,pack,case', [
    ('snapshot',98.0,203.0,91.0,[22,3],[7,7]),
    ('ledger',56.0,113.0,55.0,[13,3],[4,7]),
])
def test_explicit_stock_keeps_original_authority_over_invalid_fallback(capsule, tmp_path, mode, stock, value, amber, pack, case):
    out = exercise(capsule, tmp_path, mode)
    assert out['status'] is None
    assert (out['stock'],out['value'],out['amber'],out['pack'],out['case']) == (stock,value,amber,pack,case)


@pytest.mark.parametrize('mode',['absent','snapshot','ledger'])
def test_unaffected_profiles_equal_parent_exactly(capsule, tmp_path, mode):
    profiles = []
    for name, source in [('parent',PARENT),('candidate',capsule)]:
        work = tmp_path/name
        work.mkdir()
        result = subprocess.run([str(PYTHON),'-c',INVENTORY,mode,'profile'],cwd=work,
            env={**os.environ,'PYTHONPATH':str(source),'PYTHONDONTWRITEBYTECODE':'1'},text=True,capture_output=True)
        assert result.returncode == 0, result.stderr
        profiles.append(json.loads(result.stdout))
    assert profiles[0] == profiles[1]


SOURCE_PIPELINE = r'''
import json
from pathlib import Path
import sys
import pandas as pd
from src.agent.data_layer import build_business_db
from src.plan.semantic import build_semantic
from src.plan.names import NameIndex
from src.plan.engine import evaluate
root = Path.cwd()
folder = root/'data/fictional'
folder.mkdir(parents=True)
tables = {
    'sales.csv':[dict(order_id='S',ordered_at='2031-03-20',item_id='A',item_name='Amber',qty=3,unit='piece',amount=30,status_raw='completed')],
    'catalog.csv':[dict(item_id='A',item_name='Amber',base_unit='piece',big_unit='pack',factor=4)],
    'receipts.csv':[dict(import_id='R',imported_at='2031-01-01',lot_id='L',item_id='A',qty=10,expiry='2032-01-01')],
    'allocations.csv':[dict(order_id='S',lot_id='L',qty=3,returned_qty=0)],
}
mode = sys.argv[1]
if mode.startswith('return_'):
    tables['sales.csv'][0].update(qty=5,unit='pack')
    tables['receipts.csv'][0]['qty'] = 40
    tables['allocations.csv'][0].update(qty=20,returned_qty=1)
readme = '# Fictional inventory\n'
for name, rows in tables.items():
    pd.DataFrame(rows).to_csv(folder/name,index=False)
    readme += '## Cột trong `' + name + '`\n' + ''.join(
        '- **' + column + '**: ' + (
            ('Số lượng bán theo đơn vị bán.' if mode.startswith('return_') and name == 'sales.csv' else 'Số lượng (đơn vị cơ bản).') if column == 'qty' else
            ('returned_qty' if mode == 'return_unknown' else 'Số lượng trả theo đơn vị bán (thùng).' if mode == 'return_nonbase' else 'Số lượng trả (đơn vị cơ bản).') if column == 'returned_qty' else column) + '\n'
        for column in rows[0])
if sys.argv[1] == 'missing':
    readme += '## Cột trong `adjustments.csv`\n- **item_id**: item_id\n- **stock**: stock\n'
readme += '## Quy ước\n- Dữ liệu có đến hết 31/03/2031.\n'
(folder/'README.md').write_text(readme)
(root/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2031-03-20,4,1,1,2031,false,\n')
db = build_business_db(folder,root/'cache',root/'calendar.csv')
sem = build_semantic('fictional',db,readme,root/'sem')
out = {'status':sem.profile['capabilities']['lot_stock']['status'],'advertised':'stock' in sem.profile['measures']}
if out['advertised']:
    names = NameIndex.from_semantic(sem)
    out['stock'] = evaluate({'type':'number','measure':'stock'},sem,names,'2031-03-31',None)['answer']
    out['pack'] = evaluate({'type':'list','measure':'stock_big','where':[{'field':'item','value':'Amber'}],'args':{'unit':'pack'}},sem,names,'2031-03-31',None)['answer']
print(json.dumps(out))
'''


@pytest.mark.parametrize('mode,expected', [
    ('valid',{'status':'available','advertised':True,'stock':7,'pack':[1,3]}),
    ('missing',{'status':'error','advertised':False}),
    ('return_base',{'status':'available','advertised':True,'stock':21,'pack':[5,1]}),
    ('return_unknown',{'status':'error','advertised':False}),
    ('return_nonbase',{'status':'error','advertised':False}),
])
def test_fresh_raw_source_pipeline_forwards_formal_contract_and_missing_sources(capsule, tmp_path, mode, expected):
    result = subprocess.run([str(PYTHON), '-c', SOURCE_PIPELINE, mode], cwd=tmp_path,
        env={**os.environ,'PYTHONPATH':str(capsule),'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == expected
