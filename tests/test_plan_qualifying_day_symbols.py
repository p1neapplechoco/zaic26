"""Fictional qualifying-day cardinality; original source/period ownership matters."""
from copy import deepcopy
import json
from pathlib import Path

import pandas as pd
import pytest

from src.agent.data_layer import build_business_db
from src.plan import intent
from src.plan.names import NameIndex, RAW
from src.plan.pipeline import ExamplePool, PlanConfig, PlanPipeline
from src.plan.semantic import build_semantic

ASOF = '2048-01-17'
MONTH = {'kind': 'month', 'month': '2047-11'}
BASE = 'Trong tháng 11 năm 2047, số ngày có dthu ≥ 6200000 đồng là bao nhiêu?'


def context():
    pairs = {r: [] for r in set(RAW) | {'item', 'customer', 'job', 'payment_method'}}
    names = NameIndex(pairs, set(), set()); names.staff_aliases = {}
    profile = {'measures': ['revenue', 'order_count', 'qty'], 'fields': ['item', 'customer'],
        'source_errors': [], 'unmatched_declared_sources': [], 'source_bindings': [
        {'table': 'fictional_sales', 'roles': {'ref': 'order_id', 'when': 'ordered_at', 'money': 'order_total'},
         'source_identities': [{'declared': 'fictional.csv', 'extracted': 'fictional.csv', 'identity': 'fictional.csv', 'transform': 'exact'}]}]}
    return names, profile


def contract(question, ctx=None):
    return intent.question_evidence(question, *(context() if ctx is None else ctx), as_of=ASOF)


def count_plan():
    return {'type': 'number', 'measure': 'revenue', 'period': MONTH, 'by': 'day',
        'having': {'op': 'gte', 'value': 6200000}, 'pick': {'output': 'count'}}


@pytest.mark.parametrize('metric', ['doanh thu', 'dthu'])
@pytest.mark.parametrize('operator', ['từ', 'trên', 'dưới', 'ít nhất', '≥', '≤', '>', '<', '>=', '<='])
def test_metric_operator_factors_bind_count_output_without_flat_money(metric, operator):
    q = f'Trong tháng 11 năm 2047, số ngày có {metric} {operator} 6200000 đồng là bao nhiêu?'
    c = contract(q)
    assert c['fields']['output']['value'] == {'type': 'number', 'output': 'count'}
    assert c['fields']['grouping']['value'] == 'day'
    assert c['fields']['period']['value'] == MONTH
    assert c['fields']['measure']['state'] == 'unknown'
    for field in ('output', 'grouping'):
        for e in c['fields'][field]['evidence']:
            if e['source'] == 'question': assert q[e['start']:e['end']] == e['text']


@pytest.mark.parametrize('metric,operator', [('dthu', '≥'), ('doanh thu', '≤'), ('dthu', '>=')])
def test_compact_comparators_preserve_original_spans(metric, operator):
    q = f'Tháng 11/2047 có mấy ngày {metric}{operator}6200000đ?'
    c = contract(q)
    assert c['fields']['output']['value'] == {'type': 'number', 'output': 'count'}
    assert c['fields']['grouping']['value'] == 'day'
    for e in c['fields']['output']['evidence']:
        if e['source'] == 'question': assert q[e['start']:e['end']] == e['text']


@pytest.mark.parametrize('question', [
    BASE.replace(' là bao nhiêu?', '.'), 'Đừng tính ' + BASE, 'Chớ hỏi ' + BASE,
    'Giải thích câu ' + BASE, 'Nếu ' + BASE, 'Có phải ' + BASE,
    '"' + BASE + '"', '`' + BASE + '`', '“' + BASE + '”',
    BASE.replace('có dthu', 'không có dthu'), BASE.replace('dthu', 'dthù'),
    BASE.replace('số ngày', 'sổ ngày'), BASE.replace('có dthu', 'cổ dthu'),
    BASE.replace('bao nhiêu', 'bao nhiều'), BASE.replace('≥', '≠'),
    BASE.replace('≥', '=>'), BASE.replace('≥', '><'), BASE.replace('≥', '>>'), BASE.replace('≥', '≥='),
    BASE.replace('≥', 'trung bình ≥'), BASE.replace('≥ 6200000', 'từ 6200000 đến 8200000'),
    BASE.replace(' là bao nhiêu?', ' và doanh thu bao nhiêu?'),
    BASE.replace(' là bao nhiêu?', ' hoặc bao nhiêu đơn?'),
    BASE.replace(' là bao nhiêu?', ' so với tháng trước là bao nhiêu?'),
    BASE.replace(' là bao nhiêu?', ' chiếm bao nhiêu phần trăm?'),
    BASE.replace('số ngày', 'số ngày mỗi nhân viên'),
    BASE.replace('số ngày', 'số đơn'), BASE.replace('là bao nhiêu?', 'lập bảng theo khách?'),
    BASE.replace('có dthu', 'nhân viên báo dthu'),
    BASE.replace('dthu ≥ ', 'dthutừ'),
])
def test_new_family_withholds_without_one_owned_positive_cardinal_request(question):
    assert contract(question)['fields']['output'].get('value') != {'type': 'number', 'output': 'count'}


@pytest.mark.parametrize('damage', ['index', 'date', 'revenue', 'error', 'unmatched', 'identity', 'metric', 'operator', 'number', 'period', 'compact_model'])
def test_new_family_keeps_complete_source_and_identity_boundaries(damage):
    names, profile = context()
    if damage == 'index': names.pairs.pop('model')
    elif damage == 'date': profile['source_bindings'][0]['roles'].pop('when')
    elif damage == 'revenue': profile['measures'].remove('revenue')
    elif damage == 'error': profile['source_errors'] = ['fictional unavailable input']
    elif damage == 'unmatched': profile['unmatched_declared_sources'] = ['fictional.csv']
    elif damage == 'identity': names.pairs['item'].append(('số ngày', 'fictional'))
    elif damage == 'metric': names.pairs['customer'].append(('dthu', 'fictional'))
    elif damage == 'operator': names.pairs['item'].append(('dthu ≥ 6200000', 'fictional'))
    elif damage == 'number': names.pairs['model'].append(('6200000 đồng', 'fictional'))
    elif damage == 'period': names.pairs['item'].append(('tháng 11 năm 2047', 'fictional'))
    else: names.pairs['model'].append(('Tháng11năm2047', 'fictional'))
    assert contract(BASE, (names, profile))['fields']['output'].get('value') != {'type': 'number', 'output': 'count'}


def test_existing_checker_accepts_money_input_day_count_and_rejects_missing_count_or_wrong_grain():
    c = contract(BASE); good = count_plan()
    assert not any(f['state'] == 'contradiction' for f in intent.check_intent(good, c, as_of=ASOF))
    for bad in [{k: v for k, v in good.items() if k != 'pick'}, good | {'by': 'order'}, good | {'type': 'table'}]:
        assert any(f['state'] == 'contradiction' for f in intent.check_intent(bad, c, as_of=ASOF))
    assert intent.source_plan(BASE, context()[0], c) is None  # Output proof is not a complete plan.


def test_total_money_and_unrelated_model_annotation_gain_no_new_count_authority():
    q = 'Tổng doanh thu tháng 11/2047 là bao nhiêu?'; c = contract(q)
    assert c['fields']['measure']['value'] == 'revenue'
    assert c['fields']['output']['value'] == {'type': 'number', 'output': 'scalar'}
    proof = contract(BASE)
    assert intent.validate_evidence(BASE, proof, names=context()[0], profile=context()[1], as_of=ASOF)['fields']['output'] == proof['fields']['output']
    assert intent.validate_evidence('Dữ liệu.', proof, origin='model', names=context()[0], profile=context()[1])['fields']['output']['state'] == 'unknown'
    c['fields']['output']['required_grouping'] = 'day'
    assert 'required_grouping' not in intent.validate_evidence(q, c, origin='model', names=context()[0], profile=context()[1])['fields']['output']


def test_real_pipeline_repairs_money_value_into_qualifying_day_cardinality(tmp_path, FakeLLM):
    source = tmp_path/'data'/'fictional_market'; source.mkdir(parents=True)
    pd.DataFrame([{'Mã đơn': str(i), 'Ngày bán': date, 'Tên hàng': 'Sổ mây', 'Số lượng': 1, 'Thành tiền': amount}
        for i, (date, amount) in enumerate([('2047-11-02', 2000000), ('2047-11-03', 8000000), ('2047-11-04', 6200000)])]).to_csv(source/'sales.csv', index=False)
    readme = '# Fictional market\n## Cột trong `sales.csv`\n- **Mã đơn**: mã đơn\n- **Ngày bán**: ngày bán\n- **Tên hàng**: tên hàng\n- **Số lượng**: số lượng bán\n- **Thành tiền**: thành tiền dòng\n'
    (source/'README.md').write_text(readme)
    days = pd.date_range('2047-11-01', '2048-01-31'); calendar = tmp_path/'calendar.csv'
    pd.DataFrame({'date': days.strftime('%Y-%m-%d'), 'weekday': days.day_of_week+1, 'holiday': ''}).to_csv(calendar, index=False)
    db = build_business_db(source, tmp_path/'cache', calendar)
    sem = build_semantic('fictional_market', db, readme, tmp_path/'semantic'); names = NameIndex.from_semantic(sem)
    (tmp_path/'rulebook.md').write_bytes(Path('data/train/rulebook.md').read_bytes())
    good = count_plan(); bad = {k: v for k, v in good.items() if k != 'pick'}
    llm = FakeLLM([json.dumps(bad), json.dumps(good)])
    pipe = PlanPipeline(tmp_path, {sem.biz: db}, tmp_path, llm, ExamplePool([])); pipe._sems[sem.biz] = sem, names
    q = dict(id='fictional_count', business_id=sem.biz, question=BASE, as_of_date=ASOF)
    result = pipe.run_sample(q, 0, PlanConfig(intent_checks=True, extended_tools=True, max_repairs=1))
    assert result['answer'] == {'type': 'number', 'answer': 2}
    assert llm.calls == 2 and len(result['errors']) == 1 and 'intent contradiction' in result['errors'][0]
    assert len(result['sql']) == 1
