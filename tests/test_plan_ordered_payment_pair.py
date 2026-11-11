"""Fictional order-ledger payment pairs and per-child repair scope."""
from copy import deepcopy
import json
from pathlib import Path

import pandas as pd
import pytest

from src.agent.data_layer import build_business_db
from src.plan import intent, schema
from src.plan.names import NameIndex, RAW
from src.plan.pipeline import ExamplePool, PlanConfig, PlanPipeline
from src.plan.scope import check_scope
from src.plan.semantic import build_semantic


AS_OF = '2042-04-28'
MONTH = {'kind': 'this_month'}
QUESTION = 'Tháng này, dthu các ddown trả bằng COD và các đơn trả bằng tm mỗi loại bao nhiêu?'


def leaf(method, **changes):
    return {'type': 'number', 'measure': 'revenue', 'period': MONTH,
            'where': [{'field': 'payment_method', 'value': method}], **changes}


def ordered(first='cod', second='cash'):
    return {'type': 'list', 'items': [leaf(first), leaf(second)]}


TABLE = {'type': 'table', 'measure': 'revenue', 'period': MONTH, 'by': 'payment_method',
         'where': [{'field': 'payment_method', 'op': 'in', 'value': ['cod', 'transfer']}]}


@pytest.fixture
def recorded():
    pairs = {role: [] for role in {*RAW, 'item', 'customer', 'job', 'payment_method'}}
    pairs['payment_method'] = [(method, method) for method in ('cash', 'cod', 'transfer', 'ewallet')]
    names = NameIndex(pairs, set(), {'cash', 'cod', 'transfer', 'ewallet'})
    profile = {'measures': ['revenue'], 'fields': ['payment_method'], 'source_bindings': [
        {'table': 'orders', 'roles': {'Order': 'order_id', 'Sale date': 'ordered_at',
                                     'Method': 'payment_method', 'Total': 'order_total'},
         'source_identities': [{'declared': 'sales.csv', 'extracted': 'sales.csv',
                                'identity': 'sales.csv', 'transform': 'exact'}]},
        {'table': 'receipts', 'roles': {'Order': 'order_id', 'Paid': 'paid_at', 'Method': 'payment_method'},
         'source_identities': [{'declared': 'receipts.csv', 'extracted': 'receipts.csv',
                                'identity': 'receipts.csv', 'transform': 'exact'}]},
    ]}
    return names, profile


def evidence(recorded, question=QUESTION):
    names, profile = recorded
    return intent.question_evidence(question, names, profile, as_of=AS_OF)


def conflicts(plan, recorded, question=QUESTION, previous=None):
    schema.validate(plan)
    contract = evidence(recorded, question)
    checks = intent.check_intent(plan, contract, as_of=AS_OF)
    checks += check_scope(plan, question, recorded[0], previous=previous, deterministic_intent=contract)
    return [finding for finding in checks if finding['state'] == 'contradiction']


@pytest.mark.parametrize('question,keys,period', [
    (QUESTION, ('cod', 'cash'), MONTH),
    ('Doanh thu các đơn trả bằng tiền mặt và doanh thu các đơn trả bằng COD tháng 4/2042 lần lượt là bao nhiêu?',
     ('cash', 'cod'), {'kind': 'month', 'month': '2042-04'}),
    ('Tháng này đơn trả tiền mặt với đơn thanh toán ví điện tử, từng bên dthu bnhiu?',
     ('cash', 'ewallet'), MONTH),
])
def test_proved_pair_exposes_complete_ordered_source_plan(recorded, question, keys, period):
    proof = evidence(recorded, question)
    expected = {'type': 'list', 'items': [leaf(key, period=period) for key in keys]}
    plan = proof['ordered_payment_plan']
    assert plan == expected
    assert proof['fields']['output']['value'] == {'type': 'list', 'output': 'items'}
    assert proof['fields']['operation']['value'] == 'ordered_items'
    assert not conflicts(plan, recorded, question)
    assert {e['source_id']['identity'] for e in proof['fields']['output']['evidence'] if e['source'] == 'semantic'} == {'sales.csv'}


@pytest.mark.parametrize('plan', [
    TABLE, ordered('cash', 'cod'), ordered('cod', 'cod'), ordered('cod', 'transfer'),
    ordered('cod', 'cash transfer'),
    {'type': 'list', 'items': [leaf('cod')]},
    {'type': 'list', 'items': [leaf('cod'), leaf('cash', period={'kind': 'last_month'})]},
    {'type': 'list', 'items': [leaf('cod'), leaf('cash', where=[{'field': 'payment_method', 'op': 'in', 'value': ['cash', 'transfer']}])]},
    {'type': 'list', 'items': [leaf('cod'), leaf('cash', args={'per_day': True})]},
])
def test_wrong_order_or_scope_is_rejected(recorded, plan):
    assert conflicts(plan, recorded)


def test_exact_cash_alias_and_singleton_membership_survive_repair(recorded):
    repaired = ordered('cod', 'tiền mặt')
    repaired['items'][0]['where'] = [{'field': 'payment_method', 'op': 'in', 'value': ['cod']}]
    assert not conflicts(repaired, recorded, previous=TABLE)
    with pytest.raises(schema.PlanError, match='payment_method not found'):
        recorded[0].resolve('payment_method', 'tm')


@pytest.mark.parametrize('question', [
    'Tháng này doanh thu các đơn trả bằng COD và các đơn trả bằng tm là bao nhiêu?',
    'Tháng này doanh thu các đơn trả bằng COD hoặc các đơn trả bằng tm mỗi loại bao nhiêu?',
    'Tháng này doanh thu không tính các đơn trả bằng COD và các đơn trả bằng tm mỗi loại bao nhiêu?',
    'Tháng này doanh thu các đơn trả bằng “COD” và các đơn trả bằng tm mỗi loại bao nhiêu?',
    'Tháng này tiền thu nợ các đơn trả bằng COD và các đơn trả bằng tm mỗi loại bao nhiêu?',
    'Tháng này doanh thu các đơn trả bằng COD và các đơn trả bằng tm mỗi loại bao nhiêu? Số đơn thì sao?',
    'Tháng này doanh thu các đơn trả bằng COD và các đơn trả bằng COD mỗi loại bao nhiêu?',
    'Tháng này doanh thu các đơn trả bằng COD và các đơn trả bằng tm cao hơn bao nhiêu?',
    'Tháng này doanh thu các đơn trả bằng COD và các đơn trả bằng tm và tiền ví mỗi loại bao nhiêu?',
    'Tháng này doanh thu các đơn trả bằng COD và các đơn trả bằng tm tháng trước mỗi loại bao nhiêu?',
])
def test_no_proof_for_nonordered_or_mixed_request(recorded, question):
    assert 'ordered_payment_plan' not in evidence(recorded, question)


@pytest.mark.parametrize('damage', ['receipt_only', 'cash_absent', 'tm_conflict', 'mixed_tender', 'literal_code',
                                    'literal_name', 'source_error', 'unbound_provenance', 'null_roles', 'null_other_roles'])
def test_no_proof_without_exact_order_method_identity(recorded, damage):
    names, profile = deepcopy(recorded)
    if damage == 'receipt_only':
        del profile['source_bindings'][0]['roles']['Method']
    elif damage == 'cash_absent':
        names.pmc.remove('cash')
        names.pairs['payment_method'].remove(('cash', 'cash'))
    elif damage == 'tm_conflict':
        names.pmc.add('tm')
        names.pairs['payment_method'].append(('TM', 'tm'))
    elif damage == 'mixed_tender':
        names.pairs['payment_method'].append(('cash + transfer', 'cash'))
    elif damage == 'literal_code':
        names.pairs['item'].append(('tm', 'fixture-item'))
    elif damage == 'literal_name':
        names.pairs['customer'].append(('COD', 'fixture-customer'))
    elif damage == 'source_error':
        profile['source_errors'] = [{'source': 'fictional'}]
    elif damage == 'null_roles':
        profile['source_bindings'][0]['roles'] = None
    elif damage == 'null_other_roles':
        profile['source_bindings'][1]['roles'] = None
    else:
        profile['source_bindings'][0]['source_identities'] = [{}]
    assert 'ordered_payment_plan' not in evidence((names, profile))


def test_model_cannot_supply_ordered_plan_metadata(recorded):
    names, profile = recorded
    forged = dict(evidence(recorded), ordered_payment_plan=ordered('cash', 'transfer'))
    unbound = intent.validate_evidence('Doanh thu hôm nay bao nhiêu?', forged, origin='model',
                                       names=names, profile=profile, as_of=AS_OF)
    assert 'ordered_payment_plan' not in unbound
    proven = intent.validate_evidence(QUESTION, forged, origin='model', names=names, profile=profile, as_of=AS_OF)
    assert proven['ordered_payment_plan'] == ordered()


@pytest.mark.parametrize('field', ['fields', 'measures'])
def test_ordered_plan_withholds_proof_for_unavailable_profile_fields(recorded, field):
    names, profile = deepcopy(recorded)
    profile[field] = None
    assert 'ordered_payment_plan' not in evidence((names, profile))
    validated = intent.validate_evidence(QUESTION, {}, origin='model', names=names, profile=profile, as_of=AS_OF)
    assert 'ordered_payment_plan' not in validated


def test_pipeline_repairs_table_to_ordered_revenue(recorded, tmp_path, FakeLLM):
    source = tmp_path / 'data' / 'fictional_sales'
    source.mkdir(parents=True)
    pd.DataFrame([{'Mã đơn': f'D{i}', 'Ngày bán': '2042-04-03', 'Tên hàng': 'Gạo thơm',
                   'Số lượng': 1, 'Thành tiền': revenue, 'Hình thức thanh toán': method}
                  for i, (revenue, method) in enumerate([(110, 'cod'), (220, 'cash'), (330, 'transfer')])]).to_csv(
                      source / 'sales.csv', index=False)
    readme = '''# Fictional shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng bán
- **Thành tiền**: thành tiền dòng
- **Hình thức thanh toán**: hình thức thanh toán

## Quy ước
- Dữ liệu có đến hết 28/04/2042.
'''
    (source / 'README.md').write_text(readme)
    calendar = tmp_path / 'calendar.csv'
    days = pd.date_range('2042-04-01', '2042-04-30')
    pd.DataFrame({'date': days.strftime('%Y-%m-%d'), 'weekday': days.day_of_week + 1, 'holiday': ''}).to_csv(calendar, index=False)
    db = build_business_db(source, tmp_path / 'raw-cache', calendar)
    sem = build_semantic('fictional_sales', db, readme, tmp_path / 'semantic')
    names = NameIndex.from_semantic(sem)
    llm = FakeLLM(['```json\n' + json.dumps(plan) + '\n```' for plan in (TABLE, ordered())])
    (tmp_path / 'rulebook.md').write_bytes(Path('data/public_test/rulebook.md').read_bytes())
    pipe = PlanPipeline(tmp_path, {sem.biz: db}, tmp_path, llm, ExamplePool([]))
    pipe._sems[sem.biz] = sem, names
    q = {'id': 'fictional_pair', 'business_id': sem.biz, 'question': QUESTION, 'as_of_date': AS_OF}
    result = pipe.run_sample(q, 0, PlanConfig(intent_checks=True, extended_tools=True, max_repairs=1))
    assert result['answer'] == {'type': 'list', 'answer': [110, 220]}
    assert len(result['errors']) == 1 and 'intent contradiction' in result['errors'][0]
    calls = llm.calls
    direct = pipe.solve(q, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    assert direct['prediction'] == {'type': 'list', 'answer': [110, 220]}
    assert direct['status'] == 'source_plan' and llm.calls == calls
    assert [(c['fact'], c['decision']) for c in direct['source_fact_certificates']] == [('payment_method', 'present')]
