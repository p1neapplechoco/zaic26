"""Fictional executor capability failures need original-question source proof."""
import json
import shutil
from pathlib import Path

import pytest

from src.plan.compiler import Unanswerable
from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.semantic import build_semantic

ROOT = Path(__file__).resolve().parents[1]
QUESTION = {"id": "fictional_ua_proof", "business_id": "fictional_shop",
            "question": "Tháng này doanh thu bao nhiêu?", "as_of_date": "2026-06-15"}
REVENUE = {"type": "number", "measure": "revenue", "period": {"kind": "this_month"}}
WRONG_CAPABILITY_PLANS = [
    {**REVENUE, "measure": "gross_profit"},
    {**REVENUE, "type": "table", "by": "model_line"},
    {**REVENUE, "measure": "expiring_value", "args": {"n": 7}},
]
README = '''# Fictional shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên khách**: tên khách
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
Dữ liệu không ghi địa chỉ khách hàng.
'''


def reply(plan):
    return '```json\n' + json.dumps(plan) + '\n```'


@pytest.fixture
def proof_pipe(tiny_source, tmp_path):
    """Real source→semantic→pipeline; only the external planner is scripted."""
    def make(llm, *, opaque=False):
        readme = README + ('\n## Cột trong `sales.csv`\n- **Ghi chú**: ghi chú tự do\n' if opaque else '')
        rows = [dict(zip(['Mã đơn', 'Ngày bán', 'Tên khách', 'Tên hàng', 'Số lượng', 'Thành tiền'], row))
                for row in [('A', '01/06/2026', 'Mira', 'Sổ', 1, 12),
                            ('B', '02/06/2026', 'Ivo', 'Bút', 1, 18)]]
        if opaque:
            rows[0]['Ghi chú'] = 'Mira ở Phố Mây; còn thông tin khác'
        db = tiny_source(QUESTION['business_id'], 'sales.csv', rows, readme)
        sem = build_semantic(QUESTION['business_id'], db, readme, tmp_path/'semantic')
        split = tmp_path/'split'
        (split/'data'/QUESTION['business_id']).mkdir(parents=True)
        (split/'data'/QUESTION['business_id']/'README.md').write_text(readme)
        for name in ['rulebook.md', 'calendar.csv']:
            shutil.copyfile(ROOT/'data/public_test'/name, split/name)
        return PlanPipeline(split, {QUESTION['business_id']: db}, sem.path.parent, llm,
                            ExamplePool.load(ROOT/'src/plan/examples.jsonl'))
    return make


def configured(*, max_repairs=1, **kwargs):
    return PlanConfig(source_fact_checks=True, extended_tools=True, n_examples=0, max_repairs=max_repairs, **kwargs)


@pytest.mark.parametrize('plan', WRONG_CAPABILITY_PLANS, ids=['wrong_measure', 'wrong_group', 'wrong_relation'])
def test_absent_selected_capability_repairs_to_existing_original_operation(proof_pipe, FakeLLM, plan):
    # Removing the proof gate makes the first wrong plan an answered UA, skipping repair.
    pipe = proof_pipe(FakeLLM([reply(plan), reply(REVENUE)]))
    sample = pipe.run_sample(QUESTION, 0, configured())
    assert sample['answer'] == {'type': 'number', 'answer': 30}
    assert len(sample['attempts']) == 2 and len(sample['errors']) == 1


@pytest.mark.parametrize('boundary', ['returned', 'exception'])
def test_unproven_executor_ua_cannot_form_a_prediction(proof_pipe, FakeLLM, monkeypatch, boundary):
    # Both evaluator return and fallback exception can otherwise vote as UA.
    if boundary == 'exception':
        import src.plan.pipeline as pipeline
        def unavailable(*args, **kwargs):
            raise Unanswerable('selected relation absent')
        monkeypatch.setattr(pipeline, 'evaluate', unavailable)
    pipe = proof_pipe(FakeLLM([reply(WRONG_CAPABILITY_PLANS[0])] * 2))
    record = pipe.solve(QUESTION, configured(max_repairs=0), {}, 2, 0.6)
    assert record['prediction'] is None and record['status'] == 'all_failed'
    assert all(s['answer'] is None and s['errors'] for s in record['samples'])


@pytest.mark.parametrize('boundary', ['returned', 'exception'])
def test_opaque_original_fact_never_authorizes_executor_ua(proof_pipe, FakeLLM, monkeypatch, boundary):
    if boundary == 'exception':
        import src.plan.pipeline as pipeline
        def unavailable(*args, **kwargs):
            raise Unanswerable('selected relation absent')
        monkeypatch.setattr(pipeline, 'evaluate', unavailable)
    pipe = proof_pipe(FakeLLM([reply(WRONG_CAPABILITY_PLANS[0])]), opaque=True)
    sample = pipe.run_sample({**QUESTION, 'question': 'Địa chỉ khách hàng?'}, 0, configured(max_repairs=0))
    assert sample['answer'] is None and sample['status'] == 'failed'
    assert sample['source_fact_certificates'][0]['decision'] == 'unknown'
    assert sample['source_fact_certificates'][0]['question_evidence']


def test_independent_absent_original_fact_can_authorize_executor_ua(proof_pipe, FakeLLM):
    # A selected measure alone is not proof; the real original source certificate is.
    pipe = proof_pipe(FakeLLM([reply(WRONG_CAPABILITY_PLANS[0])]))
    sample = pipe.run_sample({**QUESTION, 'question': 'Địa chỉ khách hàng?'}, 0, configured())
    assert sample['answer']['type'] == 'unanswerable'
    assert sample['source_fact_certificates']
    cert = sample['source_fact_certificates'][0]
    assert cert['fact'] == 'customer_address' and cert['decision'] == 'absent'
    assert cert['question_evidence'] and cert['source_evidence']


@pytest.mark.parametrize('boundary', ['returned', 'exception'])
def test_disabled_proof_gate_preserves_executor_ua(proof_pipe, FakeLLM, monkeypatch, boundary):
    if boundary == 'exception':
        import src.plan.pipeline as pipeline
        def unavailable(*args, **kwargs):
            raise Unanswerable('selected relation absent')
        monkeypatch.setattr(pipeline, 'evaluate', unavailable)
    pipe = proof_pipe(FakeLLM([reply(WRONG_CAPABILITY_PLANS[0])]))
    cfg = PlanConfig(source_fact_checks=False, extended_tools=True, n_examples=0, max_repairs=0)
    sample = pipe.run_sample(QUESTION, 0, cfg)
    assert sample['status'] == 'answered' and sample['answer']['type'] == 'unanswerable'
    assert len(sample['attempts']) == 1 and sample['source_fact_certificates'] == []


@pytest.mark.parametrize('source_fact_checks', [False, True])
def test_cost_absence_without_original_source_proof_is_explicit_tradeoff(proof_pipe, FakeLLM, source_fact_checks):
    pipe = proof_pipe(FakeLLM([reply(WRONG_CAPABILITY_PLANS[0])]))
    cfg = PlanConfig(source_fact_checks=source_fact_checks, n_examples=0, max_repairs=0)
    sample = pipe.run_sample({**QUESTION, 'question': 'Tháng này lợi nhuận gộp bao nhiêu?'}, 0, cfg)
    if source_fact_checks:
        assert sample['answer'] is None and sample['status'] == 'failed'
    else:
        assert sample['answer']['type'] == 'unanswerable' and sample['status'] == 'answered'
