"""One owned courtesy prefix preserves the existing closed debtor-count proof."""
from copy import deepcopy
import datetime as dt
from pathlib import Path
import shutil

import pandas as pd
import pytest

from src.agent.data_layer import connect_ro
from src.plan import intent
from src.plan.names import NameIndex, RAW
from src.plan.pipeline import ExamplePool, PlanConfig, PlanPipeline
from src.plan.semantic import Semantic, make_profile, write_tables


@pytest.fixture(params=[('2038-07-16', 'fictional_cedar_shop'), ('2038-11-04', 'fictional_linden_shop')])
def source(request):
    as_of, business = request.param
    names = NameIndex({role: [] for role in {*RAW, 'item', 'customer', 'job', 'payment_method'}},
                      {'fictional_customer'}, set())
    names.pairs['customer'] = [('Khách Sen', 'fictional_customer')]
    names.staff_aliases = {}
    profile = {'measures': ['debt_left'], 'fields': ['customer'], 'source_bindings': [{
        'table': business, 'roles': {'ID': 'order_id', 'Date': 'ordered_at', 'Customer': 'customer_id',
                                  'Balance': 'debt_left', 'Total': 'order_total'},
        'source_identities': [{'declared': business+'.csv', 'extracted': business+'.csv',
                              'identity': business+'.csv', 'transform': 'exact'}]}]}
    date = dt.date.fromisoformat(as_of).strftime('%d/%m/%Y')
    body = f'Đến hết ngày {date}, số khách còn công nợ với cửa hàng là bao nhiêu?'
    return names, profile, as_of, business, body


def evidence(source, question):
    names, profile, as_of, _, _ = source
    return intent.question_evidence(question, names, profile, as_of=as_of)


def test_owned_courtesy_and_bare_request_have_same_count_plan_and_original_spans(source):
    _, _, as_of, _, body = source
    question = 'Cho hỏi '+body
    bare, wrapped = evidence(source, body), evidence(source, question)
    expected = {'type': 'number', 'measure': 'debt_left', 'period': {'kind': 'until', 'date': as_of},
                'where': [], 'by': 'customer', 'pick': {'output': 'count'}}
    assert intent.source_plan(question, source[0], wrapped) == expected
    assert intent.source_plan(body, source[0], bare) == expected
    for field in ('measure', 'period', 'grouping', 'output', 'predicates'):
        assert wrapped['fields'][field]['state'] == 'known'
        assert wrapped['fields'][field]['value'] == bare['fields'][field]['value']
        spans = [span for span in wrapped['fields'][field]['evidence'] if span['source'] == 'question']
        assert spans == [{'source': 'question', 'start': 0, 'end': len(question), 'text': question}]
        assert all(question[span['start']:span['end']] == span['text'] for span in spans)


def test_model_evidence_rederivation_keeps_count_and_rejects_debt_money(source):
    names, profile, as_of, _, body = source
    question = 'Cho hỏi '+body
    checked = intent.validate_evidence(question, intent.unknown_contract('model'), origin='model',
                                      profile=profile, names=names, as_of=as_of)
    assert checked['fields']['output']['value'] == {'type': 'number', 'output': 'count'}
    wrong = {'type': 'number', 'measure': 'debt_left', 'period': {'kind': 'until', 'date': as_of}}
    assert any(row['state'] == 'contradiction' for row in intent.check_intent(wrong, checked, as_of=as_of))


@pytest.mark.parametrize('frame', [
    '“Cho hỏi {body}”', 'Cho hỏi “{body}”', 'Ghi chú: Cho hỏi {body}', 'Tiêu đề: Cho hỏi {body}',
    'Bạn Lan nói: Cho hỏi {body}', 'Đừng cho hỏi {body}', 'Không cho hỏi {body}',
    'Cho hỏi không {body}', 'Cho hỏi {body} và tổng nợ?', 'Cho hỏi {body} hoặc tổng tiền?',
    'Cho Hồi {body}', 'Chở hỏi {body}', 'Cho hoi {body}', 'Cho hỏi: {body}', 'Cho hỏi, {body}',
])
def test_quoted_reported_negated_titled_compound_or_unowned_prefix_is_not_a_count_proof(source, frame):
    body = source[-1]
    question = frame.format(body=body)
    contract = evidence(source, question)
    assert 'debt_snapshot_cutoff' not in contract['fields']['predicates']
    assert intent.source_plan(question, source[0], contract) is None


@pytest.mark.parametrize('role,label', [('item', 'Cho Hỏi'), ('customer', 'Cho Hỏi'),
    ('model', 'ChoHỏi'), ('item', 'Hỏi Đến'), ('staff', 'Cho Hỏi')])
def test_source_identity_owns_courtesy_or_crosses_prefix_boundary(source, role, label):
    names, profile, as_of, business, body = deepcopy(source)
    names.pairs[role].append((label, 'fictional_named_entity'))
    if role == 'staff':names.staff_aliases[label] = 'fictional_staff'
    if role == 'model':assert names.resolve('model', 'Cho hỏi') == ['fictional_named_entity']
    contract = evidence((names, profile, as_of, business, body), 'Cho hỏi '+body)
    assert 'debt_snapshot_cutoff' not in contract['fields']['predicates']


@pytest.mark.parametrize('damage', ['wrong_cutoff', 'source_error', 'missing_identity', 'missing_customer', 'missing_measure'])
def test_existing_cutoff_and_source_vetoes_remain_required(source, damage):
    names, profile, as_of, business, body = deepcopy(source)
    if damage == 'wrong_cutoff':as_of = (dt.date.fromisoformat(as_of)+dt.timedelta(days=1)).isoformat()
    elif damage == 'source_error':profile['source_errors'] = [{'family': 'fictional_source'}]
    elif damage == 'missing_identity':profile['source_bindings'][0]['source_identities'] = []
    elif damage == 'missing_customer':profile['source_bindings'][0]['roles'].pop('Customer')
    else:profile['measures'] = []
    contract = evidence((names, profile, as_of, business, body), 'Cho hỏi '+body)
    assert 'debt_snapshot_cutoff' not in contract['fields']['predicates']


def test_courtesy_does_not_turn_money_or_non_debt_request_into_customer_count(source):
    body = source[-1]
    for question in [body.replace('số khách còn công nợ với cửa hàng', 'tổng tiền khách còn nợ'),
                     body.replace('số khách còn công nợ với cửa hàng', 'doanh thu')]:
        contract = evidence(source, 'Cho hỏi '+question)
        assert 'debt_snapshot_cutoff' not in contract['fields']['predicates']


def test_pipeline_executes_existing_debtor_count_without_sampling(source, tmp_path, FakeLLM):
    _, profile, as_of, business, body = source
    day = dt.date.fromisoformat(as_of)
    ordered = pd.Timestamp(day-dt.timedelta(days=5))
    orders = pd.DataFrame([
        ('A', ordered, 'completed', False, 'cedar', 'debt', 'store', 80),
        ('B', ordered, 'completed', False, 'cedar', 'debt', 'store', 45),
        ('C', ordered, 'returned', False, 'linden', 'debt', 'store', 25),
        ('D', ordered, 'completed', False, 'aspen', 'debt', 'store', 35),
        ('E', ordered, 'completed', True, None, 'debt', 'store', 20),
        ('F', ordered, 'cancelled', False, 'aspen', 'debt', 'store', 50),
        ('G', ordered, 'completed', False, 'aspen', 'cod', 'store', 60),
        ('H', ordered, 'completed', False, 'aspen', 'debt', 'Shopee', 70),
    ], columns=['order_id', 'd', 'status', 'walk_in', 'ckey', 'pmc', 'channel', 'order_total'])
    orders['counted'] = ~orders['status'].isin(['cancelled', 'returned'])
    orders['payment_method'], orders['hour'], orders['debt_left'] = orders['pmc'], None, None
    orders['debt'], orders['market'] = orders['pmc'].eq('debt'), orders['channel'].eq('Shopee')
    payments = pd.DataFrame([('A', ordered, 20), ('C', ordered, 5), ('D', ordered, 35)],
                            columns=['order_id', 'd', 'amount'])
    lines = orders[['order_id']].assign(ik='fictional_tea', item_name='Trà Lam', qty=1, qty_base=1,
        amount=orders['order_total'], service=False).merge(orders.drop(columns=['order_total']), on='order_id')
    customers = pd.DataFrame([('cedar', 'Khách Sen'), ('linden', 'Khách Liễu'), ('aspen', 'Khách Thông')], columns=['ckey', 'label'])
    path = tmp_path/(business+'.sem.duckdb')
    write_tables(path, orders, lines, pd.DataFrame([('fictional_tea', 'Trà Lam')], columns=['ik', 'label']), customers, payments)
    con = connect_ro(path)
    try:semantic_profile = make_profile(con, True, True, False, day-dt.timedelta(days=10), day+dt.timedelta(days=5))
    finally:con.close()
    semantic_profile['source_bindings'] = profile['source_bindings']
    sem = Semantic(biz=business, path=path, status='ok', roles={}, checks=[], data_min=day-dt.timedelta(days=10),
        data_end=day+dt.timedelta(days=5), coded_items=False, coded_customers=False, has_customers=True,
        no_items=False, profile=semantic_profile)
    split = tmp_path/'split';split.mkdir()
    rulebook = next(parent/'data/train/rulebook.md' for parent in Path(__file__).resolve().parents
                    if (parent/'data/train/rulebook.md').is_file())
    shutil.copyfile(rulebook, split/'rulebook.md')
    (split/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n'
                                      +f'{as_of},{day.isoweekday()},1,1,2038,false,\n')
    llm = FakeLLM(raise_exc=AssertionError('closed courtesy proof must not sample'))
    pipe = PlanPipeline(split, {}, tmp_path, llm, ExamplePool([]))
    pipe._sems[business] = sem, NameIndex.from_semantic(sem)
    query = {'id': 'fictional_courtesy_count', 'business_id': business, 'as_of_date': as_of, 'question': 'Cho hỏi '+body}
    result = pipe.solve(query, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    assert result['prediction'] == {'type': 'number', 'answer': 2}
    assert result['status'] == 'source_plan' and llm.calls == 0
