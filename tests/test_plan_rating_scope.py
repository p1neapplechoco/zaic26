"""Fictional2036 rating dependencies; quantitative agreement is not rating evidence."""
import json
import shutil
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pytest

from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.semantic import build_semantic
from src.plan.source_facts import verify_source_fact

ROOT = Path(__file__).resolve().parents[1]
Q = {"id": "fictional_rating_scope", "business_id": "fictional_rating_shop",
     "question": "Trong tháng 8/2036, sản phẩm nào ngon nhất?", "as_of_date": "2036-08-18"}
BASE = '''# Fictional shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên khách**: tên khách
- **Tên hàng**: tên hàng
- **Người bán**: nhân viên bán hàng
- **Nhà cung cấp**: nhà cung cấp
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm
## Quy ước
- Dữ liệu có đến hết 31/08/2036.
'''
ROWS = [dict(zip(['Mã đơn', 'Ngày bán', 'Tên khách', 'Tên hàng', 'Người bán', 'Nhà cung cấp',
                  'Số lượng', 'Thành tiền'], row)) for row in [
    ('A', '01/08/2036', 'Vela', 'Nexa', 'Lira', 'Selo', 1, 42),
    ('B', '02/08/2036', 'Ivo', 'Vero', 'Mora', 'Talo', 1, 18)]]
RATINGS = [
    ('staff_rating', 'Trong tháng 8/2036, nhân viên nào phục vụ khách thân thiện nhất?'),
    ('staff_rating', 'Tháng 8/2036, ai là thợ nhiệt tình nhất?'),
    ('customer_rating', 'Khách hàng trung thực nhất là ai?'),
    ('supplier_rating', 'Trong tháng 8/2036, nhà cung cấp uy tín của cửa hàng là ai?'),
    ('item_rating', Q['question']),
]
PROXY = {'type': 'string', 'measure': 'revenue', 'period': {'kind': 'this_month'},
         'by': 'item', 'pick': {'k': 1, 'output': 'key'}}


def reply(plan):
    return '```json\n' + json.dumps(plan) + '\n```'


@pytest.fixture
def tiny_source(tmp_path_factory):
    """Real source cache with a fictional2036 calendar, scoped to this module."""
    import pandas as pd
    from src.agent.data_layer import build_business_db
    def make(biz, file, rows, readme):
        root = tmp_path_factory.mktemp(biz)
        folder = root/'data'/biz
        folder.mkdir(parents=True)
        pd.DataFrame(rows).to_csv(folder/file, index=False)
        (folder/'README.md').write_text(readme)
        days = [date(2036, 1, 1) + timedelta(days=n) for n in range(366)]
        calendar = root/'calendar.csv'
        calendar.write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n' +
            ''.join(f'{d},{d.isoweekday()},1,1,2036,false,\n' for d in days))
        return build_business_db(folder, root/'cache', calendar)
    return make


def source(tiny_source, *, opaque=False, present=False, extra=None):
    readme = BASE
    rows = [dict(row) for row in ROWS]
    if opaque:
        readme = readme.replace('## Quy ước', '- **Ghi chú**: ghi chú tự do\n## Quy ước')
        rows[0]['Ghi chú'] = 'service annotation whose meaning is not classified'
    if present:
        readme = readme.replace('## Quy ước', '- **Đánh giá sản phẩm**: đánh giá sản phẩm\n## Quy ước')
        rows[0]['Đánh giá sản phẩm'] = 'favourable recorded observation'
    if extra:
        column, description, value = extra
        readme = readme.replace('## Quy ước', f'- **{column}**: {description}\n## Quy ước')
        rows[0][column] = value
    db = tiny_source(Q['business_id'], 'sales.csv', rows, readme)
    return db, readme


@pytest.fixture
def rating_pipe(tiny_source, tmp_path):
    def make(llm, **kwargs):
        db, readme = source(tiny_source, **kwargs)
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


def configured(**kwargs):
    return PlanConfig(source_fact_checks=True, extended_tools=True, n_examples=0,
                      max_repairs=kwargs.pop('max_repairs', 0), **kwargs)


@pytest.mark.parametrize('fact,question', RATINGS)
def test_opaque_source_still_independently_proves_the_original_rating_request(tiny_source, fact, question):
    db, readme = source(tiny_source, opaque=True)
    cert = verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})
    assert cert['decision'] == 'unknown'
    assert cert.get('question_matches') is True
    assert cert['question_evidence'] and any(e['source'] == 'raw_inventory' for e in cert['source_evidence'])
    for span in cert['question_evidence']:
        assert question[span['start']:span['end']] == span['text']


@pytest.mark.parametrize('fact,question', RATINGS)
def test_unknown_rating_cannot_be_replaced_with_an_executable_revenue_ranking(
        rating_pipe, FakeLLM, fact, question):
    pipe = rating_pipe(FakeLLM([reply(PROXY)]), opaque=True)
    sample = pipe.run_sample({**Q, 'question': question}, 0, configured())
    assert sample['answer'] is None and sample['status'] == 'failed'
    assert sample['errors'] and sample['sql'] == []
    assert any(c['fact'] == fact and c.get('question_matches') is True
               for c in sample['source_fact_certificates'])


def test_recorded_raw_rating_does_not_make_a_financial_plan_consume_it(rating_pipe, FakeLLM):
    pipe = rating_pipe(FakeLLM([reply(PROXY)]), present=True)
    sample = pipe.run_sample(Q, 0, configured())
    assert sample['answer'] is None and sample['sql'] == []
    assert any(c['decision'] == 'present' for c in sample['source_fact_certificates'])


def test_rejected_proxy_never_reaches_the_evaluator(rating_pipe, FakeLLM, monkeypatch):
    import src.plan.pipeline as pipeline
    def forbidden(*args, **kwargs):
        raise AssertionError('quantitative proxy reached execution')
    monkeypatch.setattr(pipeline, 'evaluate', forbidden)
    pipe = rating_pipe(FakeLLM([reply(PROXY)]), opaque=True)
    assert pipe.run_sample(Q, 0, configured())['answer'] is None


def test_original_requirement_survives_parse_repair_and_changed_quantitative_measure(rating_pipe, FakeLLM):
    count = {**PROXY, 'measure': 'order_count'}
    pipe = rating_pipe(FakeLLM(['not JSON', reply(PROXY), reply(count)]), opaque=True)
    sample = pipe.run_sample(Q, 0, configured(max_repairs=2))
    assert sample['answer'] is None and len(sample['attempts']) == len(sample['errors']) == 3
    assert sample['sql'] == []


def test_wrapping_a_proxy_in_comparison_does_not_supply_the_rating_dependency(rating_pipe, FakeLLM):
    leaf = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}}
    wrapped = {**leaf, 'type': 'boolean', 'compare': {'kind': 'gt', 'other': leaf}}
    pipe = rating_pipe(FakeLLM([reply(wrapped)]), opaque=True)
    sample = pipe.run_sample(Q, 0, configured())
    assert sample['answer'] is None and sample['sql'] == []


def test_agreeing_quantitative_proxies_cannot_form_a_rating_prediction(rating_pipe, FakeLLM):
    pipe = rating_pipe(FakeLLM([reply(PROXY)]*2), opaque=True)
    rec = pipe.solve(Q, configured(), {}, 2, 0.6)
    assert rec['prediction'] is None and rec['status'] == 'all_failed'
    assert len(rec['samples']) == 2 and all(s['answer'] is None for s in rec['samples'])


@pytest.mark.parametrize('intent_checks', [False, True])
def test_new_source_guard_is_independent_of_intent_guard(rating_pipe, FakeLLM, intent_checks):
    pipe = rating_pipe(FakeLLM([reply(PROXY)]), opaque=True)
    sample = pipe.run_sample(Q, 0, configured(intent_checks=intent_checks))
    assert sample['answer'] is None and sample['sql'] == []


def test_disabled_source_flag_preserves_legacy_financial_answer(rating_pipe, FakeLLM):
    pipe = rating_pipe(FakeLLM([reply(PROXY)]), opaque=True)
    cfg = PlanConfig(source_fact_checks=False, extended_tools=True, n_examples=0, max_repairs=0)
    sample = pipe.run_sample(Q, 0, cfg)
    assert sample['answer'] == {'type': 'string', 'answer': 'Nexa'}
    assert sample['source_fact_certificates'] == []


def test_bound_closed_rating_absence_still_returns_ua_before_sampling(rating_pipe, FakeLLM):
    pipe = rating_pipe(FakeLLM(raise_exc=AssertionError('proven absence needs no model')))
    rec = pipe.solve(Q, configured(), {}, 2, 0.6)
    assert rec['prediction'] == {'type': 'unanswerable'} and rec['status'] == 'source_verified'
    assert rec['samples'] == [] and rec['source_fact_certificates'][0].get('question_matches') is True


def test_explicit_fact_plan_still_needs_independent_source_absence(rating_pipe, FakeLLM):
    pipe = rating_pipe(FakeLLM([reply({'type': 'unanswerable', 'fact': 'item_rating'})]), opaque=True)
    sample = pipe.run_sample(Q, 0, configured())
    assert sample['answer'] is None and sample['source_fact_certificates'][0]['decision'] == 'unknown'


@pytest.mark.parametrize('question', [
    'Trong tháng 8/2036, sản phẩm nào ngon nhất tính theo doanh thu?',
    'Cụm sản phẩm ngon nhất có nghĩa là gì?',
    'Sản phẩm ngon nhất là tên báo cáo nào?',
    'Nhân viên nào bán hàng khi khách thân thiện nhất đến?',
    'Không hỏi sản phẩm nào ngon nhất, chỉ hỏi doanh thu.',
    'Đừng chọn sản phẩm ngon nhất; chỉ tính doanh thu.',
    'Sản phẩm nào ngon nhất và doanh thu bao nhiêu?',
    'Mỗi nhân viên chọn sản phẩm nào ngon nhất?',
    '"Sản phẩm nào ngon nhất" là câu hỏi trong ghi chú?',
    'Sản phẩm ngon nhất được cập nhật ở đâu?',
    unicodedata.normalize('NFD', Q['question']),
])
def test_incidental_metric_defined_meta_compound_or_offset_failure_has_no_new_rating_proof(tiny_source, question):
    db, readme = source(tiny_source)
    fact = 'staff_rating' if question.startswith('Nhân viên') else 'item_rating'
    cert = verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})
    assert cert['decision'] in {'unbound', 'unknown'}
    assert cert.get('question_matches') is not True


@pytest.mark.parametrize('fact,question,column,description,value', [
    ('supplier_rating', 'Nhà cung cấp Uy Tín là ai?', 'Nhà cung cấp', 'nhà cung cấp', 'Uy Tín'),
    ('staff_rating', 'Nhân viên Thân Thiện Nhất là ai?', 'Người bán', 'nhân viên bán hàng', 'Thân Thiện Nhất'),
    ('item_rating', 'Sản phẩm Ngon Nhất là gì?', 'Tên hàng', 'tên hàng', 'Ngon Nhất'),
    ('customer_rating', 'Khách hàng Trung Thực Nhất là ai?', 'Tên khách', 'tên khách', 'Trung Thực Nhất'),
])
def test_literal_source_identities_cannot_authorize_a_rating_requirement(
        tiny_source, fact, question, column, description, value):
    db, readme = source(tiny_source, extra=(column, description, value))
    cert = verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})
    assert cert['decision'] in {'unbound', 'unknown'} and cert.get('question_matches') is not True


@pytest.mark.parametrize('change', ['source_error', 'missing_db', 'stale_contract'])
def test_early_lexical_question_evidence_is_not_post_mask_source_binding(tiny_source, change):
    db, readme = source(tiny_source, opaque=True)
    profile = {'source_errors': ['unreadable']} if change == 'source_error' else {}
    if change == 'missing_db': db = db.with_name('absent.duckdb')
    if change == 'stale_contract': readme += '\nChanged contract.\n'
    cert = verify_source_fact(Q['question'], 'item_rating', db_path=db, readme_text=readme, profile=profile)
    assert cert['decision'] == 'unknown' and cert.get('question_matches') is not True


@pytest.mark.parametrize('question', [
    'Trong tháng 8/2036, sản phẩm nào có doanh thu cao nhất?',
    'Sản phẩm nào ngon nhất tính theo doanh thu?',
    'Khách trung thành nhất là ai?',
    'Thợ chăm chỉ nhất là ai?',
    'Nhà cung cấp chính là ai?',
])
def test_metric_explicit_and_policy_rankings_acquire_no_new_rating_rejection(rating_pipe, FakeLLM, question):
    pipe = rating_pipe(FakeLLM([reply(PROXY)]), opaque=True)
    sample = pipe.run_sample({**Q, 'question': question}, 0, configured())
    assert sample['answer'] == {'type': 'string', 'answer': 'Nexa'}


@pytest.mark.parametrize('question', [
    'Nhân viên nào có tay nghề cao nhất?',
    'Ai là người lành nghề nhất trong đội nhân viên?',
    'Người thành thạo nhất trong số thợ là ai?',
    'Dùng số liệu để tìm thợ lành nghề nhất?',
])
def test_explicit_skill_frames_keep_the_same_rating_subject(tiny_source, question):
    db, readme = source(tiny_source, opaque=True)
    cert = verify_source_fact(question, 'staff_rating', db_path=db, readme_text=readme, profile={})
    assert cert['decision'] == 'unknown' and cert.get('question_matches') is True


@pytest.mark.parametrize('fact,question', [
    ('staff_rating', 'Đánh giá nhân viên là gì?'),
    ('item_rating', 'Đánh giá sản phẩm?'),
    ('customer_rating', 'Customer rating?'),
    ('supplier_rating', 'What is supplier rating?'),
    ('staff_rating', 'Cho biết đánh giá nhân viên là gì?'),
    ('staff_rating', 'Đừng số liệu để tìm thợ lành nghề nhất?'),
    ('staff_rating', 'Dung so lieu de tim tho lanh nghe nhat?'),
])
def test_nominal_definition_or_ambiguous_use_prefix_cannot_prove_a_rating_request(tiny_source, fact, question):
    db, readme = source(tiny_source)
    cert = verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})
    assert cert['decision'] in {'unbound', 'unknown'} and cert.get('question_matches') is not True


def test_direct_rating_attribute_lookup_retains_its_explicit_absence_contract(tiny_source):
    readme = BASE + '\nDữ liệu không ghi đánh giá nhân viên.\n'
    db = tiny_source(Q['business_id'], 'sales.csv', ROWS, readme)
    cert = verify_source_fact('Cho biết đánh giá nhân viên?', 'staff_rating',
                              db_path=db, readme_text=readme, profile={})
    assert cert['decision'] == 'absent' and cert.get('question_matches') is True
