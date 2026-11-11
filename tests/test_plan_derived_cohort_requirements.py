"""Derived cohorts need their attributes, not an unrelated catalog group column."""
import csv
import json
from pathlib import Path
import shutil

import pytest

from src.agent.data_layer import build_business_db
from src.plan.engine import evaluate
from src.plan.examples import ExamplePool
from src.plan.names import NameIndex
from src.plan.periods import load_calendar
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.semantic import build_semantic
from src.plan.source_facts import requested_source_facts, verify_source_fact
from tests.conftest import _write_calendar


ROOT = Path(__file__).resolve().parents[1]
README = '''# Fictional formulation shop
## File
- `sales.csv`
- `catalog.csv`
## Cột trong `sales.csv`
- **order_id**: mã đơn
- **ordered_at**: ngày bán
- **item_id**: mã hàng
- **item_name**: tên hàng
- **qty**: số lượng
- **unit**: đơn vị tính
- **amount**: thành tiền sau giảm
- **status_raw**: trạng thái đơn
## Cột trong `catalog.csv`
- **item_id**: mã hàng
- **item_name**: tên hàng
- **base_unit**: đơn vị cơ bản
- **rx**: thuốc kê đơn
- **ingredient**: hoạt chất của thuốc
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- catalog.csv là danh mục thuốc; rx đúng đánh dấu thuốc kê đơn. Mọi sản phẩm còn lại là hàng không kê đơn.
'''
RX_PLAN = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2026-06'},
           'where': [{'field': 'rx', 'value': False}]}
COHORT_QUESTION = 'Tính tiền bán tháng 6/2026 của tất cả sản phẩm ngoài nhóm được đánh dấu kê đơn?'


class AuthoredPlan:
    """Script only the external planner; execute all source and query code normally."""
    def __init__(self, plan):
        self.plan = plan

    def chat(self, messages, **kwargs):
        return {'content': json.dumps(self.plan, ensure_ascii=False), 'finish_reason': 'stop',
                'prompt_tokens': 1, 'completion_tokens': 1, 'latency_s': 0}


@pytest.fixture(scope='module')
def cohort_sources(tmp_path_factory):
    work = tmp_path_factory.mktemp('derived_cohort')
    split = work / 'split'
    split.mkdir()
    _write_calendar(split / 'calendar.csv')
    shutil.copyfile(ROOT / 'data/train/rulebook.md', split / 'rulebook.md')
    result = {}
    for mode in ['no_groups', 'groups', 'no_rx']:
        biz = 'fictional_cohort_' + mode
        directory = split / 'data' / biz
        directory.mkdir(parents=True)
        sales = [dict(order_id=order, ordered_at='2026-06-02', item_id=item, item_name=name,
                      qty=1, unit='viên', amount=amount, status_raw=status)
                 for order, item, name, amount, status in [
                     ('A', 'I1', 'Fictional Alpha', 13, 'hoàn thành'),
                     ('B', 'I2', 'Fictional Beta', 29, 'hoàn thành'),
                     ('C', 'I3', 'Fictional Gamma', 31, 'hoàn thành'),
                     ('X', 'I2', 'Fictional Beta', 1000, 'hủy')]]
        catalog = [dict(item_id=item, item_name=name, base_unit='viên', rx=rx, ingredient='Sigma')
                   for item, name, rx in [('I1', 'Fictional Alpha', True),
                                          ('I2', 'Fictional Beta', False),
                                          ('I3', 'Fictional Gamma', None)]]
        readme = README
        if mode == 'groups':
            for row in catalog:
                row['item_group'] = 'Được chọn' if row['item_id'] == 'I2' else 'Khác'
            readme = readme.replace('- **ingredient**:', '- **item_group**: nhóm hàng\n- **ingredient**:')
        elif mode == 'no_rx':
            for row in catalog:
                del row['rx']
            readme = '\n'.join(line for line in readme.splitlines() if '**rx**' not in line and 'rx đúng' not in line)
        for filename, rows in [('sales.csv', sales), ('catalog.csv', catalog)]:
            with (directory / filename).open('w', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        (directory / 'README.md').write_text(readme)
        db = build_business_db(directory, work / 'raw', split / 'calendar.csv')
        sem = build_semantic(biz, db, readme, work / 'semantic')
        assert sem.status == 'ok', sem.checks
        result[mode] = (biz, db, sem, readme)
    return split, result


def solve(cohort_sources, question, plan=RX_PLAN, mode='no_groups'):
    split, sources = cohort_sources
    biz, db, sem, _ = sources[mode]
    pipe = PlanPipeline(split, {biz: db}, sem.path.parent, AuthoredPlan(plan), ExamplePool([]))
    cfg = PlanConfig(n_samples=2, n_examples=0, max_repairs=0, early_stop=False,
                     intent_checks=True, source_fact_checks=True, extended_tools=True, structured_output=True)
    return pipe.solve({'id': 'fictional_cohort_request', 'business_id': biz, 'question': question,
                       'as_of_date': '2026-06-30'}, cfg, {}, 2, 0)


def test_passive_cohort_reaches_the_existing_rx_query(cohort_sources):
    split, sources = cohort_sources
    _, _, sem, _ = sources['no_groups']
    # Raw rows B and C contribute 29 + 31; the cancelled 1000 row contributes nothing.
    assert evaluate(RX_PLAN, sem, NameIndex.from_semantic(sem), '2026-06-30',
                    load_calendar(str(split / 'calendar.csv'))) == {'type': 'number', 'answer': 60}
    record = solve(cohort_sources, COHORT_QUESTION)
    assert record['prediction'] == {'type': 'number', 'answer': 60}
    assert record['status'] == 'agree'
    assert not any(c['fact'] == 'item_group' for c in record['source_fact_certificates'])


@pytest.mark.parametrize('question', [
    'Tiền bán nhóm được lọc theo hoạt chất là bao nhiêu?',
    'Tiền bán nhóm sản phẩm được xác định theo số lượng là bao nhiêu?',
    'Nhóm khách được lựa chọn theo tổng chi tiêu mua bao nhiêu tiền?',
    'Khách hàng thuộc nhóm được chọn theo tổng chi tiêu mua bao nhiêu tiền?',
    'TIỀN BÁN NHÓM ĐƯỢC LỌC THEO HOẠT CHẤT LÀ BAO NHIÊU?',
    'Tien ban nhom duoc loc theo hoat chat la bao nhieu?',
    'Nhóm có cờ riêng bán bao nhiêu tiền?',
])
def test_relative_cohorts_do_not_require_stored_classifications(question):
    assert not {'item_group', 'customer_group'} & set(requested_source_facts(question))


@pytest.mark.parametrize('question,fact', [
    ('Doanh thu nhóm Chăm sóc và nhóm được đánh dấu kê đơn là bao nhiêu?', 'item_group'),
    ('Doanh thu nhóm được đánh dấu kê đơn và nhóm Chăm sóc là bao nhiêu?', 'item_group'),
    ('Doanh thu nhóm Chăm sóc và nhóm có cờ riêng là bao nhiêu?', 'item_group'),
    ('Nhóm khách sỉ và nhóm khách được chọn theo chi tiêu mua bao nhiêu?', 'customer_group'),
    ('Nhóm khách có từ 2 đơn và khách thuộc nhóm Đối tác mua bao nhiêu?', 'customer_group'),
])
def test_independent_literal_group_requirement_survives_each_relative_cohort(question, fact):
    assert requested_source_facts(question) == [fact]


@pytest.mark.parametrize('question,fact', [
    ('Doanh thu tháng 6/2026 của nhóm Chăm sóc là bao nhiêu?', 'item_group'),
    ('Doanh thu nhóm Chăm sóc và nhóm được đánh dấu kê đơn là bao nhiêu?', 'item_group'),
    ('Doanh thu nhóm có cờ riêng và nhóm Chăm sóc là bao nhiêu?', 'item_group'),
    ('Doanh thu nhóm khách sỉ và nhóm khách được chọn theo chi tiêu là bao nhiêu?', 'customer_group'),
])
def test_real_absent_literal_requirement_still_stops_an_unrelated_plan(cohort_sources, question, fact):
    record = solve(cohort_sources, question)
    assert record['prediction'] == {'type': 'unanswerable'}
    assert record['status'] == 'source_verified'
    assert any(c['fact'] == fact and c['decision'] == 'absent' for c in record['source_fact_certificates'])


@pytest.mark.parametrize('label,expected', [('Được chọn', 29), ('Khác', 44)])
def test_recorded_literal_group_still_selects_its_own_rows(cohort_sources, label, expected):
    plan = {**RX_PLAN, 'where': [{'field': 'item_group', 'value': label}]}
    record = solve(cohort_sources, f'Doanh thu tháng 6/2026 của nhóm “{label}” là bao nhiêu?', plan, mode='groups')
    assert record['prediction'] == {'type': 'number', 'answer': expected}


def test_unsupported_cohort_attribute_does_not_acquire_a_group_absence_proof(cohort_sources):
    question = 'Tiền bán nhóm được phân loại theo độ tinh khiết cao là bao nhiêu?'
    _, sources = cohort_sources
    _, db, sem, readme = sources['no_groups']
    certificate = verify_source_fact(question, 'item_group', db_path=db, readme_text=readme, profile=sem.profile)
    assert certificate['decision'] == 'unbound'
    record = solve(cohort_sources, question, {'type': 'unsupported', 'reason': 'purity is not recorded'})
    assert record['prediction'] is None
    assert record['status'] != 'source_verified'


def test_missing_cohort_attribute_cannot_turn_a_selected_rx_plan_into_an_answer(cohort_sources):
    record = solve(cohort_sources, COHORT_QUESTION, mode='no_rx')
    assert record['prediction'] is None
    assert record['status'] != 'source_verified'


@pytest.mark.parametrize('question', [
    'Không cần nhóm hàng; doanh thu bao nhiêu?',
    'Ghi chú: nhóm hàng được lựa chọn; tổng doanh thu bao nhiêu?',
    'Không hỏi nhóm khách; tổng doanh thu bao nhiêu?',
])
def test_negated_and_incidental_group_mentions_remain_unbound(question):
    assert requested_source_facts(question) == []


def test_passive_word_does_not_erase_a_separate_medical_requirement(cohort_sources):
    question = 'Thuốc được kê đơn có an toàn cho bà bầu không?'
    record = solve(cohort_sources, question)
    assert record['prediction'] == {'type': 'unanswerable'}
    assert any(c['fact'] == 'medical_suitability' and c['decision'] == 'absent'
               for c in record['source_fact_certificates'])
