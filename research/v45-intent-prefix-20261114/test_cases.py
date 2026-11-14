"""Real frozen-source integration: labels, cardinality and period boundaries."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path('/home/pineapple/Desktop/projects/zaic26')
HERE = Path(__file__).parent


@pytest.fixture(scope='module')
def bundle(tmp_path_factory):
    path = HERE / 'cases.py'
    assert path.exists(), 'The independent fictional cohort builder is missing'
    spec = importlib.util.spec_from_file_location('intent_cases', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out = tmp_path_factory.mktemp('intent-case-parent') / 'cohort'
    return module.build_cases(out, ROOT / 'research/goal096/frozen-v45', ROOT / 'data/public_test/rulebook.md')


def rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def test_inference_cannot_expose_references_or_declarations(bundle):
    questions = rows(Path(bundle['split_dir']) / 'questions.jsonl')
    assert len(questions) == 24 and len({q['id'] for q in questions}) == 24
    assert all(set(q) == {'id', 'business_id', 'question', 'as_of_date'} for q in questions)
    assert len({q['business_id'] for q in questions}) == 3
    for key in ('references', 'annotations', 'certification'):
        assert not Path(bundle[key]).is_relative_to(Path(bundle['split_dir']))
    annotations = {r['id']:r for r in rows(bundle['annotations'])}
    assert annotations['groups_days_at_least']['intended_declaration'] == {
        'measure':'revenue', 'output':'number', 'grain':'count_groups', 'grouping':'day',
        'target_period':'2054-06-01..2054-06-30', 'comparison_period':None}
    assert annotations['period_partial_growth']['intended_declaration']['comparison_period'] == '2056-05-01..2056-05-15'


def test_raw_answers_have_native_witnesses_and_distinct_executable_alternatives(bundle):
    cert = json.loads(Path(bundle['certification']).read_text())
    assert cert['case_count'] == cert['certified_count'] == 24
    assert cert['model_calls'] == 0 and cert['native_process_exit'] == 0
    assert all(c['reference_matches'] and c['alternative_differs'] for c in cert['cases'])
    assert all(len(c['perturbations']) == 2 for c in cert['cases'])
    refs = {r['id']: r['answer'] for r in rows(bundle['references'])}
    # Authored June rows: two days >=400k, one strictly >400k; max is 600k.
    assert refs['groups_days_at_least'] == 2
    assert refs['groups_days_strict'] == 1
    assert refs['groups_max_day_control'] == 600000
    # A single bulk basket wins quantity; a different item appears in four orders.
    assert refs['ranking_quantity_winner'] == 'Đèn gỗ Nuvia'
    assert refs['ranking_order_winner'] == 'Khay mây Orel'
    # June 1–15 = 450k; May 1–15 = 200k; full May = 900k.
    assert refs['period_partial_growth'] == 125.0
    assert refs['period_partial_diff'] == 250000
    assert refs['period_full_prior'] == -450000
