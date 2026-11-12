"""A status count cannot silently answer a question about a status reason."""
import shutil
from pathlib import Path

import pytest

from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.semantic import build_semantic
from tests.test_plan_rating_scope import BASE, Q, ROWS, configured, reply, tiny_source

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def rating_pipe(tiny_source, tmp_path):
    def make(llm, *, opaque=False, extra=None):
        readme = BASE.replace('## Quy ước', '- **Trạng thái**: trạng thái đơn hàng\n## Quy ước')
        rows = [{**row, 'Trạng thái': 'Hoàn thành'} for row in ROWS]
        rows += [{**ROWS[0], 'Mã đơn': 'R', 'Trạng thái': 'Trả hàng', 'Thành tiền': 5},
                 {**ROWS[1], 'Mã đơn': 'C', 'Trạng thái': 'Huỷ', 'Thành tiền': 7}]
        if opaque:
            readme = readme.replace('## Quy ước', '- **Ghi chú**: ghi chú tự do\n## Quy ước')
            rows[0]['Ghi chú'] = 'unclassified information'
        if extra:
            column, description, value = extra
            readme = readme.replace('## Quy ước', f'- **{column}**: {description}\n## Quy ước')
            rows[0][column] = value
        db = tiny_source(Q['business_id'], 'sales.csv', rows, readme)
        sem = build_semantic(Q['business_id'], db, readme, tmp_path/'semantic')
        assert sem.status == 'ok', sem.checks
        split = tmp_path/'split'
        (split/'data'/Q['business_id']).mkdir(parents=True)
        (split/'data'/Q['business_id']/'README.md').write_text(readme)
        shutil.copyfile(ROOT/'data/public_test/rulebook.md', split/'rulebook.md')
        shutil.copyfile(db.parent.parent/'calendar.csv', split/'calendar.csv')
        return PlanPipeline(split, {Q['business_id']: db}, sem.path.parent, llm,
                            ExamplePool.load(ROOT/'src/plan/examples.jsonl'))
    return make


CAUSES = [
    ('return_reason', 'Có bao nhiêu đơn trả hàng vì giao nhầm?', 'returned',
     ('Nguyên nhân trả', 'nguyên nhân trả hàng', 'damaged packaging')),
    ('cancellation_reason', 'Có bao nhiêu đơn hủy vì giao trễ?', 'cancelled',
     ('Lý do hủy', 'lý do hủy đơn', 'delivery delay')),
]


def count(status):
    return {'type': 'number', 'measure': 'status_count', 'args': {'status': status},
            'period': {'kind': 'this_month'}}


@pytest.mark.parametrize('fact,question,status,column', CAUSES)
@pytest.mark.parametrize('present', [False, True])
@pytest.mark.parametrize('intent_checks', [False, True])
def test_status_proxy_cannot_drop_a_bound_reason(
        rating_pipe, FakeLLM, fact, question, status, column, present, intent_checks):
    pipe = rating_pipe(FakeLLM([reply(count(status))]),
                       **({'extra': column} if present else {'opaque': True}))
    q = {**Q, 'question': question}
    cert, = pipe._source_preflight(q)
    assert cert['fact'] == fact and cert['decision'] == ('present' if present else 'unknown')
    assert cert['question_matches'] is True
    sample = pipe.run_sample(q, 0, configured(intent_checks=intent_checks))
    assert sample['answer'] is None
    assert sample['sql'] == []
    if not intent_checks:
        assert sample['attempts'][0]['source_requirement_findings'][0]['required_facts'] == [fact]
        assert any(c.get('question_matches') is True for c in sample['source_fact_certificates'])


def test_original_reason_survives_parse_repair(rating_pipe, FakeLLM):
    pipe = rating_pipe(FakeLLM(['not JSON', reply(count('returned'))]), opaque=True)
    sample = pipe.run_sample({**Q, 'question': CAUSES[0][1]}, 0, configured(max_repairs=1))
    assert sample['answer'] is None and sample['sql'] == []
    assert len(sample['attempts']) == 2


@pytest.mark.parametrize('status,question', [
    ('returned', 'Có bao nhiêu đơn trả hàng tháng này?'),
    ('cancelled', 'Có bao nhiêu đơn hủy tháng này?'),
])
def test_plain_status_counts_still_execute(rating_pipe, FakeLLM, status, question):
    pipe = rating_pipe(FakeLLM([reply(count(status))]), opaque=True)
    sample = pipe.run_sample({**Q, 'question': question}, 0, configured())
    assert sample['answer'] == {'type': 'number', 'answer': 1}


def test_disabled_source_checks_preserve_legacy_behavior(rating_pipe, FakeLLM):
    pipe = rating_pipe(FakeLLM([reply(count('returned'))]), opaque=True)
    sample = pipe.run_sample({**Q, 'question': CAUSES[0][1]}, 0,
        PlanConfig(source_fact_checks=False, extended_tools=True, n_examples=0, max_repairs=0))
    assert sample['answer'] == {'type': 'number', 'answer': 1}


def test_wallet_tender_does_not_become_a_return_reason(rating_pipe, FakeLLM):
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}}
    pipe = rating_pipe(FakeLLM([reply(plan)]), opaque=True)
    sample = pipe.run_sample({**Q, 'question': 'Doanh thu đơn trả ví điện tử tháng này?'},
                             0, configured())
    assert sample['answer'] == {'type': 'number', 'answer': 60}


def test_reason_words_inside_a_source_name_do_not_create_a_requirement(rating_pipe, FakeLLM):
    name = 'Trả vì lỗi đóng gói'
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'},
            'where': [{'field': 'item', 'op': 'eq', 'value': name}]}
    pipe = rating_pipe(FakeLLM([reply(plan)]), extra=('Tên hàng', 'tên hàng', name))
    q = {**Q, 'question': f'Doanh thu mặt hàng "{name}" tháng này?'}
    assert pipe._source_preflight(q)[0]['decision'] == 'unbound'
    sample = pipe.run_sample(q, 0, configured())
    assert sample['answer'] == {'type': 'number', 'answer': 42}


@pytest.mark.parametrize('context', ['present', 'opaque', 'closed'])
@pytest.mark.parametrize('question', [
    'Không xét việc trả hàng vì giao nhầm; doanh thu tháng này là bao nhiêu?',
    'Cột lý do trả hàng đã có sẵn; doanh thu tháng này là bao nhiêu?',
    'Lý do trả hàng đã có sẵn, doanh thu tháng này là bao nhiêu?',
    'Nguyên nhân trả hàng là hỏng bao bì, doanh thu tháng này là bao nhiêu?',
    'Chuỗi "trả hàng vì giao nhầm" xuất hiện trong ghi chú; doanh thu tháng này?',
])
def test_inactive_reason_is_not_a_dependency_or_absence_claim(
        rating_pipe, FakeLLM, context, question):
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}}
    options = ({'extra': CAUSES[0][3]} if context == 'present' else
               {'opaque': True} if context == 'opaque' else {})
    pipe = rating_pipe(FakeLLM([reply(plan)] * 2), **options)
    q = {**Q, 'question': question}
    cert, = pipe._source_preflight(q)
    assert cert['decision'] == 'unbound' and cert['question_matches'] is False
    record = pipe.solve(q, configured(), {}, 2, 0.6)
    assert record['prediction'] == {'type': 'number', 'answer': 60}


def test_quoted_reason_value_is_still_a_real_qualifier(rating_pipe, FakeLLM):
    pipe = rating_pipe(FakeLLM([reply(count('returned'))]), opaque=True)
    q = {**Q, 'question': 'Có mấy đơn trả hàng vì "giao nhầm"?'}
    assert pipe._source_preflight(q)[0]['question_matches'] is True
    assert pipe.run_sample(q, 0, configured())['answer'] is None


@pytest.mark.parametrize('context', ['present', 'opaque', 'closed'])
@pytest.mark.parametrize('question', [
    'Số đơn trả hàng vì giao nhầm là 3, doanh thu tháng này là bao nhiêu?',
    'Đã đếm số đơn trả hàng vì giao nhầm, doanh thu tháng này là bao nhiêu?',
    'Một máy bị trả hàng vì lỗi, doanh thu tháng này là bao nhiêu?',
    'Đêm qua khách trả hàng vì giao nhầm, doanh thu tháng này là bao nhiêu?',
])
def test_declarations_and_folded_query_words_cannot_bind_a_reason(
        rating_pipe, FakeLLM, context, question):
    options = ({'extra': CAUSES[0][3]} if context == 'present' else
               {'opaque': True} if context == 'opaque' else {})
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}}
    pipe = rating_pipe(FakeLLM([reply(plan)] * 2), **options)
    q = {**Q, 'question': question}
    cert, = pipe._source_preflight(q)
    assert cert['decision'] == 'unbound' and cert['question_matches'] is False
    assert pipe.solve(q, configured(), {}, 2, 0.6)['prediction'] == {'type': 'number', 'answer': 60}


@pytest.mark.parametrize('context', ['present', 'opaque', 'closed'])
@pytest.mark.parametrize('fact,question', [
    ('return_reason', 'ĐẾM số đơn trả hàng vì giao nhầm.'),
    ('cancellation_reason', 'TÍNH số đơn hủy vì giao trễ.'),
    ('return_reason', 'Số đơn trả hàng vì giao nhầm là bao nhiêu?'),
    ('cancellation_reason', 'Trong tháng 8/2036, có mấy đơn bị hủy vì giao trễ?'),
])
def test_closed_count_request_frames_keep_their_reason_requirement(
        rating_pipe, FakeLLM, context, fact, question):
    column = next(c for f, _, _, c in CAUSES if f == fact)
    options = ({'extra': column} if context == 'present' else
               {'opaque': True} if context == 'opaque' else {})
    pipe = rating_pipe(FakeLLM([]), **options)
    cert, = pipe._source_preflight({**Q, 'question': question})
    assert cert['decision'] == {'present': 'present', 'opaque': 'unknown', 'closed': 'absent'}[context]
    assert cert['question_matches'] is True and cert['request_evidence']


@pytest.mark.parametrize('question', [
    'Có bao nhiêu đơn trả hàng vì?',
    'Có máy đơn trả hàng vì giao nhầm?',
    'ĐÊM số đơn trả hàng vì giao nhầm.',
])
def test_incomplete_or_accent_conflicting_query_frames_stay_unbound(question):
    from src.plan.source_facts import _reason_request
    assert _reason_request(question, 'return_reason', question) == []


@pytest.mark.parametrize('context', ['present', 'opaque', 'closed'])
@pytest.mark.parametrize('fact,question', [
    ('return_reason', 'Không xét các đơn trả hàng vì giao nhầm, tổng doanh thu còn lại là bao nhiêu?'),
    ('cancellation_reason', 'Không xét các đơn hủy vì giao trễ, tổng doanh thu còn lại là bao nhiêu?'),
])
def test_excluded_reason_cohort_is_owned_by_remaining_revenue_request(
        rating_pipe, FakeLLM, context, fact, question):
    column = next(c for f, _, _, c in CAUSES if f == fact)
    options = ({'extra': column} if context == 'present' else
               {'opaque': True} if context == 'opaque' else {})
    pipe = rating_pipe(FakeLLM([]), **options)
    cert, = pipe._source_preflight({**Q, 'question': question})
    assert cert['question_matches'] is True
    assert cert['decision'] == {'present': 'present', 'opaque': 'unknown', 'closed': 'absent'}[context]
    assert cert['request_evidence']


@pytest.mark.parametrize('context', ['present', 'opaque', 'closed'])
@pytest.mark.parametrize('question', [
    'Không xét việc trả hàng vì giao nhầm, tổng doanh thu còn lại là bao nhiêu?',
    'Đã không xét các đơn trả hàng vì giao nhầm, tổng doanh thu còn lại là bao nhiêu?',
    'Không xét các đơn trả hàng vì giao nhầm, tổng doanh thu còn lại là 60.',
    'Không xét các đơn trả hàng vì giao nhầm, tổng doanh thu là bao nhiêu?',
    'Không xét các đơn trả hàng vì, tổng doanh thu còn lại là bao nhiêu?',
    'Không xét các đơn trả hàng vì giao nhầm, doanh thu còn lại đã được ghi nhận.',
    'Ghi chú: không xét các đơn trả hàng vì giao nhầm, tổng doanh thu còn lại là bao nhiêu?',
    'Không xét các đơn trả hàng vì giao nhầm; tổng doanh thu còn lại là bao nhiêu?',
])
def test_incomplete_declarative_or_meta_exclusions_do_not_prove_a_dependency(
        rating_pipe, FakeLLM, context, question):
    options = ({'extra': CAUSES[0][3]} if context == 'present' else
               {'opaque': True} if context == 'opaque' else {})
    pipe = rating_pipe(FakeLLM([]), **options)
    cert, = pipe._source_preflight({**Q, 'question': question})
    assert cert['decision'] == 'unbound' and cert['question_matches'] is False


@pytest.mark.parametrize('context', ['present', 'opaque'])
@pytest.mark.parametrize('intent_checks', [False, True])
def test_remaining_revenue_proxy_cannot_drop_a_bound_exclusion_reason(
        rating_pipe, FakeLLM, context, intent_checks):
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}}
    pipe = rating_pipe(FakeLLM([reply(plan)]), **({'extra': CAUSES[0][3]} if context == 'present' else {'opaque': True}))
    q = {**Q, 'question': 'Không xét các đơn trả hàng vì giao nhầm, tổng doanh thu còn lại là bao nhiêu?'}
    sample = pipe.run_sample(q, 0, configured(intent_checks=intent_checks))
    assert sample['answer'] is None and sample['sql'] == []
