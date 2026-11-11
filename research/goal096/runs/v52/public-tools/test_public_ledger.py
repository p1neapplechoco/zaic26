"""Fictional CPU ledger controls; no official datasets, labels, service or model."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def runner():
    path = Path(__file__).with_name('full_public.py')
    spec = importlib.util.spec_from_file_location('public_v52_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def questions():
    return [{'id': f'fictional-{i}', 'business_id': f'fictional-business-{i % 14}',
             'question': f'Fictional question {i}', 'as_of_date': '2030-01-01'} for i in range(1000)]


def record(q, **extra):
    question_hash = hashlib.sha256(json.dumps(q, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode()).hexdigest()
    return {**q, 'run_id': 'fictional-fixed', 'data_version': '8:36',
            'question_hash': question_hash, 'status': 'ok',
            'prediction': {'type': 'number', 'value': 1}, 'samples': [], **extra}


def ledger(runner, tmp_path, questions, history, retries=2):
    path = tmp_path / 'attempt-records.jsonl'
    runner.write_rows(path, history)
    return runner.latest_records(path, questions, 'fictional-fixed', retries)


def test_fictional_1000_terminals_and_empty_history(runner, tmp_path, questions):
    rows = [record(q) for q in questions]
    records, attempts = ledger(runner, tmp_path, questions, rows)
    assert len(records) == 1000 and set(attempts.values()) == {1}
    runner.check_canonical(rows, questions, records)
    absent, counts = runner.latest_records(tmp_path / 'missing', questions, 'fictional-fixed', 2)
    assert absent == {} and counts[questions[0]['id']] == 0


@pytest.mark.parametrize('change', [
    {'id': 'foreign'}, {'business_id': 'foreign'}, {'question': 'changed'},
    {'as_of_date': '2040-01-01'}, {'run_id': 'foreign'}, {'question_hash': 'wrong'},
    {'data_version': '8:37'}, {'gold': {}}, {'correct': True}, {'score': 1},
    {'reference': {}}, {'expected_answer': {}},
    {'prediction': {'id': 'foreign', 'type': 'number', 'value': 1}},
])
def test_foreign_or_labeled_record_rejected(runner, tmp_path, questions, change):
    with pytest.raises(RuntimeError):
        ledger(runner, tmp_path, questions, [record(questions[0], **change)])


def test_identical_terminal_duplicate_rejected(runner, tmp_path, questions):
    row = record(questions[0])
    with pytest.raises(RuntimeError, match='terminal'):
        ledger(runner, tmp_path, questions, [row, copy.deepcopy(row)])


def test_answer_with_failed_sample_never_retried(runner, tmp_path, questions):
    row = record(questions[0], retryable=True,
                 samples=[{'status': 'llm_error', 'errors': ['TimeoutError: fictional']}])
    assert runner.retryable(row) is False
    with pytest.raises(RuntimeError, match='terminal'):
        ledger(runner, tmp_path, questions, [row, row])


@pytest.mark.parametrize('status,error,want_retry,want_infra', [
    ('solve_failed', 'TimeoutError: fictional', True, True),
    ('llm_error', 'APIConnectionError: fictional', True, True),
    ('llm_error', 'RateLimitError: fictional', True, True),
    ('solve_failed', 'ValueError: fictional semantic rejection', False, True),
    ('llm_error', 'unknown fictional failure', False, True),
    ('prepare_failed', 'TimeoutError: fictional', False, False),
    ('no_agreement', 'TimeoutError: fictional', False, False),
])
def test_only_recognized_transport_retries(runner, questions, status, error, want_retry, want_infra):
    row = record(questions[0], status=status, prediction=None, retryable=True, error=error)
    assert runner.retryable(row) is want_retry
    assert runner.infrastructure_failure(row) is want_infra


def test_actual_retry_budget_survives_resume(runner, tmp_path, questions):
    q = questions[0]
    infra = record(q, status='solve_failed', prediction=None, error='TimeoutError: fictional')
    records, counts = ledger(runner, tmp_path, questions, [infra, infra], retries=1)
    assert counts[q['id']] == 2
    assert not runner.needs_attempt(records[q['id']], counts[q['id']], 1)
    assert runner.needs_attempt(None, 0, 1)
    with pytest.raises(RuntimeError, match='budget'):
        ledger(runner, tmp_path, questions, [infra, infra, record(q)], retries=1)
    records, counts = ledger(runner, tmp_path, questions, [infra, infra, record(q)], retries=2)
    assert counts[q['id']] == 3 and records[q['id']]['prediction'] == {'type': 'number', 'value': 1}


@pytest.mark.parametrize('corruption', ['duplicate', 'reordered', 'missing', 'changed'])
def test_canonical_must_equal_unique_ordered_terminal_journal(runner, tmp_path, questions, corruption):
    rows = [record(q) for q in questions]
    records, _ = ledger(runner, tmp_path, questions, rows)
    canonical = copy.deepcopy(rows)
    if corruption == 'duplicate': canonical.append(copy.deepcopy(canonical[0]))
    if corruption == 'reordered': canonical.reverse()
    if corruption == 'missing': canonical.pop()
    if corruption == 'changed': canonical[0]['prediction']['value'] = 2
    with pytest.raises(RuntimeError, match='canonical'):
        runner.check_canonical(canonical, questions, records)


def test_malformed_complete_or_interior_journal_not_skipped(runner, tmp_path, questions):
    path = tmp_path / 'attempt-records.jsonl'
    path.write_bytes(b'{"torn":\n')
    with pytest.raises(RuntimeError, match='invalid complete'):
        runner.recover_tail(path)
    path.write_text('{"interior":\n' + json.dumps(record(questions[0])) + '\n')
    runner.recover_tail(path)
    with pytest.raises(json.JSONDecodeError):
        runner.latest_records(path, questions, 'fictional-fixed', 2)


def test_partial_malformed_tail_preserved(runner, tmp_path, questions):
    path = tmp_path / 'attempt-records.jsonl'
    committed = (json.dumps(record(questions[0])) + '\n').encode()
    path.write_bytes(committed + b'{"torn":')
    runner.recover_tail(path)
    assert path.read_bytes() == committed
    assert (tmp_path / 'truncated-tails.log').read_bytes() == b'{"torn":\n'


@pytest.mark.parametrize('retries', [-1, 3, True])
def test_retry_budget_rejected_even_on_empty_ledger(runner, tmp_path, questions, retries):
    with pytest.raises(RuntimeError, match='retry budget'):
        runner.latest_records(tmp_path / 'missing', questions, 'fictional-fixed', retries)


def test_changed_guard_rejected_before_guard_execution(tmp_path):
    here = Path(__file__).parent
    for name in ('full_public.py', 'runner_readiness.py', 'train_guard.py'):
        (tmp_path / name).write_bytes((here / name).read_bytes())
    marker = tmp_path / 'unexpected-guard-execution'
    with (tmp_path / 'train_guard.py').open('a') as stream:
        stream.write(f'\nPath({str(marker)!r}).write_text("executed")\n')
    result = subprocess.run([sys.executable, '-B', str(tmp_path / 'full_public.py'), '--help'],
                            capture_output=True, text=True)
    assert result.returncode != 0 and 'sealed TRAIN execution ledger guard differs' in result.stderr
    assert not marker.exists()


def test_cli_refuses_excess_retry_budget_before_source_import():
    result = subprocess.run([sys.executable, '-B', str(Path(__file__).with_name('full_public.py')),
                             '--root', '/fictional/nonexistent', '--infra-retries', '3'],
                            capture_output=True, text=True)
    assert result.returncode == 2 and 'retries must be between 0 and 2' in result.stderr
