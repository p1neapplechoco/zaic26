"""Invented source worlds only; no receiving benchmark cases or answer labels."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

HERE=Path(__file__).resolve().parent
ORIGINAL=Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
POLICY=Path('/home/pineapple/Desktop/projects/zaic26/data/train/rulebook.md').read_text()
QUESTION='Tính tổng lãi gộp tháng 4/2032 là bao nhiêu tiền?'
BASE='''# Fictional store
## Cột trong `sales.csv`
- **Order**: mã đơn
- **Date**: ngày bán
- **Item**: tên hàng
- **Qty**: số lượng
- **Price**: đơn giá
- **Total**: thành tiền sau giảm
'''
ROWS=[dict(Order='fictional_order',Date='06/04/2032',Item='Invented tea',Qty=2,Price=7,Total=14)]


def load_builder():
    assert (HERE/'build_candidate.py').is_file(),'experimental source builder missing'
    spec=importlib.util.spec_from_file_location('sales_cost_candidate_builder',HERE/'build_candidate.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


@pytest.fixture(scope='session')
def candidate(tmp_path_factory):
    root=tmp_path_factory.mktemp('sales_cost_derived')/'source'
    builder=load_builder();result=builder.build_candidate(ORIGINAL,root)
    sys.dont_write_bytecode=True;sys.path.insert(0,str(root))
    import src.plan.source_facts as facts
    assert Path(facts.__file__).resolve().is_relative_to(root)
    assert 'sales_line_cost' in facts.FACTS
    return root,builder,result,facts


@pytest.fixture
def world(tmp_path,candidate):
    from src.agent.data_layer import build_business_db
    def make(readme=BASE,rows=None,extra=None,primary='sales.csv'):
        biz=tmp_path/f'fictional_{len(list(tmp_path.iterdir()))}';biz.mkdir()
        for name,data in {primary:ROWS if rows is None else rows,**(extra or {})}.items():
            pd.DataFrame(data).to_csv(biz/name,index=False)
        (biz/'README.md').write_text(readme)
        calendar=tmp_path/'calendar.csv';calendar.write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
        return build_business_db(biz,tmp_path/'cache',calendar)
    return make


def verify(candidate,db,readme=BASE,question=QUESTION,profile=None,policy=POLICY,source_dir=True):
    if source_dir is True:source_dir=db.parent.parent/db.stem
    return candidate[3].verify_source_fact(question,'sales_line_cost',db_path=db,readme_text=readme,
        profile={} if profile is None else profile,rulebook_text=policy,source_dir=source_dir)


def test_complete_closed_sales_sources_certify_global_missing_line_cost(candidate,world):
    db=world();cert=verify(candidate,db)
    assert cert['decision']=='absent' and cert['source_state']=='sales_line_cost_absent_from_closed_inventory'
    assert cert['question_evidence'] and any(e['source']=='approved_rulebook_dependency' for e in cert['source_evidence'])
    assert any(e['source']=='sales_source' for e in cert['source_evidence'])


@pytest.mark.parametrize('question',[
    'Lãi gộp tháng này bao nhiêu?', 'Lợi nhuận gộp là bao nhiêu tiền?',
    'Cho biết tổng lãi gộp của cửa hàng?', 'How much gross profit?'])
def test_narrow_positive_gross_profit_requests(candidate,question):
    assert 'sales_line_cost' in candidate[3].requested_source_facts(question)


@pytest.mark.parametrize('question',[
    'Doanh thu tháng này bao nhiêu?', 'Lãi ròng tháng này bao nhiêu?', 'Lợi nhuận bao nhiêu?',
    'Giá vốn bao nhiêu?', 'Giá trị hàng tồn kho bao nhiêu?', 'Không hỏi lãi gộp, tính doanh thu.',
    'Ghi chú nhắc lãi gộp; doanh thu bao nhiêu?', 'Mặt hàng "Lãi gộp" bán bao nhiêu tiền?',
    'Lãi gộp là gì?', 'Định nghĩa gross profit?', 'Tính doanh thu và lãi gộp?',
    'Doanh thu, không cần lãi gộp.', 'Giá bán của Lãi gộp là bao nhiêu?'])
def test_other_negated_incidental_or_quoted_requests_are_unbound(candidate,world,question):
    cert=verify(candidate,world(),question=question)
    assert cert['decision']=='unbound'


@pytest.mark.parametrize('column,value,description',[
    ('Cost',0,'giá vốn'),('Cost',3,'giá vốn'),('Cost',None,'giá vốn'),('Cost','   ','giá vốn'),
    ('Cost','broken','giá vốn'),('Cost','Infinity','giá vốn'),('Cost','NaN','giá vốn'),
    ('unit_cost',0,None),('_cost',0,None),('cost__unit',0,None),('cost.1',0,None),('Giá vốn_1',0,None),
    ('COGS',0,None),('saleUnitCost',0,None),('Profit',1,None),('Value',0,'giá vốn một đơn vị bán'),
    ('Acquisition',2,'giá nhập một đơn vị theo đơn vị nhập của dòng'),('Giá nhập',2,'đơn giá'),
    ('Profit',2,'thành tiền sau giảm'),('Margin',2,'thành tiền sau giảm'),('GIAVON',None,None),
])
def test_retained_cost_headers_block_absence_before_value_checks(candidate,world,column,value,description):
    readme=BASE+(f'- **{column}**: {description}\n' if description else '')
    cert=verify(candidate,world(readme,[{**ROWS[0],column:value}]),readme)
    assert cert['decision']!='absent'
    if column=='Cost' and value in (0,3):assert cert['decision']=='present'


def test_partially_recorded_cost_is_not_global_absence(candidate,world):
    readme=BASE+'- **Cost**: giá vốn\n';rows=[{**ROWS[0],'Cost':0},{**ROWS[0],'Order':'fictional_second','Cost':None}]
    assert verify(candidate,world(readme,rows),readme)['decision']=='present'


@pytest.mark.parametrize('change',['missing_db','stale_readme','declared_missing','source_error','metadata_conflict','row_count','extra_table','missing_table','missing_identity','missing_fingerprint'])
def test_incomplete_or_unreadable_coverage_is_unknown(candidate,world,change):
    readme=BASE;profile={};db=world()
    if change=='missing_db':db=db.with_name('absent.duckdb')
    elif change=='stale_readme':readme+='\nChanged policy.\n'
    elif change=='declared_missing':
        readme+='## Cột trong `missing.csv`\n- **Cost**: giá vốn\n';db=world(readme)
    elif change=='source_error':profile={'source_errors':[{'error':'unreadable source'}]}
    elif change=='metadata_conflict':profile={'metadata_conflicts':['conflicting sales contract']}
    else:
        meta=json.loads(db.with_suffix('.meta.json').read_text())
        if change=='row_count':meta['tables'][0]['rows']+=1
        elif change=='missing_identity':meta['tables'][0]['source_identities']=[]
        elif change=='missing_fingerprint':meta['fingerprint']=[f for f in meta['fingerprint'] if not isinstance(f,list) or f[0]!='sales.csv']
        elif change=='extra_table':
            import duckdb
            con=duckdb.connect(str(db));con.execute('CREATE TABLE untracked(x INTEGER)');con.close()
        elif change=='missing_table':
            import duckdb
            con=duckdb.connect(str(db));con.execute('DROP TABLE sales');con.close()
        db.with_suffix('.meta.json').write_text(json.dumps(meta))
    assert verify(candidate,db,readme,profile=profile)['decision']=='unknown'


def test_profile_absence_and_canonical_nulls_are_never_source_proof(candidate,world):
    db=world(BASE+'- **Cost**: giá vốn\n',[{**ROWS[0],'Cost':None}])
    assert verify(candidate,db,BASE+'- **Cost**: giá vốn\n',profile={'measures':[],'line_cost_nonnull':0})['decision']=='unknown'


@pytest.mark.parametrize('policy',[None,'No approved cost policy.'])
def test_missing_rulebook_dependency_is_unknown(candidate,world,policy):
    assert verify(candidate,world(),policy=policy)['decision']=='unknown'


def test_changed_rulebook_cannot_authorize_cost_absence(candidate,world):
    changed=POLICY.replace('Không tự tính lại giá vốn từ phiếu nhập hay từ lô','Tự tính lại giá vốn từ phiếu nhập hay từ lô')
    assert changed!=POLICY and verify(candidate,world(),policy=changed)['decision']=='unknown'


@pytest.mark.parametrize('change',['populated_note','unknown_number','mixed_description','missing_cost_column','same_header_other_source','side_cost_table'])
def test_unclassified_or_hidden_cost_sources_remain_unknown_or_present(candidate,world,change):
    readme=BASE;rows=deepcopy(ROWS);extra={}
    if change=='populated_note':readme+='- **Note**: ghi chú\n';rows[0]['Note']='unclassified content'
    elif change=='unknown_number':rows[0]['Mystery']=3
    elif change=='mixed_description':readme=readme.replace('**Item**: tên hàng','**Item**: tên hàng và giá vốn ghi chung')
    elif change=='missing_cost_column':readme+='- **Cost**: giá vốn\n'
    elif change=='same_header_other_source':
        readme+='## Cột trong `second.csv`\n- **Order**: mã đơn\n- **Item**: tên hàng\n- **Value**: giá vốn\n'
        extra['second.csv']=[dict(Order='fictional_order',Item='Invented tea',Value=0)]
    else:
        readme+='## Cột trong `costs.csv`\n- **Order**: mã đơn\n- **Item**: tên hàng\n- **Odd**: giá vốn\n'
        extra['costs.csv']=[dict(Order='fictional_order',Item='Invented tea',Odd=0)]
    assert verify(candidate,world(readme,rows,extra),readme)['decision']!='absent'


def test_all_unioned_identities_participate_in_cost_role_resolution(candidate,world):
    readme=BASE.replace('sales.csv','sales1.csv')+'- **Value**: đơn giá\n'
    readme+=BASE.replace('sales.csv','sales2.csv')+'- **Value**: giá vốn\n'
    rows=[{**ROWS[0],'Value':0}];db=world(readme,rows,{'sales2.csv':rows},primary='sales1.csv')
    meta=json.loads(db.with_suffix('.meta.json').read_text())
    assert any(len(t.get('source_identities',[]))>=2 for t in meta['tables'])
    assert verify(candidate,db,readme)['decision']=='unknown'


def test_complete_consistent_unioned_sources_can_prove_absence(candidate,world):
    readme=BASE.replace('sales.csv','sales1.csv')+BASE.replace('sales.csv','sales2.csv')
    db=world(readme,extra={'sales2.csv':[{**ROWS[0],'Order':'fictional_second'}]},primary='sales1.csv')
    assert verify(candidate,db,readme)['decision']=='absent'


def test_actual_duplicate_raw_cost_headers_remain_in_inventory(candidate,world):
    from src.agent.data_layer import build_business_db
    db=world();root=db.parent.parent;raw=root/db.stem
    readme=BASE+'- **Cost**: giá vốn\n'
    (raw/'README.md').write_text(readme)
    (raw/'sales.csv').write_text('Order,Date,Item,Qty,Price,Total,Cost,Cost\nfictional_order,06/04/2032,Invented tea,2,7,14,,0\n')
    db=build_business_db(raw,db.parent,root/'calendar.csv')
    cert=verify(candidate,db,readme)
    assert cert['decision']!='absent'
    inventory=[e for e in cert['source_evidence'] if e['source']=='raw_inventory']
    assert any(len([c for c in e['columns'] if c.lower().startswith('cost')])==2 for e in inventory)


def test_declared_sales_worksheet_missing_from_inventory_is_unknown(candidate,tmp_path):
    from src.agent.data_layer import build_business_db
    raw=tmp_path/'fictional_sheets';raw.mkdir()
    with pd.ExcelWriter(raw/'sales.xlsx') as writer:pd.DataFrame(ROWS).to_excel(writer,sheet_name='First',index=False)
    readme=BASE.replace('`sales.csv`','`sales.xlsx`, sheet `First`')+BASE.replace('`sales.csv`','`sales.xlsx`, sheet `Second`')
    (raw/'README.md').write_text(readme);calendar=tmp_path/'calendar.csv'
    calendar.write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
    db=build_business_db(raw,tmp_path/'cache',calendar)
    assert verify(candidate,db,readme)['decision']=='unknown'


@pytest.mark.parametrize('kind',['purchase','lot','catalogue'])
def test_proven_other_costs_cannot_replace_sale_line_cost(candidate,world,kind):
    if kind=='purchase':
        cols={'Import':'mã phiếu nhập','Item':'tên hàng','Cost':'giá nhập một đơn vị theo đơn vị nhập của dòng','Qty':'số lượng nhập'}
        data=dict(Import='fictional_import',Item='Invented tea',Cost=2,Qty=3)
    elif kind=='lot':
        cols={'Lot':'số lô','Item':'tên hàng','Cost':'giá vốn','Qty':'số lượng nhập'}
        data=dict(Lot='fictional_lot',Item='Invented tea',Cost=2,Qty=3)
    else:
        cols={'SKU':'mã hàng','Item':'tên hàng','Cost':'giá vốn'};data=dict(SKU='fictional_sku',Item='Invented tea',Cost=2)
    readme=BASE+'## Cột trong `other.csv`\n'+''.join(f'- **{c}**: {d}\n' for c,d in cols.items())
    cert=verify(candidate,world(readme,extra={'other.csv':[data]}),readme)
    assert cert['decision']=='absent'
    assert any(e['source']=='excluded_non_sale_cost' for e in cert['source_evidence'])


def test_no_identified_sales_source_is_not_absence(candidate,world):
    readme='## Cột trong `sales.csv`\n- **SKU**: mã hàng\n- **Name**: tên hàng\n'
    assert verify(candidate,world(readme,[dict(SKU='fictional_sku',Name='Invented tea')]),readme)['decision']=='unknown'


@pytest.mark.parametrize('kind',['line_key','item_key_only','lot_sale_scope','mixed_lot_receipt'])
def test_cost_side_sources_need_positive_non_sale_disposition(candidate,world,kind):
    cols={'SKU':'mã hàng','Cost':'giá vốn'};data=dict(SKU='fictional_sku',Cost=0)
    if kind=='line_key':cols.update(Name='tên hàng',Line='số thứ tự dòng trong đơn');data.update(Name='Invented tea',Line=1)
    elif kind in {'lot_sale_scope','mixed_lot_receipt'}:
        cols.update(Lot='số lô',Qty='số lượng' if kind=='lot_sale_scope' else 'số lượng nhập hoặc bán');data.update(Lot='fictional_lot',Qty=2)
    readme=BASE+'## Cột trong `side.csv`\n'+''.join(f'- **{c}**: {d}\n' for c,d in cols.items())
    assert verify(candidate,world(readme,extra={'side.csv':[data]}),readme)['decision']=='unknown'


@pytest.mark.parametrize('change',['missing_directory','changed_file','extra_file','omitted_header','invalid_encoding'])
def test_absence_requires_independent_raw_file_and_header_coverage(candidate,world,change):
    import hashlib,duckdb
    db=world();raw=db.parent.parent/db.stem
    if change=='missing_directory':
        assert verify(candidate,db,source_dir=None)['decision']=='unknown';return
    if change=='changed_file':(raw/'sales.csv').write_text('changed raw bytes')
    elif change=='extra_file':(raw/'unlisted.csv').write_text('Order,Cost\nfictional_order,3\n')
    elif change=='omitted_header':
        con=duckdb.connect(str(db));con.execute('ALTER TABLE sales DROP COLUMN "Price"');con.close()
    else:
        (raw/'sales.csv').write_bytes((raw/'sales.csv').read_bytes()+b'\xff')
        meta=json.loads(db.with_suffix('.meta.json').read_text())
        for entry in meta['fingerprint']:
            if isinstance(entry,list) and entry[0]=='sales.csv':entry[1:]=[(raw/'sales.csv').stat().st_size,hashlib.sha256((raw/'sales.csv').read_bytes()).hexdigest()]
        db.with_suffix('.meta.json').write_text(json.dumps(meta))
    assert verify(candidate,db)['decision']=='unknown'


def test_unlisted_hidden_cost_worksheet_omitted_by_producer_is_unknown(candidate,tmp_path):
    import duckdb
    from src.agent.data_layer import build_business_db
    raw=tmp_path/'fictional_omitted_sheet';raw.mkdir()
    with pd.ExcelWriter(raw/'sales.xlsx') as writer:
        pd.DataFrame(ROWS).to_excel(writer,sheet_name='Main',index=False)
        pd.DataFrame([{**ROWS[0],'Cost':3}]).to_excel(writer,sheet_name='HiddenCosts',index=False)
        writer.book['HiddenCosts'].sheet_state='hidden'
    readme=BASE.replace('sales.csv','sales.xlsx');(raw/'README.md').write_text(readme)
    calendar=tmp_path/'calendar.csv';calendar.write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
    db=build_business_db(raw,tmp_path/'cache',calendar);meta=json.loads(db.with_suffix('.meta.json').read_text())
    omitted=next(t for t in meta['tables'] if t.get('sheet')=='HiddenCosts')
    con=duckdb.connect(str(db));con.execute('DROP TABLE "'+omitted['name']+'"');con.close()
    meta['tables'].remove(omitted);db.with_suffix('.meta.json').write_text(json.dumps(meta))
    assert verify(candidate,db,readme)['decision']=='unknown'


def test_independent_coverage_accepts_consistent_monthly_worksheet_union(candidate,tmp_path):
    from src.agent.data_layer import build_business_db
    raw=tmp_path/'fictional_monthly';raw.mkdir()
    with pd.ExcelWriter(raw/'sales.xlsx') as writer:
        for sheet in ('T04-2032','T05-2032'):pd.DataFrame(ROWS).to_excel(writer,sheet_name=sheet,index=False)
    readme=BASE.replace('sales.csv','sales.xlsx');(raw/'README.md').write_text(readme)
    calendar=tmp_path/'calendar.csv';calendar.write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
    db=build_business_db(raw,tmp_path/'cache',calendar)
    assert verify(candidate,db,readme)['decision']=='absent'


@pytest.mark.parametrize('change',['cost_table_prefix','cost_table_suffix','formula_header'])
def test_independent_workbook_reader_cannot_discard_prefix_or_uncached_formula(candidate,tmp_path,change):
    from src.agent.data_layer import build_business_db
    from openpyxl import Workbook
    raw=tmp_path/'fictional_prefix';raw.mkdir();book=Workbook();sheet=book.active;sheet.title='Sales'
    if change=='cost_table_prefix':
        sheet.append(['Order','Item','Cost']);sheet.append(['fictional_order','Invented tea',3]);sheet.append([])
    sheet.append(list(ROWS[0]));sheet.append(list(ROWS[0].values()))
    if change=='cost_table_suffix':sheet.append(['Order','Item','Cost']);sheet.append(['fictional_order','Invented tea',3])
    if change=='formula_header':sheet.cell(1,7,'="Cost"');sheet.cell(2,7,'=3')
    book.save(raw/'sales.xlsx');readme=BASE.replace('sales.csv','sales.xlsx');(raw/'README.md').write_text(readme)
    calendar=tmp_path/'calendar.csv';calendar.write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
    db=build_business_db(raw,tmp_path/'cache',calendar)
    assert verify(candidate,db,readme)['decision']=='unknown'


@pytest.mark.parametrize('payload',['comment','defined_name','footer','external_hyperlink'])
def test_non_cell_workbook_payload_cannot_hide_recorded_cost(candidate,tmp_path,payload):
    from src.agent.data_layer import build_business_db
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.workbook.defined_name import DefinedName
    raw=tmp_path/'fictional_payload';raw.mkdir();book=Workbook();sheet=book.active;sheet.title='Sales'
    sheet.append(list(ROWS[0]));sheet.append(list(ROWS[0].values()))
    if payload=='comment':sheet['F2'].comment=Comment('Recorded sale-line cost: 3','Fictional source owner')
    elif payload=='defined_name':book.defined_names.add(DefinedName('recorded_cost',attr_text='3'))
    elif payload=='footer':sheet.oddFooter.center.text='Recorded sale-line cost: 3'
    else:sheet['F2'].hyperlink='https://invalid.example/recorded-cost/3'
    book.save(raw/'sales.xlsx');readme=BASE.replace('sales.csv','sales.xlsx');(raw/'README.md').write_text(readme)
    calendar=tmp_path/'calendar.csv';calendar.write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
    db=build_business_db(raw,tmp_path/'cache',calendar)
    assert verify(candidate,db,readme)['decision']=='unknown'


@pytest.mark.parametrize('prose',[
    'Đơn giá vốn ghi nhận của dòng bán fictional_order là 3.',
    '- **Giá vốn**: đọc ở ghi chú của từng dòng bán.',
    'Recorded sale-line cost of fictional_order is 3.',
    'Đơn giá-vốn ghi nhận của dòng bán fictional_order là 3.',
])
def test_unconsumed_cost_bearing_readme_prose_blocks_absence(candidate,world,prose):
    readme=BASE+'\n'+prose+'\n'
    db=world(readme)
    assert verify(candidate,db,readme)['decision']=='unknown'


@pytest.mark.parametrize('column,description,value',[
    ('Item','tên hàng','Invented tea (recorded unit cost: 3)'),
    ('Customer','tên khách','Invented person; COGS = 3'),
    ('Item','tên hàng','Invented tea; giá vốn một đơn vị: 3'),
])
def test_typed_string_data_cannot_hide_uninterpreted_cost_hints(candidate,world,column,description,value):
    readme=BASE+(f'- **{column}**: {description}\n' if column!='Item' else '')
    db=world(readme,[{**ROWS[0],column:value}])
    assert verify(candidate,db,readme)['decision']=='unknown'


def test_file_list_identity_does_not_consume_trailing_cost_prose(candidate,world):
    readme='## File\n- `sales.csv`: recorded unit cost: 3\n'+BASE
    assert verify(candidate,world(readme),readme)['decision']=='unknown'


def test_sale_related_cost_source_identity_remains_uninterpreted(candidate,world):
    side='## Cột trong `cost.csv`\n- **Order**: mã đơn\n- **Item**: tên hàng\n- **amount**: thành tiền\n'
    readme=BASE+side
    assert verify(candidate,world(readme,extra={'cost.csv':[dict(Order='fictional_order',Item='Invented tea',amount=3)]}),readme)['decision']=='unknown'


@pytest.mark.parametrize('payload',['metadata_tail','nested_sheet_data','value_outside_cell'])
def test_xml_unrepresented_cost_payload_is_not_ignored(candidate,tmp_path,payload):
    from src.agent.data_layer import build_business_db
    from openpyxl import Workbook
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile
    raw=tmp_path/'fictional_tail';raw.mkdir();book=Workbook();sheet=book.active;sheet.title='Sales'
    sheet.append(list(ROWS[0]));sheet.append(list(ROWS[0].values()));path=raw/'sales.xlsx';book.save(path)
    with ZipFile(path) as archive:members={name:archive.read(name) for name in archive.namelist()}
    if payload=='metadata_tail':
        tree=ET.fromstring(members['docProps/app.xml']);tree[0].tail='recorded unit cost: 3';members['docProps/app.xml']=ET.tostring(tree)
    else:
        name='xl/worksheets/sheet1.xml';tree=ET.fromstring(members[name])
        parent=next(e for e in tree if e.tag.rsplit('}',1)[-1]==('pageMargins' if payload=='value_outside_cell' else 'sheetData'))
        ET.SubElement(parent,'v' if payload=='value_outside_cell' else 'uninterpreted').text='recorded unit cost: 3';members[name]=ET.tostring(tree)
    with ZipFile(path,'w') as archive:
        for name,data in members.items():archive.writestr(name,data)
    readme=BASE.replace('sales.csv','sales.xlsx');(raw/'README.md').write_text(readme)
    calendar=tmp_path/'calendar.csv';calendar.write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
    db=build_business_db(raw,tmp_path/'cache',calendar)
    assert verify(candidate,db,readme)['decision']=='unknown'


@pytest.mark.parametrize('kind',['mixed_purchase','mixed_customer','customer_cost'])
def test_conflicting_sales_markers_cannot_be_excluded_as_other_sources(candidate,world,kind):
    if kind=='mixed_purchase':
        cols={'Import':'mã phiếu nhập','Item':'tên hàng','Date':'ngày bán','Qty':'số lượng','Price':'đơn giá','Cost':'giá vốn'}
        data=dict(Import='fictional_import',Item='Invented tea',Date='06/04/2032',Qty=2,Price=7,Cost=3)
    else:
        cols={'Customer':'mã khách','Name':'tên khách','Cost':'giá vốn'};data=dict(Customer='fictional_customer',Name='Invented person',Cost=3)
        if kind=='mixed_customer':cols.update(Date='ngày bán',Qty='số lượng',Total='thành tiền sau giảm');data.update(Date='06/04/2032',Qty=2,Total=14)
    readme=BASE+'## Cột trong `side.csv`\n'+''.join(f'- **{c}**: {d}\n' for c,d in cols.items())
    assert verify(candidate,world(readme,extra={'side.csv':[data]}),readme)['decision']=='unknown'


def test_literal_entity_named_gross_profit_does_not_become_required_fact(candidate,world):
    db=world(rows=[{**ROWS[0],'Item':'Lãi gộp'}])
    assert verify(candidate,db,question='Lãi gộp bao nhiêu tiền?')['decision']=='unbound'


def test_builder_changes_only_fact_helper_signature_and_two_pipeline_calls(candidate):
    root,builder,result,facts=candidate
    assert result['changed_files']==['src/plan/pipeline.py','src/plan/sales_cost_proof.py','src/plan/source_facts.py']
    assert result['cache_version']==8 and result['semantic_version']==36
    assert builder.sha(root/'src/plan/examples.jsonl')==builder.sha(ORIGINAL/'src/plan/examples.jsonl')
    assert builder.sha(root/'src/plan/semantic.py')==builder.sha(ORIGINAL/'src/plan/semantic.py')
    from src.plan.json_schema import build_decoder_json_schema
    schema=build_decoder_json_schema({'gross_profit'},set(),extended_tools=True,fields={'item'},profile={},source_fact_checks=True)
    assert 'sales_line_cost' in json.dumps(schema)


def test_real_pipeline_preflight_and_typed_unanswerable_preserve_prepared_bytes(candidate,world,tmp_path):
    from src.plan.semantic import build_semantic
    from src.plan.pipeline import PlanPipeline,PlanConfig
    from src.plan.examples import ExamplePool
    import src.plan.submit as submit
    db=world();meta=json.loads(db.with_suffix('.meta.json').read_text());business=meta['business_id']
    raw=db.parent.parent/business;split=tmp_path/'split';(split/'data').mkdir(parents=True)
    (split/'data'/business).symlink_to(raw,target_is_directory=True)
    (split/'rulebook.md').write_text(POLICY)
    (split/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
    semdir=tmp_path/'semantic';sem=build_semantic(business,db,BASE,semdir,llm=None)
    assert sem.status=='ok' and 'gross_profit' not in sem.profile['measures']
    protected={p:candidate[1].sha(p) for p in (db,db.with_suffix('.meta.json'),sem.path,semdir/(business+'.semantic.json'))}
    class Planner:
        calls=0
        def chat(self,*args,**kwargs):
            self.calls+=1
            text='{"type":"unanswerable","fact":"sales_line_cost"}'
            return dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=7,completion_tokens=6,reasoning_tokens=0,latency_s=.01)
    planner=Planner();pipe=PlanPipeline(split,{business:db},semdir,planner,ExamplePool([]))
    cfg=PlanConfig(**json.loads((candidate[0]/'research/v45-goal/candidate-config.json').read_text()))
    q=dict(id='invented_probe',business_id=business,question=QUESTION,as_of_date='2032-04-06')
    record=pipe.solve(q,cfg,{},cfg.n_samples,cfg.temperature)
    assert planner.calls==0 and record['status']=='source_verified' and record['prediction']=={'type':'unanswerable'} and not record['samples']
    assert record['source_fact_certificates'][0]['decision']=='absent'
    sample=pipe.run_sample(q,0,cfg,[],intent={'origin':'deterministic','fields':{}})
    assert planner.calls==1 and sample['status']=='answered' and sample['answer']['type']=='unanswerable'
    assert sample['source_fact_certificates'][0]['decision']=='absent'
    assert protected=={p:candidate[1].sha(p) for p in protected}
    assert submit.DATA_VERSION=='8:36'
