"""Four invented stock demonstrations, independently certified with the frozen V2 engine."""
import argparse
from copy import deepcopy
import csv
from datetime import date, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LOT = HERE.parent / 'v45-lot-stock-20261115'
FROZEN = Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
BASE = FROZEN / 'src/plan/examples.jsonl'
BASE_SHA = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
V2_SHA = '50a8df66ea5931ca21f6709aed5a0c6f82461fe78495bba451a67884b16a21fe'
POLICY = Path('/home/pineapple/Desktop/projects/zaic26/data/train/rulebook.md')
FIELDS = ('business_id', 'question', 'as_of_date', 'plan')


def read(path):
    return json.loads(Path(path).read_text())


def encoded(value):
    if isinstance(value, float) and value.is_integer(): value = int(value)
    if isinstance(value, dict): value = {k: json.loads(encoded(v)) for k,v in value.items()}
    if isinstance(value, list): value = [json.loads(encoded(v)) for v in value]
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    Path(path).write_bytes(encoded(value) + b'\n')


def tree(path):
    return {p.relative_to(path).as_posix(): sha(p) for p in sorted(Path(path).rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}


def load(name):
    spec = importlib.util.spec_from_file_location('stock_teacher_' + name, LOT / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def worlds():
    specs = [
        ('base_2037', 'Nước lá Nếp Sao', 'chai', '2037-04-30', '2037-04-30', [(19,'2037-04-02'),(34,'2037-04-20')],
         [(7,0,'2037-04-05',None,0),(9,2,'2037-04-25',None,1)], [('thùng',12)],
         'Chốt sổ ngày 30/04/2037, Nước lá Nếp Sao còn bao nhiêu chai?', 'stock', {'base_unit':'chai'}, '2037-04-19'),
        ('cases_2041', 'Nước gạo Trăng Mầm', 'chai', '2041-09-30', '2041-09-30', [(58,'2041-09-02'),(31,'2041-09-20')],
         [(17,0,'2041-09-05',None,0),(14,5,'2041-09-24',None,0)], [('lốc',6),('thùng',24)],
         'Quy phần còn lại của Nước gạo Trăng Mầm sang thùng nguyên và chai rời ở ngày 30/09/2041.', 'stock_big', {'unit':'thùng'}, '2041-09-19'),
        ('largest_2043', 'Trà hạt Sương Cỏ', 'lon', '2043-02-28', '2043-02-28', [(70,'2043-02-01')],
         [(7,0,'2043-02-05',None,0),(3,0,'2043-02-25',None,0)], [('lốc',5),('kiện',20)],
         'Trà hạt Sương Cỏ còn bao nhiêu đơn vị lớn nguyên và lon dư vào cuối 28/02/2043? Dùng đơn vị lớn nhất trong danh mục quy đổi.', 'stock_big', {}, '2043-02-20'),
        ('cutoff_2047', 'Nước quả Mây Đồng', 'chai', '2047-06-30', '2047-06-20', [(67,'2047-06-01'),(30,'2047-06-25')],
         [(22,3,'2047-06-05','2047-06-24',0),(17,4,'2047-06-10','2047-06-15',0),(10,0,'2047-06-27',None,1)], [('lốc',6),('thùng',24)],
         'Tại mốc 20/06/2047, chia Nước quả Mây Đồng thành lốc đầy và chai rời; chưa tính phát sinh sau mốc.', 'stock_big', {'unit':'lốc'}, '2047-06-30'),
    ]
    result = []
    for key, name, unit, end, top, receipts, sales, factors, question, measure, args, wrong_date in specs:
        plan = dict(type='number' if measure == 'stock' else 'list', measure=measure,
                    where=[dict(field='item',value=name)], period=dict(kind='until',date=top))
        if args: plan['args'] = args
        tables = {'Products.csv':[dict(item_id=i,item_name=n,base_unit=unit) for i,n in [('A',name),('B','Hàng phụ '+key)]],
            'Conversions.csv':[dict(item_id=i,big_unit=u,factor=f,base_unit=unit) for i in ('A','B') for u,f in factors],
            'Imports.csv':[], 'Lots.csv':[], 'Sales.csv':[], 'Allocations.csv':[]}
        for i,(qty,day) in enumerate(receipts):
            tables['Imports.csv'].append(dict(import_id='R'+str(i),imported_at=day))
            tables['Lots.csv'].append(dict(import_id='R'+str(i),item_id='A',lot_id='L'+str(i),expiry='2037-04-10' if key=='base_2037' and i==0 else '2099-12-31',qty=qty))
        tables['Imports.csv'].append(dict(import_id='RD',imported_at=receipts[0][1]))
        tables['Lots.csv'].append(dict(import_id='RD',item_id='B',lot_id='LD',expiry='2099-12-31',qty=11))
        for i,(qty,returned,day,returned_at,lot) in enumerate(sales):
            tables['Sales.csv'].append(dict(order_id='S'+str(i),ordered_at=day,item_id='A',item_name=name,qty=qty,unit=unit,amount=qty*13,status_raw='returned' if returned else 'completed'))
            tables['Allocations.csv'].append(dict(order_id='S'+str(i),lot_id='L'+str(lot),qty=qty,returned_qty=returned,**({'returned_at':returned_at or ''} if key=='cutoff_2047' else {})))
        tables['Sales.csv'].append(dict(order_id='CANCEL',ordered_at=sales[0][2],item_id='A',item_name=name,qty=100,unit=unit,amount=1300,status_raw='cancelled'))
        first, second = deepcopy(plan), deepcopy(plan)
        first['period']['date'] = wrong_date
        if measure == 'stock':
            first=dict(type='list',measure='stock_big',args={'unit':'thùng'},where=deepcopy(plan['where']),period=deepcopy(plan['period']))
            second.pop('where')
        elif key=='cases_2041':
            first.update(type='number',measure='stock',args={'base_unit':unit},period=deepcopy(plan['period']))
            second['args']={'unit':'lốc'}
        else: second['args'] = {'unit':'thùng' if key=='cutoff_2047' else 'lốc'}
        result.append(dict(id='fictional_stock_'+key,business_id='fictional_stock_'+key,question=question,as_of_date=end,
            plan=plan,mutants=[first,second],tables=tables,
            request=dict(measure=measure,output=plan['type'],item=name,cutoff=top,args=args,
                         forbidden_args=['per_day','sold_before'],remainder_unit=unit)))
    return result


def reference(world, plan):
    """Independent integer accounting over authored raw rows; no semantic helpers or SQL."""
    tables, top = world['tables'], min(plan['period']['date'], world['as_of_date'])
    items = {p['item_id'] for p in tables['Products.csv']}
    if plan.get('where'):
        name = plan['where'][0]['value']
        items = {p['item_id'] for p in tables['Products.csv'] if p['item_name'] == name}
    dates = {r['import_id']:r['imported_at'] for r in tables['Imports.csv']}
    orders = {r['order_id']:r for r in tables['Sales.csv']}
    total, lots, allocations = 0, [], []
    for lot in tables['Lots.csv']:
        if lot['item_id'] not in items or dates[lot['import_id']] > top: continue
        remaining = lot['qty']
        lots.append(lot['lot_id'])
        for a in tables['Allocations.csv']:
            order = orders[a['order_id']]
            if a['lot_id'] != lot['lot_id'] or order['status_raw']=='cancelled' or order['ordered_at'] > top: continue
            returned_at = a.get('returned_at')
            returned = a['returned_qty'] if (returned_at and returned_at <= top or not returned_at and top == world['as_of_date']) else 0
            remaining -= a['qty'] - returned
            allocations.append(a['order_id']+'|'+a['lot_id'])
        assert remaining >= 0
        total += remaining
    answer = total
    if plan['measure'] == 'stock_big':
        factors = [r['factor'] for r in tables['Conversions.csv'] if r['item_id'] in items
                   and (not plan.get('args',{}).get('unit') or r['big_unit']==plan['args']['unit'])]
        assert len(items)==1 and factors
        answer = list(divmod(total,max(factors)))
    return dict(type=plan['type'],answer=answer), dict(receipt_lot_witnesses=lots,allocation_witnesses=allocations)


DESCRIPTIONS = {'item_id':'Mã hàng','item_name':'Tên hàng','base_unit':'Đơn vị cơ bản','big_unit':'Đơn vị lớn',
    'factor':'Số đơn vị cơ bản trong một đơn vị lớn','import_id':'Mã phiếu nhập','imported_at':'Ngày nhập',
    'lot_id':'Mã lô','expiry':'Hạn sử dụng','qty':'Số lượng (đơn vị cơ bản)', 'order_id':'Mã đơn hàng',
    'ordered_at':'Ngày bán','unit':'Đơn vị của dòng','amount':'Thành tiền dòng hàng','status_raw':'Trạng thái đơn hàng',
    'returned_qty':'Số lượng khách trả lại (đơn vị cơ bản)','returned_at':'Ngày khách trả lại'}


def write_split(split, authored):
    split.mkdir(parents=True)
    (split/'rulebook.md').write_bytes(POLICY.read_bytes())
    days=set()
    for world in authored:
        start=date.fromisoformat(min(r['imported_at'] for r in world['tables']['Imports.csv']))
        end=date.fromisoformat(world['as_of_date'])
        days.update(start+timedelta(days=i) for i in range((end-start).days+1))
    with (split/'calendar.csv').open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=['date','weekday','holiday'])
        writer.writeheader(); writer.writerows(dict(date=str(d),weekday=d.isoweekday(),holiday='') for d in sorted(days))
    questions = []
    for world in authored:
        folder = split/'data'/world['business_id']
        folder.mkdir(parents=True)
        text = '# Cửa hàng hư cấu dùng để kiểm chứng sổ lô\n\n## File\n'
        text += ''.join('- `'+name+'`\n' for name in sorted(world['tables']))
        for name, records in sorted(world['tables'].items()):
            with (folder/name).open('w',newline='') as stream:
                writer = csv.DictWriter(stream,fieldnames=sorted(records[0]))
                writer.writeheader(); writer.writerows(records)
            text += '\n## Cột trong `'+name+'`\n'+''.join('- **'+c+'**: '+DESCRIPTIONS[c]+'\n' for c in sorted(records[0]))
        text += '\n## Quy ước\n- Dữ liệu có đến hết '+date.fromisoformat(world['as_of_date']).strftime('%d/%m/%Y')+'.\n'
        text += '- Mỗi dòng nhập là một lô, mã lô không trùng. Mỗi lô bắt đầu từ phiếu nhập đã ghi. Hàng khách trả về lại lô đã bán.\n'
        text += '- Đây là toàn bộ danh mục, lô nhập và phân bổ bán được ghi trong sổ; không khai báo điều chỉnh, tiêu hủy hoặc số dư mở sổ ngoài các lô này.\n'
        text += '- Các số lượng nhập, bán phân bổ và trả hàng đều theo đơn vị cơ bản. Đơn hủy không lấy hàng từ lô.\n'
        (folder/'README.md').write_text(text)
        questions.append({k:world[k] for k in ('id','business_id','question','as_of_date')})
    (split/'questions.jsonl').write_bytes(b''.join(encoded(q)+b'\n' for q in questions))


def request_matches(world, plan):
    request=world['request']
    return (plan.get('measure')==request['measure'] and plan.get('type')==request['output']
        and plan.get('where')==[dict(field='item',value=request['item'])]
        and plan.get('period')==dict(kind='until',date=request['cutoff'])
        and (plan.get('args') or {})==request['args'] and 'items' not in plan)


def certify(authored, source, work):
    sys.dont_write_bytecode = True
    sys.path.insert(0,str(source))
    from jsonschema import Draft202012Validator
    from src.plan.submit import prepare
    from src.plan.semantic import load_semantic
    from src.plan.names import NameIndex
    from src.plan.schema import validate
    from src.plan.json_schema import validate_surface,build_plan_json_schema,build_decoder_json_schema
    from src.plan.engine import evaluate
    from src.plan.compiler import ExecError
    policy = POLICY.read_bytes()
    cases, baseline = [], {}
    for variant in ('base','receipt_plus_one','cancelled_and_expiry','reverse_rows','future_movements'):
        changed = deepcopy(authored)
        if variant=='future_movements': changed=[w for w in changed if w['request']['cutoff'] < w['as_of_date']]
        for world in changed:
            assert request_matches(world,world['plan']), 'authored plan violates its reviewed request contract'
            if variant=='receipt_plus_one': world['tables']['Lots.csv'][0]['qty'] += 1
            if variant=='cancelled_and_expiry':
                next(r for r in world['tables']['Sales.csv'] if r['order_id']=='CANCEL')['qty'] += 777
                for row in world['tables']['Lots.csv']: row['expiry']='2098-12-31'
            if variant=='reverse_rows':
                for rows in world['tables'].values(): rows.reverse()
            if variant=='future_movements':
                dates={r['import_id']:r['imported_at'] for r in world['tables']['Imports.csv']}
                next(r for r in world['tables']['Lots.csv'] if dates[r['import_id']]>world['request']['cutoff'])['qty'] += 13
                next(r for r in world['tables']['Allocations.csv'] if r.get('returned_at','')>world['request']['cutoff'])['returned_qty'] += 1
        split = work/variant/'split'
        write_split(split,changed)
        dbs, errors = prepare(split,[w['business_id'] for w in changed],work/variant/'native',llm=None)
        assert not errors and len(dbs)==len(changed), errors
        for world in changed:
            sem = load_semantic(work/variant/'native/sem',world['business_id'])
            names = NameIndex.from_semantic(sem)
            capability = sem.profile.get('capabilities',{}).get('lot_stock',{})
            assert sem.status=='ok' and capability.get('status')=='available', capability
            assert str(sem.data_end)==world['as_of_date']
            assert not sem.profile.get('source_errors') and not sem.profile.get('unmatched_declared_sources')
            assert not any(c['violations'] for c in capability['checks'])
            def execute(plan):
                validate(plan)
                for extended in (False,True):
                    validate_surface(plan,extended,profile=sem.profile)
                    for make in (build_plan_json_schema,build_decoder_json_schema):
                        assert Draft202012Validator(make({'stock','stock_big'},set(),extended_tools=extended,profile=sem.profile)).is_valid(plan)
                return evaluate(plan,sem,names,world['as_of_date'],None)
            expected, witnesses = reference(world,world['plan'])
            actual = execute(world['plan'])
            assert actual==expected, world['id']
            if variant=='base':
                baseline[world['id']] = actual
                mutations=[]
                for plan in world['mutants']:
                    assert not request_matches(world,plan)
                    wrong=execute(plan)
                    assert wrong!=actual and wrong['type'] not in ('unanswerable','unsupported')
                    mutations.append(dict(plan_sha256=digest(plan),execution_sha256=digest(wrong),executable=True,differs=True))
                assert len({m['plan_sha256'] for m in mutations})==2
                nested_rejected=False
                if world['plan']['measure']=='stock_big':
                    try: execute({'type':'list','items':[deepcopy(world['plan'])]})
                    except (ValueError,TypeError,ExecError): nested_rejected=True
                    assert nested_rejected, 'nested stock_big must not become a flat list answer'
                cases.append(dict(id=world['id'],capability_status=capability['status'],reference_matches=True,
                    plan_sha256=digest(world['plan']),request_sha256=digest({k:world[k] for k in ('question','as_of_date','request')}),
                    profile_sha256=digest(sem.profile),source_bundle_sha256=digest(tree(split/'data'/world['business_id'])),
                    reference_sha256=digest(expected),execution_sha256=digest(actual),mutants=mutations,
                    nested_list_rejected=nested_rejected,perturbations=[],**witnesses))
            else:
                relation='same' if actual==baseline[world['id']] else 'changed'
                assert relation==('changed' if variant=='receipt_plus_one' else 'same')
                next(c for c in cases if c['id']==world['id'])['perturbations'].append(dict(variant=variant,
                    relation=relation,reference_matches=True,source_bundle_sha256=digest(tree(split/'data'/world['business_id'])),execution_sha256=digest(actual)))
        assert POLICY.read_bytes()==policy
    imports = {n:str(Path(m.__file__).resolve()) for n,m in sys.modules.items()
               if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None)}
    assert all(Path(p).is_relative_to(source.resolve()) for p in imports.values())
    return dict(certified_count=len(cases),model_calls=0,source_freeze_sha256=sha(source/'source-freeze.json'),
        source_file_count=59,source_files=tree(source/'src'),base_input_sha256=tree(work/'base/split'),imported_source_paths=imports,cases=cases)


def verify(output, base_examples=None, source=None):
    """Verify the complete small artifact closure before using the external pool."""
    output=Path(output)
    manifest,certificate=read(output/'manifest.json'),read(output/'certification.json')
    actual=tree(output); actual.pop('manifest.json',None)
    assert not any(p.is_symlink() for p in output.rglob('*'))
    assert actual==manifest['files_sha256'], 'teacher artifact closure changed'
    combined=(output/'examples.jsonl').read_bytes()
    base=b''.join(combined.splitlines(keepends=True)[:238])
    assert hashlib.sha256(base).hexdigest()==manifest['base_sha256']==BASE_SHA
    if base_examples is not None: assert Path(base_examples).read_bytes()==base
    assert combined.startswith(base) and len(combined.splitlines())==manifest['row_count']==242
    added=[json.loads(line) for line in combined[len(base):].splitlines()]
    assert len(added)==manifest['new_count']==4 and manifest['n_examples']==2
    assert all(set(r)==set(FIELDS) and r['business_id'].startswith('fictional_stock_') for r in added)
    assert len({r['business_id'] for r in added})==4 and sha(output/'examples.jsonl')==manifest['new_pool_sha256']
    assert certificate['native_process_exit']==0 and certificate['certified_count']==4
    assert certificate['source_freeze_sha256']==manifest['source_freeze_sha256']==V2_SHA
    assert certificate['input_sha256']==certificate['base_input_sha256']==tree(output/'split')
    cases={c['id']:c for c in certificate['cases']}
    annotations=read(output/'annotations.json')
    assert len(annotations)==len(cases)==4
    for row,annotation in zip(added,annotations):
        assert row=={k:annotation[k] for k in FIELDS}
        case=cases[annotation['id']]
        assert case['plan_sha256']==digest(row['plan']) and case['request_sha256']==digest({k:annotation[k] for k in ('question','as_of_date','request')})
        assert case['source_bundle_sha256']==digest(tree(output/'split/data'/row['business_id']))
        assert case['capability_status']=='available' and case['reference_matches'] and case['reference_sha256']==case['execution_sha256']
        assert len(case['mutants'])==2 and len({m['plan_sha256'] for m in case['mutants']})==2 and all(m['executable'] and m['differs'] for m in case['mutants'])
        expected={'receipt_plus_one':'changed','cancelled_and_expiry':'same','reverse_rows':'same'}
        if annotation['request']['cutoff']<annotation['as_of_date']: expected['future_movements']='same'
        assert {p['variant']:p['relation'] for p in case['perturbations']}==expected
    assert sum(c['nested_list_rejected'] for c in cases.values())==3
    if source is not None:
        assert sha(Path(source)/'source-freeze.json')==V2_SHA and tree(Path(source)/'src')==certificate['source_files']
    return manifest


def build(output):
    output=Path(output).resolve()
    assert not output.exists(), 'output must be fresh'
    assert sha(BASE)==BASE_SHA and BASE.read_bytes().endswith(b'\n')
    base = [json.loads(line) for line in BASE.read_bytes().splitlines()]
    assert len(base)==238 and all(set(r)==set(FIELDS) for r in base)
    authored=worlds()
    real_ids={r['business_id'] for r in base}
    for ids in read(FROZEN/'src/plan/splits.json').values():
        if isinstance(ids,list): real_ids.update(v for v in ids if isinstance(v,str))
    assert len({w['business_id'] for w in authored})==4 and all(w['business_id'].startswith('fictional_stock_')
        and w['business_id'] not in real_ids for w in authored)
    pins={str(p):sha(p) for p in (BASE,POLICY,Path(__file__),LOT/'build_candidate.py',LOT/'stock_arg_contract.py')}
    output.mkdir(parents=True)
    write_split(output/'split',authored)
    write(output/'annotations.json', [{k:w[k] for k in ('id','business_id','question','as_of_date','plan','request')} for w in authored])
    with tempfile.TemporaryDirectory(prefix='stock-teacher-native-') as temporary:
        work=Path(temporary)
        source=work/'source'
        load('build_candidate').build_candidate(source)
        load('stock_arg_contract').apply_stock_arg_contract(source)
        assert sha(source/'source-freeze.json')==V2_SHA
        payload=work/'worlds.json'; result=work/'certificate.json'
        write(payload,authored)
        process=subprocess.run([sys.executable,'-I',str(Path(__file__).resolve()),'--certify',str(source),str(payload),str(work/'native'),str(result)],
            capture_output=True,text=True,timeout=240)
        if process.returncode: raise RuntimeError('native stock certification failed: '+process.stderr[-5000:])
        certificate=read(result)
        assert certificate['certified_count']==4 and certificate['source_freeze_sha256']==V2_SHA
        assert certificate['base_input_sha256']==tree(output/'split')
        certificate.update(native_process_exit=process.returncode,input_sha256=tree(output/'split'),
                           origin='independently_authored_fictional_recorded_lot_inventory',real_business_ids_excluded=sorted(real_ids))
    assert pins=={p:sha(p) for p in pins}
    write(output/'certification.json',certificate)
    teachers=[{k:w[k] for k in FIELDS} for w in authored]
    lines=b''.join(encoded(t)+b'\n' for t in teachers)
    (output/'examples.synthetic.jsonl').write_bytes(lines)
    (output/'examples.jsonl').write_bytes(BASE.read_bytes()+lines)
    assert len((output/'examples.jsonl').read_bytes().splitlines())==242
    write(output/'manifest.json',dict(row_count=242,base_count=238,new_count=4,base_sha256=BASE_SHA,
        base_bytes_unchanged=(output/'examples.jsonl').read_bytes().startswith(BASE.read_bytes()),n_examples=2,
        new_pool_sha256=sha(output/'examples.jsonl'),source_freeze_sha256=V2_SHA,protected_input_sha256=pins,
        fictional_business_ids=[w['business_id'] for w in authored],files_sha256=tree(output),model_calls=0,training_runs=0,
        coverage={'stock':1,'stock_big':3},limitation='Source/executor certification only; retrieval exposure and quality gain unmeasured.'))
    verify(output,BASE)
    return output


if __name__=='__main__':
    if len(sys.argv)==6 and sys.argv[1]=='--certify':
        write(Path(sys.argv[5]),certify(read(sys.argv[3]),Path(sys.argv[2]),Path(sys.argv[4])))
    else:
        parser=argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--out',type=Path,required=True)
        args=parser.parse_args()
        print(json.dumps({'output':str(build(args.out)),'model_calls':0}))
