"""Frozen pilot contracts: selection, intervention, resume and delayed labels."""
import copy
import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('generalization_v38', ROOT / 'scripts/diagnostics/generalization_v38.py')


def module():
    assert SPEC.origin and Path(SPEC.origin).exists(), 'frozen ablation harness is missing'
    mod = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(mod)
    return mod


def questions():
    return [{'id': f'q_{biz}_{i}', 'business_id': f'biz_{biz:03}', 'question': f'Question {i}',
             'as_of_date': '2026-01-01'} for biz in range(101, 111) for i in range(15)]


def study(mod):
    return mod.make_study(questions(), [f'biz_{b:03}' for b in range(101, 111)],
                          {'n_examples': 2, 'intent_checks': True, 'source_fact_checks': True,
                           'structured_output': True, 'n_samples': 3, 'temperature': .6},
                          {'runner': 'frozen'}, n_per_business=10)


def test_selection_and_matrix_are_label_free_and_keep_original_seed_identity():
    mod = module()
    first = study(mod)
    noisy = [{**q, 'gold': {'answer': 999}, 'score': -1} for q in reversed(questions())]
    second = mod.make_study(noisy, first['businesses'], first['config'], first['identity'], n_per_business=10)
    assert first == second
    assert len(first['questions']) == 100
    assert len(first['cases']) == 700
    assert len({c['case_id'] for c in first['cases']}) == 700
    assert all(set(q) == {'id', 'business_id', 'question', 'as_of_date'} for q in first['questions'])
    for q in first['questions']:
        cases = [c for c in first['cases'] if c['original_id'] == q['id']]
        assert len(cases) == 7
        assert all(c['question']['id'] == q['id'] for c in cases)
        assert {c['condition'] for c in cases} == {
            'original/baseline', 'original/no_examples', 'original/no_intent', 'original/neither',
            'original/control_repeat', 'polite_prefix/baseline', 'polite_prefix/neither'}
        for case in cases:
            wanted = ('Vui lòng trả lời câu hỏi sau: ' if case['variant'] == 'polite_prefix' else '') + q['question']
            assert case['question']['question'] == wanted


def test_configs_change_only_requested_fields_and_preserve_source_checks():
    mod = module()
    base = study(mod)['config']
    arms = mod.arm_configs(base)
    assert arms['baseline'] == arms['control_repeat'] == base
    assert {k for k in base if base[k] != arms['no_examples'][k]} == {'n_examples'}
    assert {k for k in base if base[k] != arms['no_intent'][k]} == {'intent_checks'}
    assert {k for k in base if base[k] != arms['neither'][k]} == {'n_examples', 'intent_checks'}
    assert arms['neither']['source_fact_checks'] is True
    assert arms['neither']['structured_output'] is True


def record(s, case):
    return {'study_id': s['study_id'], **copy.deepcopy(case), 'prediction': None, 'status': 'solve_failed',
            'calls': [{'call_error': 'TimeoutError', 'finish_reason': None}], 'samples': []}


def test_journal_rejects_duplicate_cross_study_and_changed_condition(tmp_path):
    mod = module()
    s = study(mod)
    p = tmp_path / 'journal.jsonl'
    row = record(s, s['cases'][0])
    p.write_text(json.dumps(row) + '\n')
    assert len(mod.read_records(p, s)) == 1
    p.write_text(json.dumps(row) + '\n' + json.dumps(row) + '\n')
    with pytest.raises(ValueError, match='duplicate'):
        mod.read_records(p, s)
    row['study_id'] = 'foreign'
    p.write_text(json.dumps(row) + '\n')
    with pytest.raises(ValueError, match='study'):
        mod.read_records(p, s)
    row = record(s, s['cases'][0]); row['config']['n_examples'] = 999
    p.write_text(json.dumps(row) + '\n')
    with pytest.raises(ValueError, match='case'):
        mod.read_records(p, s)


def test_incomplete_scoring_never_opens_labels_and_failures_keep_denominator():
    mod = module()
    s = study(mod)
    def forbidden():
        pytest.fail('labels opened before completion')
    with pytest.raises(ValueError, match='complete'):
        mod.score_records(s, {}, forbidden, lambda pred, ref: 0)
    rows = {c['case_id']: record(s, c) for c in s['cases']}
    report = mod.score_records(s, rows, lambda: {q['id']: {} for q in s['questions']}, lambda pred, ref: 0)
    baseline = report['conditions']['original/baseline']
    assert baseline['n'] == 100 and baseline['abstain'] == 100
    assert baseline['solve_failures'] == 100 and baseline['calls'] == 100
    assert baseline['missing_telemetry']['prompt_tokens'] == 100
    assert report['paired']['original/neither']['n'] == 100
    assert report['paired']['original/neither']['transitions'] == {'0->0': 100}


def test_exclusive_study_and_fingerprint_reject_mutation(tmp_path):
    mod = module()
    s = study(mod)
    p = tmp_path / 'study.json'
    mod.write_exclusive(p, s)
    with pytest.raises(FileExistsError):
        mod.write_exclusive(p, s)
    assert mod.read_study(p) == s
    altered = copy.deepcopy(s); altered['config']['n_examples'] = 99
    p.chmod(0o600); p.write_text(json.dumps(altered))
    with pytest.raises(ValueError, match='fingerprint'):
        mod.read_study(p)


def test_run_smoke_preserves_failures_calls_and_exact_resume_with_paths(tmp_path, monkeypatch):
    from types import SimpleNamespace
    mod = module()
    s = mod.make_study(questions(), [f'biz_{b:03}' for b in range(101, 111)],
                       {'n_samples': 3, 'temperature': .6, 'n_examples': 2, 'intent_checks': True},
                       {'files': {'pin': 'fixed'}, 'model': {'alias': 'frozen'}}, n_per_business=1)
    prepared = tmp_path / 'prepared'; prepared.mkdir()
    (prepared / 'preparation.json').write_text(json.dumps({'databases': {}}))
    s['paths'] = {'source': str(tmp_path), 'data': str(tmp_path), 'prepared': str(prepared), 'base_url': 'fake'}
    s.pop('study_id'); s['study_id'] = mod.digest(s)
    out = tmp_path / 'study'; out.mkdir()
    mod.write_exclusive(out / 'study.json', s)
    assert mod.read_study(out / 'study.json') == s
    monkeypatch.setattr(mod, 'snapshot', lambda paths: {'pin': 'fixed'})
    monkeypatch.setattr(mod, 'model_observation', lambda client: {'alias': 'frozen'})
    class Client:
        def __init__(self, url, model): pass
        def chat(self):
            return {'finish_reason': 'length', 'prompt_tokens': 10, 'completion_tokens': 20,
                    'reasoning_tokens': None, 'request_id': 'fake'}
    class Pipeline:
        solves = 0
        def __init__(self, *args): pass
        def solve(self, q, cfg, enc, n, t):
            Pipeline.solves += 1
            client = self_client[0]
            client.chat()
            if q['business_id'] == 'biz_101': raise TimeoutError('external detail must stay out of stdout')
            return {'prediction': {'type': 'number', 'answer': 1}, 'status': 'ok',
                    'samples': [{'sql': [{'params': [dt.date(2026, 1, 1)],
                                          'rows': [[dt.date(2026, 1, 2), 1]]}]}]}
    self_client = []
    original_factory = mod.recording_client
    def factory(base, url):
        client = original_factory(base, url); self_client.append(client); return client
    monkeypatch.setattr(mod, 'recording_client', factory)
    monkeypatch.setattr(mod, 'frozen_modules', lambda source: (
        SimpleNamespace(LLMClient=Client), SimpleNamespace(PlanPipeline=Pipeline, PlanConfig=lambda **kw: SimpleNamespace(**kw)),
        SimpleNamespace(ExamplePool=SimpleNamespace(load=lambda path: []))))
    mod.run(s, out, 3)
    rows = mod.read_records(out / 'journal.jsonl', s)
    assert len(rows) == 70 and Pipeline.solves == 70
    assert sum(r['status'] == 'solve_failed' for r in rows.values()) == 7
    assert sum(len(r['calls']) for r in rows.values()) == 70
    canonical = mod.read_jsonl(out / 'predictions.jsonl')
    assert len(canonical) == 70
    successful = next(r for r in canonical if r['status'] == 'ok')
    assert successful['samples'][0]['sql'][0] == {'params': ['2026-01-01'], 'rows': [['2026-01-02', 1]]}
    assert json.loads((out / 'progress.json').read_text())['complete'] == 70
    assert json.loads((out / 'runtime-after.json').read_text())['study_id'] == s['study_id']
    mod.run(s, out, 3)
    assert Pipeline.solves == 70
    assert len(mod.read_records(out / 'journal.jsonl', s)) == 70


def test_embedded_paraphrases_extend_matrix_and_reject_foreign_pairs(tmp_path):
    mod = module()
    base = study(mod)
    pairs = [{'original_id': q['id'], 'business_id': q['business_id'], 'as_of_date': q['as_of_date'],
              'original_question': q['question'], 'paraphrase': 'Please calculate ' + q['question']}
             for q in base['questions'][:24]]
    extended = mod.make_study(questions(), base['businesses'], base['config'], base['identity'],
                              n_per_business=10, paraphrases=pairs)
    assert len(extended['cases']) == 748
    assert len([c for c in extended['cases'] if c['variant'] == 'paraphrase']) == 48
    assert all(c['question']['id'] == c['original_id'] for c in extended['cases'])
    mod.write_exclusive(tmp_path / 'study.json', extended)
    assert mod.read_study(tmp_path / 'study.json') == extended
    for key, value in [('original_id', 'foreign'), ('business_id', 'foreign'), ('as_of_date', '1999-01-01'),
                       ('original_question', 'foreign'), ('paraphrase', '   '), ('paraphrase', pairs[0]['original_question'])]:
        bad = copy.deepcopy(pairs); bad[0][key] = value
        with pytest.raises(ValueError, match='paraphrase'):
            mod.make_study(questions(), base['businesses'], base['config'], base['identity'], paraphrases=bad)
    with pytest.raises(ValueError, match='duplicate paraphrase'):
        mod.make_study(questions(), base['businesses'], base['config'], base['identity'], paraphrases=pairs + pairs[:1])


def test_nonfinite_solve_record_is_terminal_before_future_can_publish():
    from types import SimpleNamespace
    mod = module()
    s = study(mod); case = s['cases'][0]
    client = SimpleNamespace(local=SimpleNamespace())
    class Pipeline:
        def solve(self, *args):
            client.local.calls.append({'finish_reason': 'stop', 'prompt_tokens': 10, 'completion_tokens': 20})
            return {'prediction': {'type': 'number', 'answer': float('nan')}, 'status': 'ok', 'samples': []}
    row = mod.solve_case(s, case, Pipeline(), lambda **cfg: SimpleNamespace(**cfg), client)
    assert row['status'] == 'solve_failed'
    assert row['prediction'] is None and row['error_stage'] == 'serialization'
    assert row['calls'] == [{'finish_reason': 'stop', 'prompt_tokens': 10, 'completion_tokens': 20}]
    json.dumps(row, allow_nan=False)


def test_real_frozen_pipeline_compiler_dates_survive_publication(tiny_sem, tmp_path):
    import subprocess
    import sys
    frozen = ROOT / 'research/v38-goal/evaluations/20261111T0355/frozen-source'
    script = r'''
import datetime as dt
import importlib.util
import json
from pathlib import Path
import sys
spec = importlib.util.spec_from_file_location('pilot', sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
llm, pipeline, examples = m.frozen_modules(sys.argv[2])
class Client:
    def __init__(self, *args): pass
    def chat(self, *args, **kwargs):
        plan = {'type': 'table', 'measure': 'revenue', 'by': 'day', 'period': {'kind': 'this_month'}}
        return {'content': '```json\n' + json.dumps(plan) + '\n```', 'finish_reason': 'stop',
                'prompt_tokens': 10, 'completion_tokens': 20, 'latency_s': .01}
client = m.recording_client(Client, 'fake')
pipe = pipeline.PlanPipeline(Path(sys.argv[3]), {}, Path(sys.argv[4]), client, examples.ExamplePool([]))
q = {'id': 'q_real', 'business_id': 'biz_tiny', 'question': 'doanh thu từng ngày tháng này', 'as_of_date': '2026-06-16'}
cfg = {'n_samples': 3, 'n_examples': 0, 'temperature': .6, 'max_repairs': 0}
case = {'case_id': 'original/baseline/q_real', 'condition': 'original/baseline', 'variant': 'original',
        'arm': 'baseline', 'original_id': q['id'], 'question': q, 'config': cfg}
client.local.calls = []
raw = pipe.solve(q, pipeline.PlanConfig(**cfg), {}, 3, .6)
traces = [trace for sample in raw['samples'] for trace in sample['sql']]
assert raw['prediction']['type'] == 'table', raw
assert any(isinstance(value, dt.date) for trace in traces for value in trace['params']), traces
row = m.solve_case({'study_id': 'frozen-smoke'}, case, pipe, pipeline.PlanConfig, client)
assert row['prediction'] == raw['prediction'], row
json.dumps(row, allow_nan=False)
published = Path(sys.argv[5]) / 'real-predictions.jsonl'
m.atomic(published, [row], jsonl=True)
assert m.read_jsonl(published) == [row]
assert len(row['calls']) == 2, row
print('real frozen pipeline and compiler date trace published')
'''
    result = subprocess.run([sys.executable, '-c', script, str(SPEC.origin), str(frozen), str(ROOT / 'data/train'),
                             str(tiny_sem.path.parent), str(tmp_path)], text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'date trace published' in result.stdout
