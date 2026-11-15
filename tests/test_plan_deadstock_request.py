"""Fictional request ownership for the approved prior-sold, zero-sale item count."""
from copy import deepcopy
import datetime as dt
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from src.plan import rules, schema
from src.plan import intent
from src.plan.engine import evaluate
from src.plan.names import NameIndex, RAW
from src.plan.pipeline import ExamplePool, PlanConfig, PlanPipeline
from src.plan.semantic import Semantic, make_profile, write_tables

QUESTION = 'Trong tháng 3/2041, có bao nhiêu mặt hàng bị ế nhỉ?'
PERIOD = {'kind': 'month', 'month': '2041-03'}
LABEL = 'Mặt hàng không bán được trong kỳ (ế)'
ROW_SHA = 'd38f0b35fb9e5ac5e2eb8b76b6072bb4df1cd078f417463788618852d05ade57'


def rulebook(split='train'):
    split = 'public_test' if split == 'public' else split
    return next((p/'data'/split/'rulebook.md').read_text(encoding='utf-8')
                for p in Path(__file__).resolve().parents if (p/'data'/split/'rulebook.md').is_file())


def test_closed_request_helper_exists():
    assert importlib.util.find_spec('src.plan.deadstock_request') is not None, 'deadstock request proof is missing'


@pytest.fixture
def helper():
    return importlib.import_module('src.plan.deadstock_request')


def bindings():
    return [{'table': 'fictional_sales', 'roles': {'ID': 'order_id', 'Date': 'ordered_at', 'Item': 'item_name'},
             'source_identities': [{'identity': 'fictional_sales.csv', 'declared': 'fictional_sales.csv',
                                    'extracted': 'fictional_sales.csv', 'transform': 'exact'}]}]


@pytest.fixture
def source():
    names = NameIndex({role: [] for role in {*RAW, 'item', 'customer', 'job', 'payment_method'}}, set(), set())
    names.pairs['item'] = [('Hàng Lam', 'lam')]
    return names, {'measures': ['order_count'], 'fields': ['item'], 'source_bindings': bindings()}


def owned(helper, source, question=QUESTION, **kwargs):
    return helper.evidence(question, *source, policy=helper.policy(rulebook()), **kwargs)


def expected(period=PERIOD):
    return {'type': 'number', 'measure': 'order_count', 'period': deepcopy(period), 'where': [],
            'args': {'sold_before': True}, 'by': 'item', 'having': {'op': 'eq', 'value': 0},
            'pick': {'output': 'count'}}


@pytest.mark.parametrize('split', ['train', 'public'])
def test_policy_binds_exact_approved_definition_and_full_book(helper, split):
    text = rulebook(split); policy = helper.policy(text)
    assert policy['source'] == 'rulebook' and policy['section'] == rules.S5 and policy['row'] == LABEL
    assert policy['h12'] == ROW_SHA[:12] and policy['sha256'] == ROW_SHA
    assert policy['rulebook_sha256'] == hashlib.sha256(text.encode()).hexdigest()
    assert set(policy['guards']) == set(rules.MEASURE_RULES['order_count'])
    assert all(h in rules._accepted()[ref] for ref, h in policy['guards'].items())


@pytest.mark.parametrize('damage', ['definition', 'missing', 'duplicate', 'count_rule', 'item_rule', 'time_rule', 'global_rule'])
def test_policy_refuses_changed_definition_or_any_required_guard(helper, damage):
    text = rulebook()
    if damage == 'definition': text = text.replace('**đã từng bán trước kỳ**', '**có trong danh mục**')
    elif damage == 'missing': text = '\n'.join(line for line in text.splitlines() if not line.startswith('| '+LABEL+' |'))
    elif damage == 'duplicate': text += '\n## Fictional duplicate\n| '+LABEL+' | anything |\n'
    else:
        ref = {'count_rule': rules._r(rules.S1, 'Số đơn'), 'item_rule': rules._r(rules.S3, 'Mặt hàng'),
               'time_rule': rules._r(rules.S2, 'Tháng M/Y'), 'global_rule': rules._r(rules.S8, 'Ngày không ghi năm')}[damage]
        section, row = ref.split(rules.SEP)
        old = rules.parse_rulebook(text)[section]['rows'][row]['text']
        text = text.replace('| '+row+' | '+old+' |', '| '+row+' | fictional changed rule |')
    assert helper.policy(text) is None


@pytest.mark.parametrize('question,period', [
    (QUESTION, PERIOD),
    ('Tháng 03 năm 2041 có bao nhiêu sản phẩm không bán được?', PERIOD),
    ('Có bao nhiêu mặt hàng ế trong tháng 3/2041?', PERIOD),
    ('Số mặt hàng không bán được trong tháng 3/2041 là bao nhiêu?', PERIOD),
    ('Đếm số mặt hàng bị ế trong tháng 3/2041.', PERIOD),
    ('Trong giai đoạn từ 10/03/2041 đến hết 20/03/2041, bao nhiêu mặt hàng bị ế nhỉ?',
     {'kind': 'range', 'from': '2041-03-10', 'to': '2041-03-20'}),
    ('Bao nhiêu sản phẩm không bán được trong từ 10/3/2041 đến 20/3/2041?',
     {'kind': 'range', 'from': '2041-03-10', 'to': '2041-03-20'}),
])
def test_full_count_sentence_owns_population_zero_sales_period_and_output(helper, source, question, period):
    contract = owned(helper, source, question); proof = contract['deadstock_request']
    assert proof['population'] == 'previously_sold_items' and proof['zero_sales'] is True and proof['output'] == 'count'
    assert proof['period'] == period and contract['origin'] == proof['origin'] == 'deterministic'
    assert helper.source_plan(question, source[0], contract) == expected(period)
    assert helper.check(expected(period), contract)[0]['state'] == 'match'
    assert contract['fields']['measure']['value'] == 'order_count'
    assert contract['fields']['grouping']['value'] == 'item'
    assert contract['fields']['output']['value'] == {'type': 'number', 'output': 'count'}
    assert contract['fields']['unit']['state'] == contract['fields']['comparison']['state'] == 'unknown'
    evidence = proof['evidence']
    assert any(e['source'] == 'semantic' for e in evidence)
    assert any(e['source'] == 'rulebook' and e['sha256'] == ROW_SHA for e in evidence)
    for e in (e for e in evidence if e['source'] == 'question'):
        assert question[e['start']:e['end']] == e['text']


@pytest.mark.parametrize('question', [
    QUESTION.replace('ế', 'e'), QUESTION.replace('ế', 'é'), QUESTION.replace('ế', 'ề'),
    QUESTION.replace('ế', 'không ế'), QUESTION.replace('ế', 'không phải ế'),
    QUESTION.replace('mặt hàng', 'Hàng Lam'), QUESTION.replace('mặt hàng', 'mặt hàng Hàng Lam'),
    QUESTION.replace('mặt hàng', 'mặt hàng còn tồn kho'), QUESTION.replace('mặt hàng', 'mặt hàng đã nhập'),
    QUESTION.replace('bao nhiêu', 'những'), QUESTION.replace('bao nhiêu', 'top 3'),
    QUESTION.replace('bị ế', 'bán chạy nhất'), QUESTION.replace('bị ế', 'không bàn được'),
    QUESTION.replace('3/2041', '3'), QUESTION.replace('3/2041', '3/41'),
    QUESTION.replace('3/2041', '3/2041 và tháng 4/2041'),
    QUESTION.replace(' nhỉ?', ' và tổng doanh thu là bao nhiêu?'),
    'Không '+QUESTION, 'Ghi chú: '+QUESTION, '“'+QUESTION+'”',
    'Trong từ 31/02/2041 đến 20/03/2041, bao nhiêu mặt hàng ế?',
    'Trong từ 20/03/2041 đến 10/03/2041, bao nhiêu mặt hàng ế?',
    'Trong từ 10/03 đến 20/03/2041, bao nhiêu mặt hàng ế?',
])
def test_unowned_scope_operator_period_or_output_is_unknown(helper, source, question):
    assert owned(helper, source, question) is None


@pytest.mark.parametrize('damage', ['measure', 'field', 'binding', 'identity', 'date', 'item', 'error', 'unmatched', 'names'])
def test_healthy_sales_bindings_are_required_without_inventory_or_quantity_assumptions(helper, source, damage):
    names, profile = source
    if damage == 'measure': profile['measures'] = ['qty']
    elif damage == 'field': profile['fields'] = []
    elif damage == 'binding': profile['source_bindings'] = []
    elif damage == 'identity': profile['source_bindings'][0]['source_identities'][0].pop('declared')
    elif damage == 'date': profile['source_bindings'][0]['roles'].pop('Date')
    elif damage == 'item': profile['source_bindings'][0]['roles'].pop('Item')
    elif damage == 'error': profile['source_errors'] = [{'family': 'sales'}]
    elif damage == 'unmatched': profile['unmatched_declared_sources'] = ['missing.csv']
    else: names = None
    assert owned(helper, (names, profile)) is None


def test_no_policy_or_forged_policy_does_not_authorize_evidence(helper, source):
    assert helper.evidence(QUESTION, *source) is None
    forged = helper.policy(rulebook()); forged['sha256'] = '0'*64
    assert helper.evidence(QUESTION, *source, policy=forged) is None


@pytest.mark.parametrize('mutation', ['measure', 'by', 'population', 'args', 'having', 'pick', 'filter',
    'period', 'compare', 'scalar', 'list', 'unanswerable', 'unsupported', 'stock', 'ordered'])
def test_exact_checker_rejects_other_populations_scopes_outputs_or_overrides(helper, source, mutation):
    contract = owned(helper, source); plan = expected()
    if mutation == 'measure': plan['measure'] = 'qty'
    elif mutation == 'by': plan['by'] = 'item_group'
    elif mutation == 'population': plan['args']['sold_before'] = False
    elif mutation == 'args': plan['args']['unit'] = 'cái'
    elif mutation == 'having': plan['having'] = {'op': 'gte', 'value': 0}
    elif mutation == 'pick': plan['pick'] = {'k': 2, 'output': 'key'}
    elif mutation == 'filter': plan['where'] = [{'field': 'item', 'value': 'Hàng Lam'}]
    elif mutation == 'period': plan['period']['month'] = '2041-04'
    elif mutation == 'compare': plan['compare'] = {'kind': 'diff', 'vs': 'previous'}
    elif mutation == 'scalar': plan.pop('by'); plan.pop('pick'); plan.pop('having')
    elif mutation in {'list', 'unanswerable', 'unsupported'}: plan = {'type': mutation}
    elif mutation == 'stock': plan['measure'] = 'stock'
    else: contract['ordered_clauses'] = {'origin': 'deterministic', 'items': []}
    assert helper.check(plan, contract)[0]['state'] == 'contradiction'


def test_validator_discards_model_namespace_and_rederives_question_source_and_policy(helper, source):
    original = owned(helper, source); forged = deepcopy(original); forged['origin'] = 'model'
    forged['deadstock_request']['period'] = {'kind': 'month', 'month': '2041-04'}
    checked = helper.validate_evidence(QUESTION, forged, names=source[0], profile=source[1], policy=helper.policy(rulebook()))
    assert checked['deadstock_request'] == original['deadstock_request'] and checked['origin'] == 'model'
    assert helper.source_plan(QUESTION, source[0], checked) is None
    rejected = helper.validate_evidence('Không '+QUESTION, forged, names=source[0], profile=source[1], policy=helper.policy(rulebook()))
    assert 'deadstock_request' not in rejected
    assert helper.source_plan('Không '+QUESTION, source[0], original) is None
    forged = deepcopy(original); forged['deadstock_request']['period']['month'] = '2041-04'
    assert helper.source_plan(QUESTION, source[0], forged) is None


@pytest.fixture
def prepared(tmp_path):
    def make(mode):
        rows = []
        def add(key, day, status, item, service=False):
            rows.append((key, pd.Timestamp(day), status, status in {'completed', 'shipping'}, item, service))
        for i, item in enumerate(['lam', 'may', 'nang', 'gio', 'suong']):
            add('P'+str(i), '2041-02-10', 'completed', item)
        if mode == 'empty_history': rows.clear()
        start, end = ('2041-03-10', '2041-03-20') if mode == 'range' else ('2041-03-01', '2041-03-31')
        if mode != 'full_zero':
            add('S', start, 'completed', 'may'); add('E', end, 'shipping', 'nang')
            add('NEW', '2041-03-15', 'completed', 'moi')
        add('AFTER', '2041-04-01', 'completed', 'gio')
        add('C', '2041-03-15', 'cancelled', 'lam'); add('R', '2041-03-15', 'returned', 'lam')
        add('HC', '2041-02-12', 'cancelled', 'huy'); add('HR', '2041-02-12', 'returned', 'tra')
        add('SERVICE', '2041-02-13', 'completed', 'dich_vu', True)
        lines = pd.DataFrame(rows, columns=['order_id', 'd', 'status', 'counted', 'ik', 'service'])
        lines = lines.assign(item_name=lines.ik.map(lambda k: 'Fictional '+k), amount=1)
        orders = lines[['order_id', 'd', 'status', 'counted']].copy()
        labels = [(key, 'Fictional '+key) for key in [*lines.ik.unique(), 'never_sold']]
        path = tmp_path/'fictional.sem.duckdb'
        write_tables(path, orders, lines, pd.DataFrame(labels, columns=['ik', 'label']), pd.DataFrame(columns=['ckey', 'label']))
        with duckdb.connect(str(path), read_only=True) as con:
            profile = make_profile(con, True, False, False, dt.date(2041, 2, 1), dt.date(2041, 4, 30))
        profile['source_bindings'] = bindings()
        sem = Semantic('fictional', path, 'ok', {}, [], dt.date(2041, 2, 1), dt.date(2041, 4, 30), False, False, False, False, profile)
        return sem, NameIndex.from_semantic(sem)
    return make


@pytest.mark.parametrize('mode,want', [('ordinary', 3), ('range', 3), ('full_zero', 5), ('empty_history', 0)])
def test_existing_executor_uses_only_prior_qualifying_items_and_inclusive_period(helper, prepared, mode, want):
    sem, names = prepared(mode)
    question = ('Trong giai đoạn từ 10/3/2041 đến hết 20/3/2041, bao nhiêu mặt hàng ế?'
                if mode == 'range' else QUESTION)
    contract = owned(helper, (names, sem.profile), question)
    plan = helper.source_plan(question, names, contract)
    schema.validate(plan, rules.enabled_measures(rulebook(), sem.profile))
    trace = []
    answer = evaluate(plan, sem, names, '2041-04-30', None, trace)
    assert answer == {'type': 'number', 'answer': want} and trace
    catalog_plan = deepcopy(plan); catalog_plan['args']['sold_before'] = False
    assert evaluate(catalog_plan, sem, names, '2041-04-30', None)['answer'] > want


def pipeline(tmp_path, prepared, llm, book=None):
    sem, names = prepared('ordinary')
    split = tmp_path/'split'; split.mkdir()
    (split/'rulebook.md').write_text(rulebook() if book is None else book, encoding='utf-8')
    (split/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n'
                                    '2041-04-30,2,1,1,2041,false,\n')
    pipe = PlanPipeline(split, {}, tmp_path, llm, ExamplePool([])); pipe._sems[sem.biz] = sem, names
    q = {'id': 'fictional_deadstock', 'business_id': sem.biz, 'question': QUESTION, 'as_of_date': '2041-04-30'}
    return pipe, q, sem, names


def test_pipeline_direct_count_needs_no_model_or_quantity_conversion(prepared, FakeLLM, tmp_path):
    llm = FakeLLM(raise_exc=AssertionError('a fully owned count must not sample'))
    pipe, q, sem, names = pipeline(tmp_path, prepared, llm)
    assert not getattr(names, 'quantity_unit_roles', {}).get('base')
    result = pipe.solve(q, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    assert result['status'] == 'source_plan' and result['prediction'] == {'type': 'number', 'answer': 3}
    assert result['source_plan']['plan'] == expected() and llm.calls == 0


@pytest.mark.parametrize('damage', ['changed', 'missing'])
def test_pipeline_changed_or_missing_policy_retains_legacy_unknown_behavior(helper, prepared, FakeLLM, tmp_path, damage):
    text = rulebook()
    if damage == 'changed': text = text.replace('**đã từng bán trước kỳ**', '**có trong danh mục**')
    else: text = '\n'.join(line for line in text.splitlines() if not line.startswith('| '+LABEL+' |'))
    llm = FakeLLM()
    pipe, q, sem, names = pipeline(tmp_path, prepared, llm, text)
    cfg = PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True, max_repairs=0)
    contract, _ = pipe._intent(q, cfg)
    assert 'deadstock_request' not in contract
    assert contract == intent.question_evidence(QUESTION, names, sem.profile, as_of=q['as_of_date'], calendar=pipe.cal)
    result = pipe.solve(q, cfg, {}, 1, .6)
    assert result['status'] != 'source_plan' and result['prediction'] is None and llm.calls > 0


def test_integrated_validator_ignores_model_namespace_and_model_supplied_policy(helper, source):
    forged = owned(helper, source); forged['origin'] = 'model'
    forged['deadstock_request']['period']['month'] = '2041-04'
    forged['deadstock_policy'] = helper.policy(rulebook())
    no_context = intent.validate_evidence(QUESTION, forged, origin='model', names=source[0], profile=source[1])
    assert 'deadstock_request' not in no_context
    checked = intent.validate_evidence(QUESTION, forged, origin='model', names=source[0], profile=source[1],
                                       deadstock_policy=helper.policy(rulebook()))
    assert checked['deadstock_request']['period'] == PERIOD and checked['origin'] == 'model'
    assert intent.source_plan(QUESTION, source[0], checked) is None
    rejected = intent.validate_evidence('Không '+QUESTION, forged, origin='model', names=source[0], profile=source[1],
                                        deadstock_policy=helper.policy(rulebook()))
    assert 'deadstock_request' not in rejected


def test_pipeline_model_extraction_and_repair_independently_enforce_population(helper, prepared, FakeLLM, tmp_path):
    forged = {'origin': 'model', 'fields': {}, 'deadstock_request': {'origin': 'deterministic', 'population': 'all_catalogue'}}
    wrong = expected(); wrong['args']['sold_before'] = False
    llm = FakeLLM([json.dumps(forged), '```json\n'+json.dumps(wrong)+'\n```'])
    pipe, q, sem, names = pipeline(tmp_path, prepared, llm)
    cfg = PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True, intent_source='model', max_repairs=0)
    contract, extraction = pipe._intent(q, cfg)
    assert contract['deadstock_request']['population'] == 'previously_sold_items' and extraction
    record = pipe.run_sample(q, 0, cfg, [], intent=contract)
    assert record['status'] == 'intent_conflict' and record['answer'] is None
    assert any(f['field'] == 'deadstock_request' and f['state'] == 'contradiction' and f['origin'] == 'deterministic'
               for f in record['intent_findings'])


def test_pipeline_unhealthy_sales_binding_cannot_acquire_new_proof(prepared, FakeLLM, tmp_path):
    llm = FakeLLM()
    pipe, q, sem, names = pipeline(tmp_path, prepared, llm)
    sem.profile['source_bindings'] = []
    cfg = PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True, max_repairs=0)
    assert 'deadstock_request' not in pipe._intent(q, cfg)[0]
    result = pipe.solve(q, cfg, {}, 1, .6)
    assert result['status'] != 'source_plan' and result['prediction'] is None


@pytest.mark.parametrize('prefix', ['giai đoạn', 'giai đoạn từ', 'từ'])
def test_explicit_range_prefixes_own_both_dates_and_preserve_literal_spans(helper, source, prefix):
    question = f'Trong {prefix} 03/04/2041 đến 09/04/2041, bao nhiêu mặt hàng bị ế nhỉ?'
    period = {'kind': 'range', 'from': '2041-04-03', 'to': '2041-04-09'}
    contract = owned(helper, source, question)
    assert contract is not None and contract['deadstock_request']['period'] == period
    assert helper.source_plan(question, source[0], contract) == expected(period)
    assert contract['deadstock_request']['population'] == 'previously_sold_items'
    assert contract['deadstock_request']['zero_sales'] is True
    spans = [e for e in contract['deadstock_request']['evidence'] if e['source'] == 'question']
    assert spans[0] == {'source': 'question', 'start': 0, 'end': len(question), 'text': question}
    assert spans[1]['text'] == f'{prefix} 03/04/2041 đến 09/04/2041'
    assert all(question[e['start']:e['end']] == e['text'] for e in spans)


@pytest.mark.parametrize('prefix', ['giai đoạn', 'giai đoạn từ', 'từ'])
@pytest.mark.parametrize('period', [
    '03/04/2041 đến', '09/04/2041 đến 03/04/2041',
    '03/04/2041 đến 09/04/2041 trừ 1', '03/04/2041 đến 09/04/2041 và tháng 5/2041',
])
def test_range_prefix_does_not_authorize_missing_reversed_or_compound_period(helper, source, prefix, period):
    question = f'Trong {prefix} {period}, bao nhiêu mặt hàng bị ế nhỉ?'
    assert owned(helper, source, question) is None


def test_range_without_from_word_retains_existing_inclusive_population_execution(helper, prepared):
    sem, names = prepared('range')
    question = 'Trong giai đoạn 10/3/2041 đến hết 20/3/2041, bao nhiêu mặt hàng ế?'
    contract = owned(helper, (names, sem.profile), question)
    assert contract is not None
    plan = helper.source_plan(question, names, contract)
    assert plan == expected({'kind': 'range', 'from': '2041-03-10', 'to': '2041-03-20'})
    assert evaluate(plan, sem, names, '2041-04-30', {}) == {'type': 'number', 'answer': 3}
