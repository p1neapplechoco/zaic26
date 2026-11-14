"""New fictional retail sources; private raw-row oracles, never benchmark labels."""
from collections import defaultdict
from copy import deepcopy
import csv
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def _json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def _jsonl(path, values):
    Path(path).write_text(''.join(json.dumps(v, ensure_ascii=False) + '\n' for v in values), encoding='utf-8')


def _csv(path, rows):
    with Path(path).open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _worlds():
    worlds = []
    for family, year, title, labels in [
        ('groups', 2054, 'Tiệm Thảo Kính', ['Bình sứ Venlo', 'Giỏ tre Tirai', 'Hộp vải Selun']),
        ('ranking', 2055, 'Quầy Mộc Sao', ['Đèn gỗ Nuvia', 'Khay mây Orel', 'Cốc đất Falem']),
        ('period', 2056, 'Gian Nắng Lam', ['Chậu gốm Ivren', 'Bát men Cyla', 'Lọ thủy tinh Arvon'])]:
        products = [{'item_id': f'Z{i}', 'item_name': name, 'base_unit': 'cái'} for i, name in enumerate(labels)]
        sales = []
        def add(key, day, item, qty, amount, customer=0, status='hoàn thành'):
            sales.append({'order_id': key, 'ordered_at': day if len(day) == 10 else f'{year}-{day}',
                          'item_id': products[item]['item_id'], 'item_name': labels[item], 'qty': qty,
                          'unit': 'cái', 'amount': amount, 'customer_id': f'K{customer}',
                          'customer_name': ['Lira Vân', 'Neri Trúc', 'Tuma Cát', 'Seli Mưa'][customer], 'status_raw': status})
        if family == 'groups':
            for row in [('A','06-02',0,10,400000,0), ('B','06-03',1,1,300000,0),
                        ('C','06-03',2,2,300000,1), ('D','06-04',1,1,100000,1),
                        ('E','06-05',1,1,70000,2), ('F','06-05',2,2,30000,3), ('G','06-06',1,1,90000,0)]:
                add(*row)
        elif family == 'ranking':
            for row in [('A','06-02',0,12,240000,0), ('B','06-03',1,1,40000,1),
                        ('C','06-04',1,1,40000,0), ('D','06-05',1,1,40000,1),
                        ('E','06-06',1,1,40000,2), ('F','06-07',2,3,120000,2), ('G','06-08',2,3,120000,0)]:
                add(*row)
        else:
            for i, (day, amount) in enumerate([('2055-06-01',80000), ('2055-06-15',120000), ('2055-06-20',300000),
                ('04-01',50000), ('04-30',250000), ('05-01',100000), ('05-15',100000), ('05-16',300000),
                ('05-31',400000), ('06-01',100000), ('06-02',150000), ('06-15',200000), ('06-16',300000), ('06-30',400000)]):
                add(f'R{i}', day, 0, 1, amount)
        add('CANCEL', '06-03', 2, 999, 9999999, 0, 'hủy')
        add('RETURN', '06-04', 2, 999, 9999999, 0, 'khách trả')
        add('FUTURE', '07-01', 0, 500, 7777777)
        descriptions = {'order_id':'mã đơn; mỗi dòng là một đơn khác nhau', 'ordered_at':'ngày đặt đơn',
            'item_id':'mã mặt hàng', 'item_name':'tên mặt hàng', 'qty':'số lượng bán', 'unit':'đơn vị bán',
            'amount':'thành tiền dòng hàng sau giảm giá', 'customer_id':'mã khách hàng',
            'customer_name':'tên khách hàng', 'status_raw':'trạng thái đơn', 'base_unit':'đơn vị cơ bản'}
        readme = f'# {title} — nguồn bán lẻ hư cấu năm {year}\n\n## File\n- `Sales.csv`\n- `Products.csv`\n\n'
        for filename, rows in [('Sales.csv', sales), ('Products.csv', products)]:
            readme += f'## Cột trong `{filename}`\n' + ''.join(f'- **{k}**: {descriptions[k]}\n' for k in rows[0]) + '\n'
        readme += f'## Quy ước\n- Mỗi dòng Sales.csv là một đơn, chỉ có một mặt hàng.\n- Đơn vị bán và đơn vị cơ bản đều là cái.\n- Dữ liệu có đến hết 01/07/{year}; có thể chứa bản ghi sau ngày hỏi.\n'
        worlds.append({'id': f'fictional_{family}_{year}', 'family': family, 'year': year, 'sales': sales,
                       'products': products, 'readme': readme, 'cases': []})
    return worlds


def _cases(world):
    family, year, result = world['family'], world['year'], []
    asof = f'{year}-06-' + ('15' if family == 'period' else '30')
    month = {'kind':'month', 'month':f'{year}-06'}
    def add(key, question, measure, *, grain=None, output='scalar', threshold=None, op='gte', order='desc', k=1,
            bounds=None, prior=None, comparison=None, period=None, vs=None, control=False):
        bounds = bounds or [f'{year}-06-01', asof]
        spec = {'measure':measure, 'grain':grain, 'output':output, 'threshold':threshold, 'op':op,
                'order':order, 'k':k, 'bounds':bounds, 'prior':prior, 'comparison':comparison}
        typ = 'percent' if comparison == 'pct_change' else ('list' if output == 'key' and k > 1 else 'string' if output == 'key' else 'number')
        plan = {'type':typ, 'measure':measure, 'period':period or deepcopy(month)}
        if grain:
            plan.update(by=grain, pick={'output': 'value' if output == 'scalar' else output, 'order':order, 'k':k})
        if threshold is not None:
            plan['having'] = {'op':op, 'value':threshold}
        if comparison:
            plan['compare'] = {'kind':comparison, 'vs':vs}
        wrong = deepcopy(plan)
        if output == 'count':
            wrong['pick'] = {'output':'value', 'k':1, 'order':'desc'}
        elif family == 'ranking':
            wrong['measure'] = 'order_count' if measure == 'qty' else 'qty'
        elif comparison:
            wrong['compare']['vs'] = {'kind':'month', 'month':f'{year}-05'} if prior != [f'{year}-05-01', f'{year}-05-31'] else {'kind':'range', 'from':f'{year}-05-01', 'to':f'{year}-05-15'}
        else:
            wrong = {'type':'number', 'measure':measure, 'period':deepcopy(month), 'by':'day', 'pick':{'k':1,'output':'value'}} if grain is None else {'type':'number','measure':measure,'period':deepcopy(month)}
        declaration = {'measure':measure, 'output':typ,
                       'grain':'compare_periods' if comparison else 'count_groups' if output=='count' else 'rank_entities' if grain else 'aggregate',
                       'grouping':grain, 'target_period':'..'.join(bounds),
                       'comparison_period':'..'.join(prior) if prior else None}
        result.append({'id':f'{family}_{key}', 'business_id':world['id'], 'question':question, 'as_of_date':asof,
                       'family':family, 'control':control, 'reference_spec':spec, 'intended_declaration':declaration,
                       'correct_plan':plan, 'alternatives':[{'id':'executable_contrast', 'plan':wrong}]})
    if family == 'groups':
        add('days_at_least', f'Trong tháng 6/{year}, đếm số ngày có doanh thu từ 400000 đồng trở lên.', 'revenue', grain='day', output='count', threshold=400000)
        add('days_strict', f'Trong tháng 6/{year}, đếm số ngày có doanh thu lớn hơn 400000 đồng.', 'revenue', grain='day', output='count', threshold=400000, op='gt')
        add('repeat_customers', f'Tháng 6/{year} có bao nhiêu khách khác nhau đặt ít nhất hai đơn được tính?', 'order_count', grain='customer', output='count', threshold=2)
        add('quantity_items', f'Tháng 6/{year} có bao nhiêu mặt hàng bán được tổng cộng từ 5 cái trở lên?', 'qty', grain='item', output='count', threshold=5)
        add('revenue_items', f'Tháng 6/{year} có bao nhiêu mặt hàng đạt doanh thu từ 400000 đồng trở lên?', 'revenue', grain='item', output='count', threshold=400000)
        add('revenue_customers', f'Tháng 6/{year} có bao nhiêu khách mua tổng cộng từ 400000 đồng tiền hàng trở lên?', 'revenue', grain='customer', output='count', threshold=400000)
        add('max_day_control', f'Doanh thu cao nhất của một ngày trong tháng 6/{year} là bao nhiêu đồng?', 'revenue', grain='day', control=True)
        add('total_control', f'Tổng doanh thu tháng 6/{year} là bao nhiêu đồng?', 'revenue', control=True)
    elif family == 'ranking':
        for key, measure, criterion, order, k in [('quantity_winner','qty','tổng số cái bán ra','desc',1),
            ('order_winner','order_count','số đơn có mua mặt hàng','desc',1), ('quantity_top2','qty','tổng số cái bán ra','desc',2),
            ('order_top2','order_count','số đơn có mua mặt hàng','desc',2), ('quantity_bottom','qty','tổng số cái bán ra','asc',1),
            ('order_bottom','order_count','số đơn có mua mặt hàng','asc',1)]:
            direction = 'giảm dần' if order == 'desc' else 'tăng dần'
            add(key, f'Tháng 6/{year}, xếp mặt hàng theo {criterion} {direction}; cho biết tên {k} mặt hàng đứng đầu, giữ đúng thứ tự.', measure, grain='item', output='key', order=order, k=k)
        add('quantity_control', f'Tháng 6/{year}, tổng số cái đã bán là bao nhiêu?', 'qty', control=True)
        add('orders_control', f'Tháng 6/{year}, tổng số đơn được tính là bao nhiêu?', 'order_count', control=True)
    else:
        current, partial, full = [f'{year}-06-01',asof], [f'{year}-05-01',f'{year}-05-15'], [f'{year}-05-01',f'{year}-05-31']
        add('partial_growth', 'Doanh thu tháng này tăng trưởng bao nhiêu phần trăm so với cùng số ngày đầu tháng trước?', 'revenue', bounds=current, prior=partial, comparison='pct_change', period={'kind':'this_month'}, vs='previous')
        add('partial_diff', 'Doanh thu tháng này chênh lệch bao nhiêu đồng so với cùng số ngày đầu tháng trước?', 'revenue', bounds=current, prior=partial, comparison='diff', period={'kind':'this_month'}, vs='previous')
        add('range_previous', f'Doanh thu từ 01/06/{year} đến hết 02/06/{year} tăng trưởng bao nhiêu phần trăm so với hai ngày ngay trước đó?', 'revenue', bounds=[f'{year}-06-01',f'{year}-06-02'], prior=[f'{year}-05-30',f'{year}-05-31'], comparison='pct_change', period={'kind':'range','from':f'{year}-06-01','to':f'{year}-06-02'}, vs='previous')
        add('full_month_growth', f'Doanh thu cả tháng 5/{year} tăng trưởng bao nhiêu phần trăm so với cả tháng 4/{year}?', 'revenue', bounds=full, prior=[f'{year}-04-01',f'{year}-04-30'], comparison='pct_change', period={'kind':'month','month':f'{year}-05'}, vs='previous')
        add('last_year_growth', 'Doanh thu từ đầu tháng này đến hôm nay tăng trưởng bao nhiêu phần trăm so với cùng khoảng ngày năm trước?', 'revenue', bounds=current, prior=[f'{year-1}-06-01',f'{year-1}-06-15'], comparison='pct_change', period={'kind':'this_month'}, vs='same_period_last_year')
        add('full_prior', f'Doanh thu từ 01/06/{year} đến hết 15/06/{year} chênh lệch bao nhiêu đồng so với toàn bộ tháng 5/{year}?', 'revenue', bounds=current, prior=full, comparison='diff', period={'kind':'range','from':current[0],'to':current[1]}, vs={'kind':'month','month':f'{year}-05'})
        add('current_control', 'Doanh thu tháng này đến hôm nay là bao nhiêu đồng?', 'revenue', bounds=current, period={'kind':'this_month'}, control=True)
        add('last_month_control', 'Doanh thu toàn bộ tháng trước là bao nhiêu đồng?', 'revenue', bounds=full, period={'kind':'last_month'}, control=True)
    return result


def _reference(case, rows):
    """Only authored raw-row scopes, never plans, SQL, or executor results."""
    spec, asof = case['reference_spec'], case['as_of_date']
    def totals(bounds):
        groups = defaultdict(lambda: {'money':0, 'quantity':0, 'orders':set()})
        witnesses = []
        for row in rows:
            if row['status_raw'] != 'hoàn thành' or not bounds[0] <= row['ordered_at'] <= min(bounds[1], asof):
                continue
            grain = spec['grain']
            key = row['ordered_at'] if grain == 'day' else row.get({'item':'item_id','customer':'customer_id'}.get(grain, ''), 'all')
            groups[key]['money'] += row['amount']
            groups[key]['quantity'] += row['qty']
            groups[key]['orders'].add(row['order_id'])
            witnesses.append(row['order_id'])
        values = {key: g['money'] if spec['measure'] == 'revenue' else g['quantity'] if spec['measure'] == 'qty' else len(g['orders']) for key,g in groups.items()}
        return values, sorted(witnesses)
    values, witnesses = totals(spec['bounds'])
    if spec['comparison']:
        prior, prior_witnesses = totals(spec['prior'])
        numerator, denominator = sum(values.values()), sum(prior.values())
        value = numerator - denominator
        if spec['comparison'] == 'pct_change':
            value = float((Decimal(value)*100/Decimal(denominator)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
        return {'type':'percent' if spec['comparison'] == 'pct_change' else 'number','answer':value}, witnesses + prior_witnesses
    if spec['threshold'] is not None:
        threshold = spec['threshold']
        values = {key:v for key,v in values.items() if v >= threshold and (spec['op'] != 'gt' or v > threshold)}
    if spec['output'] == 'count':
        value = len(values)
    elif spec['output'] == 'key':
        keys = sorted(values, key=lambda key: ((-1 if spec['order']=='desc' else 1)*values[key],key))[:spec['k']]
        names = {row['item_id']:row['item_name'] for row in rows}
        value = [names[key] for key in keys]
        value = value if spec['k'] > 1 else value[0]
        return {'type':'list' if spec['k']>1 else 'string','answer':value}, witnesses
    else:
        value = max(values.values()) if spec['grain'] else sum(values.values())
    return {'type':'number','answer':value}, witnesses


def _write_split(split, worlds, policy):
    split.mkdir(parents=True)
    shutil.copyfile(policy, split/'rulebook.md')
    start, end = date(2053,1,1), date(2056,12,31)
    _csv(split/'calendar.csv', [{'date':str(start+timedelta(days=i)), 'weekday':(start+timedelta(days=i)).isoweekday(), 'holiday':''} for i in range((end-start).days+1)])
    for world in worlds:
        folder = split/'data'/world['id']
        folder.mkdir(parents=True)
        _csv(folder/'Sales.csv', world['sales'])
        _csv(folder/'Products.csv', world['products'])
        (folder/'README.md').write_text(world['readme'], encoding='utf-8')
    _jsonl(split/'questions.jsonl', [{key:c[key] for key in ('id','business_id','question','as_of_date')} for w in worlds for c in w['cases']])


def build_cases(output: Path, frozen_source: Path, policy_path: Path) -> dict:
    """Build a new bundle and fail closed unless every native certification passes."""
    output, frozen_source, policy_path = Path(output).resolve(), Path(frozen_source).resolve(), Path(policy_path).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError('case output must be new or empty')
    if not (frozen_source/'src/plan/submit.py').is_file() or not policy_path.is_file():
        raise ValueError('frozen source and policy file are required')
    output.mkdir(parents=True, exist_ok=True)
    worlds = _worlds()
    for world in worlds:
        world['cases'] = _cases(world)
    _write_split(output/'split', worlds, policy_path)
    _jsonl(output/'references.jsonl', [{'id':c['id'], **_reference(c,w['sales'])[0]} for w in worlds for c in w['cases']])
    _jsonl(output/'annotations.jsonl', [c for w in worlds for c in w['cases']])
    with tempfile.TemporaryDirectory(prefix='v45-intent-cert-') as temporary:
        payload = Path(temporary)/'payload.json'
        _json(payload, worlds)
        command = [sys.executable, '-I', str(Path(__file__).resolve()), '--certify', str(output), str(frozen_source), str(payload), temporary]
        completed = subprocess.run(command, cwd=frozen_source, capture_output=True, text=True, timeout=240)
    if completed.returncode:
        _json(output/'certification.json', {'native_process_exit':completed.returncode, 'stderr':completed.stderr, 'stdout':completed.stdout})
        raise RuntimeError('frozen V45 certification failed: ' + completed.stderr[-6000:])
    certificate = json.loads((output/'certification.json').read_text())
    certificate['native_process_exit'] = completed.returncode
    _json(output/'certification.json', certificate)
    return {'split_dir':str(output/'split'), **{k:str(output/f'{k}.jsonl') for k in ('references','annotations')},
            'certification':str(output/'certification.json'), 'case_count':24, 'business_ids':[w['id'] for w in worlds]}


def _certify(output, frozen, payload, temporary):
    sys.path.insert(0, str(frozen))
    from src.plan.submit import prepare
    from src.plan.semantic import load_semantic
    from src.plan.names import NameIndex
    from src.plan.schema import validate
    from src.plan.json_schema import validate_surface, surface_fields, surface_measures
    from src.plan.rules import enabled_measures, enabled_fields, enabled_comparisons
    from src.plan.engine import evaluate
    worlds, output, temporary = json.loads(Path(payload).read_text()), Path(output), Path(temporary)
    policy = output/'split/rulebook.md'
    checks = []
    for variant in ('base','extra_counted_orders','cancelled_money_change'):
        changed = deepcopy(worlds)
        for world in changed:
            if variant == 'extra_counted_orders':
                for i in range(5):
                    row = deepcopy(world['sales'][0])
                    row.update(order_id=f'PERTURB{i}', ordered_at=f"{world['year']}-06-10", item_id='Z2', item_name=world['products'][2]['item_name'], qty=25, amount=500000)
                    world['sales'].append(row)
            elif variant == 'cancelled_money_change':
                next(r for r in world['sales'] if r['order_id']=='CANCEL')['amount'] += 999999
        split = output/'split' if variant == 'base' else temporary/variant/'split'
        if variant != 'base':
            _write_split(split, changed, policy)
        work = temporary/variant/'native'
        dbs, failures = prepare(split, [w['id'] for w in changed], work, llm=None)
        assert not failures and len(dbs)==3, failures
        for world in changed:
            sem = load_semantic(work/'sem', world['id'])
            names = NameIndex.from_semantic(sem)
            assert not sem.profile.get('source_errors') and not sem.profile.get('unmatched_declared_sources')
            def execute(plan, case):
                text = policy.read_text()
                validate(plan, surface_measures(enabled_measures(text, sem.profile),sem.profile,False), enabled_comparisons(text), fields=enabled_fields(text,sem.profile)&surface_fields(sem.profile,False))
                validate_surface(plan,False,profile=sem.profile)
                return evaluate(plan,sem,names,case['as_of_date'],None)
            for case in world['cases']:
                expected, witnesses = _reference(case,world['sales'])
                actual = execute(case['correct_plan'],case)
                assert actual == expected, (variant,case['id'],actual,expected)
                if variant=='base':
                    wrong = execute(case['alternatives'][0]['plan'],case)
                    assert wrong != actual and wrong['type'] not in ('unanswerable','unsupported'), (case['id'],wrong)
                    checks.append({'id':case['id'],'reference_matches':True,'raw_order_witnesses':witnesses,
                                   'alternative_differs':True,'alternative_result':wrong,'target_result':actual,'perturbations':[]})
                else:
                    check = next(c for c in checks if c['id']==case['id'])
                    check['perturbations'].append({'id':variant,'reference_matches':True,'relation':'same' if check['target_result']==actual else 'changed'})
                    if variant=='cancelled_money_change':
                        assert check['target_result']==actual
    imports = {name:str(Path(module.__file__).resolve()) for name,module in sys.modules.items() if name.startswith('src.') and getattr(module,'__file__',None)}
    assert all(Path(path).is_relative_to(Path(frozen).resolve()) for path in imports.values()), imports
    pins = {str(p.relative_to(output/'split')):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((output/'split').rglob('*')) if p.is_file()}
    _json(output/'certification.json', {'case_count':len(checks),'certified_count':len(checks),'model_calls':0,
        'origin':'independently_authored_fictional_retail_public_policy_only','cases':checks,'input_sha256':pins,
        'frozen_source':str(frozen),'imported_source_paths':imports,
        'frozen_source_sha256':{str(p.relative_to(frozen)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((Path(frozen)/'src').rglob('*')) if p.is_file() and '__pycache__' not in p.parts},
        'limitation':'Synthetic source/executor validation only; no real-model generalization evidence.'})


if __name__ == '__main__' and len(sys.argv)==6 and sys.argv[1]=='--certify':
    _certify(*sys.argv[2:])
