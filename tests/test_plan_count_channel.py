"""Closed fictional count requests and source-bound channel pairs; no benchmark rows."""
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

AS_OF = '2044-10-12'
MONTH = {'kind': 'month', 'month': '2044-09'}
COUNT = 'Soos bill tháng 9/2044 là bn?'
CHANNEL = 'Tháng 9/2044, doanh thu các đơn bán qua điện thoại và các đơn bán tại quầy mỗi bên bao nhiêu?'


@pytest.fixture
def recorded():
    pairs = {role: [] for role in {*RAW, 'item', 'customer', 'job', 'payment_method'}}
    pairs['channel'] = [('phone', 'phone'), ('store', 'store'), ('tại quầy', 'store')]
    names = NameIndex(pairs, set(), set())
    names.staff_aliases = {}
    names.counter_channel = 'store'
    names.counter_channel_aliases = {'tai quay', 'quay'}
    profile = {'measures': ['order_count', 'revenue'], 'fields': ['channel'],
        'source_errors': [], 'unmatched_declared_sources': [], 'source_bindings': [
        {'table': 'sales', 'roles': {'Ref': 'order_id', 'Date': 'ordered_at', 'Gross': 'order_total', 'Via': 'channel'},
         'source_identities': [{'declared': 'sales.csv', 'extracted': 'sales.csv', 'identity': 'sales.csv', 'transform': 'exact'}]}]}
    return names, profile


def evidence(recorded, question):
    return intent.question_evidence(question, *recorded, as_of=AS_OF)


def count_plan(period=MONTH):
    return {'type': 'number', 'measure': 'order_count', 'period': period, 'where': []}


def channel_plan(first='phone', second='store', period=MONTH):
    return {'type': 'list', 'items': [{'type': 'number', 'measure': 'revenue', 'period': period,
        'where': [{'field': 'channel', 'value': key}]} for key in (first, second)]}


@pytest.mark.parametrize('question,period', [
    (COUNT, MONTH),
    ('Tháng 9/2044 có tổng cộng nhiêu ddown?', MONTH),
    ('Tính số bill tháng 9/2044.', MONTH),
    ('Hqua có bao nhiêu ddown?', {'kind': 'yesterday'}),
    ('Soos bill hôm qua là bn?', {'kind': 'yesterday'}),
])
def test_closed_count_preserves_original_spans_and_builds_existing_count_plan(recorded, question, period):
    proof = evidence(recorded, question)
    assert intent.source_plan(question, recorded[0], proof) == count_plan(period)
    assert proof['fields']['measure']['value'] == 'order_count'
    assert proof['fields']['output']['value'] == {'type': 'number', 'output': 'scalar'}
    for field in proof['fields'].values():
        for e in field['evidence']:
            if e['source'] == 'question': assert question[e['start']:e['end']] == e['text']
    for wrong in ['revenue', 'avg_order_value']:
        assert any(f['state'] == 'contradiction' for f in intent.check_intent(count_plan(period) | {'measure': wrong}, proof))


@pytest.mark.parametrize('question', [
    'Giải thích cụm số bill tháng 9/2044 là bn?', 'Đừng tính số bill tháng 9/2044.',
    'Chớ đếm số bill tháng 9/2044.', 'Cho biết "số bill" tháng 9/2044.',
    'Số bill tháng 9/2044 theo từng ngày là bao nhiêu?', 'Trung bình số bill mỗi ngày tháng 9/2044?',
    'Số bill tháng 9/2044 và doanh thu là bao nhiêu?', 'Số bill tháng 9/2044 hoặc tháng trước là bao nhiêu?',
    'Số bill tháng 9/2044 là bao nhiêu phần trăm?', 'Số bill tháng 9/2044 lập bảng theo khách?',
    'Số bill chưa thanh toán tháng 9/2044 là bao nhiêu?', 'Số bill tháng 9/2044 từ 9 giờ đến 12 giờ?',
    'Có tổng cộng nhiều ddown tháng 9/2044?', 'Số bill là bn?',
])
def test_count_withholds_for_nonrequest_qualified_alternative_or_unproved_scope(recorded, question):
    assert intent.source_plan(question, recorded[0], evidence(recorded, question)) is None


@pytest.mark.parametrize('damage', ['missing_role', 'missing_aliases', 'source_error', 'no_date', 'identity', 'model_time', 'time_alias'])
def test_count_requires_complete_source_and_no_name_collision(recorded, damage):
    names, profile = deepcopy(recorded)
    q = COUNT
    if damage == 'missing_role': names.pairs.pop('ingredient')
    elif damage == 'missing_aliases': del names.staff_aliases
    elif damage == 'source_error': profile['source_errors'] = ['fictional unavailable source']
    elif damage == 'no_date': profile['source_bindings'][0]['roles'].pop('Date')
    elif damage == 'identity': names.pairs['item'].append(('Bill', 'fictional-item'))
    elif damage == 'model_time': names.pairs['model'].append(('T9/2044', 'fictional-model'));q = 'Số bill T9/2044 là bn?'
    else: names.pairs['customer'].append(('hôm qua', 'fictional-person'));q = 'Hqua có bao nhiêu ddown?'
    assert intent.source_plan(q, names, evidence((names, profile), q)) is None


@pytest.mark.parametrize('question,keys', [
    (CHANNEL, ('phone', 'store')),
    ('So doanh thu các đơn bán tại quầy với doanh thu các đơn bán qua điện thoại tháng 9/2044: mỗi bên bao nhiêu nhỉ?', ('store', 'phone')),
    ('Doanh thu qua điện thoại và tại quầy tháng 9/2044 lần lượt là bao nhiêu?', ('phone', 'store')),
])
def test_closed_channel_pair_owns_original_operand_order(recorded, question, keys):
    proof = evidence(recorded, question)
    expected = channel_plan(*keys)
    assert intent.source_plan(question, recorded[0], proof) == expected
    assert not any(f['state'] == 'contradiction' for f in intent.check_intent(expected, proof, as_of=AS_OF))
    assert not check_scope(expected, question, recorded[0], deterministic_intent=proof)
    reversed_plan = channel_plan(*reversed(keys))
    assert any(f['state'] == 'contradiction' for f in intent.check_intent(reversed_plan, proof, as_of=AS_OF))
    table = {'type': 'table', 'measure': 'revenue', 'period': MONTH, 'by': 'channel'}
    assert any(f['state'] == 'contradiction' for f in intent.check_intent(table, proof, as_of=AS_OF))


@pytest.mark.parametrize('question', [
    'Doanh thu qua điện thoại và tại quầy tháng 9/2044 lập bảng theo kênh?',
    'Doanh thu qua điện thoại và tại quầy tháng 9/2044 chênh lệch bao nhiêu?',
    'Doanh thu qua điện thoại với tại quầy tháng 9/2044 cao hơn bao nhiêu phần trăm?',
    'Giải thích câu doanh thu qua điện thoại và tại quầy tháng 9/2044 mỗi bên bao nhiêu?',
    'Đừng tính doanh thu qua điện thoại và tại quầy tháng 9/2044 mỗi bên bao nhiêu?',
    'Doanh thu qua "điện thoại" và tại quầy tháng 9/2044 mỗi bên bao nhiêu?',
    'Doanh thu qua điện thoại hoặc tại quầy tháng 9/2044 mỗi bên bao nhiêu?',
    'Doanh thu qua điện thoại và tại quầy tháng 9/2044 mỗi giờ mỗi bên bao nhiêu?',
    'Doanh thu qua điện thoại và tại quầy tháng 9/2044, tháng trước mỗi bên bao nhiêu?',
])
def test_channel_pair_withholds_for_nonordered_or_other_operation(recorded, question):
    assert intent.source_plan(question, recorded[0], evidence(recorded, question)) is None


@pytest.mark.parametrize('damage', ['missing_role', 'unbound', 'missing_channel', 'ambiguous_alias', 'literal', 'no_counter'])
def test_channel_pair_requires_unique_source_roles_and_aliases(recorded, damage):
    names, profile = deepcopy(recorded)
    if damage == 'missing_role': names.pairs.pop('ingredient')
    elif damage == 'unbound': profile['source_bindings'][0]['source_identities'] = [{}]
    elif damage == 'missing_channel': names.pairs['channel'] = [('store', 'store')]
    elif damage == 'ambiguous_alias': names.pairs['channel'].append(('điện thoại', 'another-channel'))
    elif damage == 'literal': names.pairs['item'].append(('điện thoại', 'fictional-item'))
    else: names.counter_channel = None;names.pairs['channel'].remove(('tại quầy', 'store'))
    assert intent.source_plan(CHANNEL, names, evidence((names, profile), CHANNEL)) is None


def test_model_cannot_forge_new_closed_proof_and_valid_original_is_recomputed(recorded):
    for q in [COUNT, CHANNEL]:
        proof = evidence(recorded, q)
        rebuilt = intent.validate_evidence(q, proof, origin='model', names=recorded[0], profile=recorded[1], as_of=AS_OF)
        assert rebuilt['fields']['output']['state'] == 'known'
        unrelated = intent.validate_evidence('Giải thích dữ liệu.', proof, origin='model', names=recorded[0], profile=recorded[1], as_of=AS_OF)
        assert unrelated['fields']['output']['state'] == 'unknown'


def test_pipeline_repairs_wrong_count_and_executes_ordered_channels(tmp_path, FakeLLM):
    source = tmp_path / 'data' / 'fictional_counter'
    source.mkdir(parents=True)
    pd.DataFrame([{'Mã đơn': ref, 'Ngày bán': '2044-09-15', 'Tên hàng': 'Bút tre', 'Số lượng': 1,
                   'Thành tiền': value, 'Kênh bán': channel} for ref, value, channel in
                  [('A', 120, 'phone'), ('B', 330, 'store'), ('C', 70, 'phone')]]).to_csv(source / 'sales.csv', index=False)
    readme = '''# Fictional counter
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng bán
- **Thành tiền**: thành tiền dòng
- **Kênh bán**: kênh bán
'''
    (source / 'README.md').write_text(readme)
    calendar = tmp_path / 'calendar.csv';days = pd.date_range('2044-09-01', '2044-10-31')
    pd.DataFrame({'date': days.strftime('%Y-%m-%d'), 'weekday': days.day_of_week + 1, 'holiday': ''}).to_csv(calendar, index=False)
    db = build_business_db(source, tmp_path / 'raw-cache', calendar)
    sem = build_semantic('fictional_counter', db, readme, tmp_path / 'semantic');names = NameIndex.from_semantic(sem)
    (tmp_path / 'rulebook.md').write_bytes(Path('data/train/rulebook.md').read_bytes())
    llm = FakeLLM([json.dumps(p) for p in [count_plan() | {'measure': 'revenue'}, count_plan()]])
    pipe = PlanPipeline(tmp_path, {sem.biz: db}, tmp_path, llm, ExamplePool([]));pipe._sems[sem.biz] = sem, names
    q = dict(id='fictional_request', business_id=sem.biz, question=COUNT, as_of_date=AS_OF)
    result = pipe.run_sample(q, 0, PlanConfig(intent_checks=True, extended_tools=True, max_repairs=1))
    assert result['answer'] == {'type': 'number', 'answer': 3}
    assert len(result['errors']) == 1 and 'intent contradiction' in result['errors'][0]
    calls = llm.calls
    direct = pipe.solve(q, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    assert direct['prediction'] == {'type': 'number', 'answer': 3} and direct['status'] == 'source_plan' and llm.calls == calls
    q['question'] = CHANNEL
    direct = pipe.solve(q, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    assert direct['prediction'] == {'type': 'list', 'answer': [190, 330]} and direct['status'] == 'source_plan' and llm.calls == calls


@pytest.mark.parametrize('question', [
    'Đêm số bill tháng 4/2049.', 'Tháng 4/2049 máy bill?',
    'Đem số bill tháng 4/2049.', 'Tình số bill tháng 4/2049.',
    'Sổ bill tháng 4/2049 là bn?', 'Cổ số bill tháng 4/2049 là bn?',
])
def test_closed_count_does_not_erase_distinct_accented_words(recorded, question):
    proof = evidence(recorded, question)
    assert intent.source_plan(question, recorded[0], proof) is None
    rebuilt = intent.validate_evidence(question, intent.unknown_contract('model'), origin='model',
        names=recorded[0], profile=recorded[1], as_of=AS_OF)
    assert rebuilt['fields']['output']['state'] == 'unknown'


@pytest.mark.parametrize('question', [
    'Đếm số bill tháng 4/2049.', 'Tháng 4/2049 mấy bill?',
    'Dem so bill tháng 4/2049.', 'Tính số bill tháng 4/2049.',
])
def test_closed_count_keeps_canonical_accented_and_ascii_requests(recorded, question):
    assert intent.source_plan(question, recorded[0], evidence(recorded, question)) == count_plan({'kind': 'month', 'month': '2049-04'})


@pytest.mark.parametrize('period', ['hôm qua', 'tháng 4/2049'])
def test_channel_period_cannot_split_a_longer_recorded_channel_identity(recorded, period):
    names, profile = deepcopy(recorded)
    names.pairs['channel'] = [('phone', 'phone'), ('tại quầy', 'tại quầy'), ('phone ' + period, 'long-channel')]
    names.counter_channel = None
    q = f'Doanh thu qua phone {period} và tại quầy mỗi bên bao nhiêu?'
    proof = evidence((names, profile), q)
    assert intent.source_plan(q, names, proof) is None
    rebuilt = intent.validate_evidence(q, intent.unknown_contract('model'), origin='model', names=names, profile=profile, as_of=AS_OF)
    assert rebuilt['fields']['output']['state'] == 'unknown'


@pytest.mark.parametrize('cue', ['mới bên', 'mọi loại', 'mỏi bên', 'lặn lượt', 'túng bên'])
def test_channel_pair_does_not_erase_raw_order_cue_meaning(recorded, cue):
    q = CHANNEL.replace('mỗi bên', cue)
    assert intent.source_plan(q, recorded[0], evidence(recorded, q)) is None


@pytest.mark.parametrize('question', [
    'Doanh thu các đơn bàn qua phone và các đơn bàn tại quầy tháng 4/2049 mỗi bên bao nhiêu?',
    'Doanh thu qua phone vá tại quầy tháng 4/2049 mỗi bên bao nhiêu?',
])
def test_channel_pair_requires_raw_ownership_of_the_entire_nonoperand_frame(recorded, question):
    names, profile = deepcopy(recorded)
    profile['fields'].append('table')
    profile['source_bindings'][0]['roles']['Seat'] = 'table'
    names.pairs['table'] = [('Bàn Mây', 'Bàn Mây')]
    assert intent.source_plan(question, names, evidence((names, profile), question)) is None


def test_channel_frame_validation_keeps_arbitrary_source_operand_accents(recorded):
    names, profile = deepcopy(recorded)
    names.pairs['channel'] = [('Điểm Mây', 'Điểm Mây'), ('Ngõ Vắng', 'Ngõ Vắng')]
    names.counter_channel = None
    q = 'Doanh thu qua Điểm Mây và tại Ngõ Vắng tháng 4/2049 mỗi bên bao nhiêu?'
    assert intent.source_plan(q, names, evidence((names, profile), q)) == channel_plan('Điểm Mây', 'Ngõ Vắng', {'kind': 'month', 'month': '2049-04'})
