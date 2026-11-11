"""Paired pilot analysis: delayed labels, honest denominators, clustered uncertainty."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/diagnostics/analyze_generalization_v38.py'
RUNNER = ROOT / 'scripts/diagnostics/generalization_v38.py'
SOURCE = ROOT / 'research/v38-goal/evaluations/20261111T0355/frozen-source'


def load(path):
    assert path.exists(), 'paired analysis helper is missing'
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def pilot(tmp_path):
    runner = load(RUNNER)
    businesses = json.loads((SOURCE / 'src/plan/splits.json').read_text())['holdout']
    questions = [{'id': f'{biz}_{i}', 'business_id': biz, 'question': f'Question {i}',
                  'as_of_date': '2026-01-01'} for biz in businesses for i in range(10)]
    pairs = [{'original_id': q['id'], 'business_id': q['business_id'], 'as_of_date': q['as_of_date'],
              'original_question': q['question'], 'paraphrase': f"Restated {q['question']}"}
             for q in questions[:24]]
    label_bytes = ''.join(json.dumps({'id': q['id'], 'type': 'number', 'answer': 1}) + '\n'
                          for q in questions).encode()
    identity = {'files': {'runner': runner.sha(RUNNER), 'reference_bytes_sha256': hashlib.sha256(label_bytes).hexdigest(), 'source': {
        name: runner.sha(SOURCE / name) for name in ('src/evaluator.py', 'src/plan/splits.json')}}}
    study = runner.make_study(questions, businesses, {'n_examples': 2, 'intent_checks': True},
                              identity, paraphrases=pairs)
    study_path, journal, reference = [tmp_path / name for name in ('study.json', 'journal.jsonl', 'answers.jsonl')]
    study_path.write_text(json.dumps(study, ensure_ascii=False) + '\n')
    paraphrase_ids = {p['original_id'] for p in pairs}
    rows = []
    for case in study['cases']:
        prediction, status = {'type': 'number', 'answer': 1}, 'ok'
        if case['original_id'] in paraphrase_ids:
            if case['condition'] == 'original/baseline':
                prediction, status = None, 'source_none'
            if case['condition'] == 'original/neither':
                prediction = {'type': 'number', 'answer': 99}
            if case['condition'] == 'paraphrase/neither':
                prediction = None
        rows.append({**copy.deepcopy(case), 'study_id': study['study_id'], 'prediction': prediction,
                     'status': status, 'calls': [{'prompt_tokens': 10, 'completion_tokens': 2,
                      'reasoning_tokens': None, 'finish_reason': 'length'}]})
    journal.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    reference.write_bytes(label_bytes)
    return study_path, journal, reference, study, rows


def test_zero_paired_changes_have_zero_cluster_interval():
    result = load(SCRIPT).cluster_bootstrap({'a': [0, 0], 'b': [0]})
    assert result['delta_PA'] == 0 and result['ci95'] == [0, 0]


def test_constant_paired_changes_have_constant_cluster_interval():
    result = load(SCRIPT).cluster_bootstrap({'a': [-1, -1], 'b': [-1]})
    assert result['delta_PA'] == -1 and result['ci95'] == [-1, -1]


def test_unbalanced_clusters_use_pooled_resampled_counts():
    result = load(SCRIPT).cluster_bootstrap({'a': [1], 'b': [0, 0, 0]}, draws=1, seed=1)
    # Seed 1 draws a then b; a pooled estimate is 1/4, whereas a mean of means is 1/2.
    assert result['delta_PA'] == .25 and result['ci95'] == [.25, .25]
    assert result['counts_by_business'] == {'a': 1, 'b': 3}


def test_747_cases_cannot_open_reference_or_import_evaluator(pilot, tmp_path):
    study, journal, _, _, rows = pilot
    journal.write_text(''.join(json.dumps(row) + '\n' for row in rows[:-1]))
    with pytest.raises(ValueError, match='complete'):
        load(SCRIPT).analyze(study, journal, tmp_path / 'FORBIDDEN_LABELS', tmp_path / 'FORBIDDEN_SOURCE')


@pytest.mark.parametrize('fault', ['duplicate', 'foreign', 'config', 'question', 'id', 'condition',
                                   'gold', 'score', 'partial', 'fingerprint'])
def test_invalid_inputs_are_rejected_before_reference_access(pilot, tmp_path, fault):
    study_path, journal, _, study, rows = pilot
    if fault == 'duplicate':
        rows[-1] = copy.deepcopy(rows[0])
    elif fault == 'foreign':
        rows[-1]['case_id'] = 'foreign'
    elif fault == 'config':
        rows[-1]['config']['n_examples'] = 999
    elif fault == 'question':
        rows[-1]['question']['question'] = 'changed'
    elif fault == 'id':
        rows[-1]['original_id'] = 'changed'
    elif fault == 'condition':
        rows[-1]['condition'] = 'changed'
    elif fault in {'gold', 'score'}:
        rows[-1][fault] = 1
    elif fault == 'fingerprint':
        study['config']['n_examples'] = 999
        study_path.write_text(json.dumps(study))
    payload = ''.join(json.dumps(row) + '\n' for row in rows)
    journal.write_text(payload.rstrip('\n') if fault == 'partial' else payload)
    with pytest.raises(ValueError):
        load(SCRIPT).analyze(study_path, journal, tmp_path / 'FORBIDDEN_LABELS', tmp_path / 'FORBIDDEN_SOURCE')


def test_cli_pairs_only_24_matching_originals_and_keeps_failed_wrong_rows(pilot, tmp_path):
    study_path, journal, reference, _, _ = pilot
    out = tmp_path / 'analysis'
    result = subprocess.run([sys.executable, str(SCRIPT), '--study', str(study_path), '--journal', str(journal),
                             '--reference', str(reference), '--frozen-source', str(SOURCE), '--out', str(out)],
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    report = json.loads((out / 'result.json').read_text())
    baseline = report['conditions']['original/baseline']
    assert (baseline['n'], baseline['correct'], baseline['wrong'], baseline['abstain']) == (100, 76, 0, 24)
    assert baseline['status']['source_none'] == 24
    neither = report['conditions']['original/neither']
    assert (neither['n'], neither['correct'], neither['wrong'], neither['abstain']) == (100, 76, 24, 0)
    paired = report['paired']['paraphrase/baseline']
    assert paired['n'] == 24 and paired['reference']['n'] == 24 and paired['reference']['PA'] == 0
    assert paired['delta_PA'] == 1 and paired['ci95'] == [1, 1]
    paired = report['paired']['paraphrase/neither']
    assert paired['reference_condition'] == 'original/neither'
    assert paired['reference']['PA'] == -1 and paired['delta_PA'] == 1
    assert paired['transitions'] == {'-1->0': 24}
    assert report['paired']['polite_prefix/neither']['reference_condition'] == 'original/neither'
    assert report['excluded_dev_businesses'] == json.loads((SOURCE / 'src/plan/splits.json').read_text())['dev']
    assert report['input_sha256']['reference'] == hashlib.sha256(reference.read_bytes()).hexdigest()
    assert len(report['scores']) == 748 and (out / 'report.md').is_file()


def test_reference_must_match_frozen_official_byte_pin(pilot, tmp_path):
    study_path, journal, reference, _, _ = pilot
    reference.write_text(reference.read_text().replace('"answer": 1', '"answer": 2'))
    result = subprocess.run([sys.executable, str(SCRIPT), '--study', str(study_path), '--journal', str(journal),
                             '--reference', str(reference), '--frozen-source', str(SOURCE),
                             '--out', str(tmp_path / 'analysis')], text=True, capture_output=True)
    assert result.returncode != 0 and 'reference fingerprint changed' in result.stderr
    assert not (tmp_path / 'analysis').exists()
