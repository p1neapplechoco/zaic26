"""Bounded fictional controls; no actual source preparation or data reads."""
import importlib.util
import json
from pathlib import Path
import socket
from types import SimpleNamespace

import pytest


@pytest.fixture
def worker():
    path = Path(__file__).with_name('worker.py'); spec = importlib.util.spec_from_file_location('cold_worker', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module


def test_path_readiness_receipt_serializes_and_never_overwrites(worker, tmp_path):
    value = {'databases': {'fixture': tmp_path/'db/fixture.duckdb'}, 'readiness': {'fixture': tmp_path/'db/fixture.duckdb'}}
    with pytest.raises(TypeError): json.dumps(value)
    output = tmp_path/'PREPARATION.json'; worker.dump(output, value)
    assert json.loads(output.read_bytes())['readiness']['fixture'] == str(tmp_path/'db/fixture.duckdb')
    with pytest.raises(FileExistsError): worker.dump(output, value)


@pytest.mark.parametrize('kind', ['bytes', 'extra', 'symlink'])
def test_input_mutations_fail_closed(worker, tmp_path, kind):
    p = tmp_path/'source.csv'; p.write_text('fictional source'); expected = {p.name: worker.sha(p)}
    assert worker.snapshot(tmp_path, expected) == expected
    if kind == 'bytes': p.write_text('changed')
    elif kind == 'extra': (tmp_path/'unexpected').write_text('extra')
    else: p.unlink(); p.symlink_to(tmp_path/'missing')
    with pytest.raises(RuntimeError): worker.snapshot(tmp_path, expected)


def test_existing_work_refused_before_proofs_or_imports(worker, tmp_path, monkeypatch):
    work = tmp_path/'old-cache'; work.mkdir(); monkeypatch.setitem(worker.SPECS, 'fixture', dict(work=str(work), split=str(tmp_path/'raw')))
    with pytest.raises(RuntimeError, match='never adopt'): worker.main('fixture')


def test_questions_answers_and_demo_body_reads_refused_but_hashing_allowed(worker, tmp_path, monkeypatch):
    for name in ['questions.jsonl', 'answers.jsonl', 'examples.jsonl']:
        p = tmp_path/name
        with pytest.raises(RuntimeError): worker.no_question_bodies('open', (str(p), 'r', 0))
        monkeypatch.setattr(worker, 'HASHING', p.resolve()); worker.no_question_bodies('open', (str(p), 'rb', 0))


def test_external_network_refused_and_cpu_unix_ipc_allowed(worker):
    with pytest.raises(RuntimeError): worker.no_question_bodies('socket.connect', (SimpleNamespace(family=socket.AF_INET), ('127.0.0.1', 80)))
    with pytest.raises(RuntimeError): worker.no_question_bodies('socket.getaddrinfo', ('fictional.invalid', 80))
    worker.no_question_bodies('socket.connect', (SimpleNamespace(family=socket.AF_UNIX), '/tmp/fictional-ipc'))
