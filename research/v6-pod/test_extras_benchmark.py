import importlib.util
import json
from pathlib import Path

import pytest


SCRIPT = Path(__file__).with_name('extras_benchmark.py')


def module():
    spec = importlib.util.spec_from_file_location('extras_benchmark', SCRIPT)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def public_fixture(tmp_path, m):
    qs = [{'id': 'p1', 'business_id': 'b1', 'question': 'synthetic'}]
    identity = {'run_id': 'pinned'}
    work = tmp_path / 'work'
    work.mkdir()
    records = [{'id': 'p1', 'business_id': 'b1', 'question_hash': m.question_digest(qs[0]),
                'run_id': 'pinned', 'data_version': m.submit.DATA_VERSION, 'status': 'decided',
                'prediction': {'type': 'number', 'answer': 3}}]
    (work / 'records.jsonl').write_text(json.dumps(records[0]) + '\n')
    m._write(work / 'records.run.json', identity)
    pred = tmp_path / 'submission.jsonl'
    pred.write_text(json.dumps({'id': 'p1', 'type': 'number', 'answer': 3}) + '\n')
    info = {'work_dir': str(work), 'submission': str(pred), 'status': 'complete',
            'complete_public': True, 'preview': False, 'limit': None, 'absent_source_businesses': []}
    return qs, identity, records, info


def test_valid_public_including_real_abstention(tmp_path):
    m = module()
    qs, identity, records, info = public_fixture(tmp_path, m)
    assert m.validate_public(info, identity, qs)['answered'] == 1
    Path(info['submission']).write_text(json.dumps({'id': 'p1', 'type': 'abstain'}) + '\n')
    assert m.validate_public(info, identity, qs)['answered'] == 0


@pytest.mark.parametrize('field,value', [('retryable', True), ('status', 'solve_failed'),
                                        ('question_hash', 'stale'), ('business_id', 'other'),
                                        ('data_version', 'stale'), ('run_id', 'stale')])
def test_rejects_failed_or_stale_records(tmp_path, field, value):
    m = module()
    qs, identity, records, info = public_fixture(tmp_path, m)
    records[0][field] = value
    (Path(info['work_dir']) / 'records.jsonl').write_text(json.dumps(records[0]) + '\n')
    with pytest.raises(ValueError):
        m.validate_public(info, identity, qs)


@pytest.mark.parametrize('prediction', [
    {'id': 'p1', 'type': 'number', 'answer': '3'},
    {'id': 'p1', 'type': 'abstain', 'answer': 3},
    {'id': 'wrong', 'type': 'number', 'answer': 3},
    {'id': 'p1', 'type': 'number', 'answer': float('nan')},
])
def test_rejects_invalid_typed_predictions(tmp_path, prediction):
    m = module()
    qs, identity, records, info = public_fixture(tmp_path, m)
    Path(info['submission']).write_text(json.dumps(prediction) + '\n')
    with pytest.raises(ValueError):
        m.validate_public(info, identity, qs)


def test_source_freeze_detects_edit_and_extra_source(tmp_path, monkeypatch):
    m = module()
    monkeypatch.setattr(m, 'ROOT', tmp_path)
    source = tmp_path / 'src/a.py'
    source.parent.mkdir()
    source.write_text('a=1\n')
    helpers = {}
    for name in m.HELPERS:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('synthetic\n')
        helpers[name] = m.file_digest(path)
    frozen = {'source': {'src/a.py': m.file_digest(source)}, 'helpers': helpers}
    m.check_source(frozen)
    source.write_text('a=2\n')
    with pytest.raises(ValueError, match='source'):
        m.check_source(frozen)
    source.write_text('a=1\n')
    source.with_name('unexpected.json').write_text('{}')
    with pytest.raises(ValueError, match='source'):
        m.check_source(frozen)


def test_source_freeze_requires_all_native_helpers(tmp_path, monkeypatch):
    m = module()
    monkeypatch.setattr(m, 'ROOT', tmp_path)
    with pytest.raises(ValueError, match='helper'):
        m.check_source({'source': {}, 'helpers': {}})


def test_model_revision_guard_prevents_inference(tmp_path, monkeypatch):
    m = module()
    freeze = tmp_path / 'freeze.json'
    freeze.write_text('{}')
    monkeypatch.setattr(m, 'check_source', lambda _: None)
    monkeypatch.setenv('MODEL_REVISION', 'wrong')
    monkeypatch.setenv('TOKENIZER_REVISION', m.REVISION)
    monkeypatch.setattr(m, 'LLMClient', lambda *a: pytest.fail('must not construct a model client'))
    with pytest.raises(ValueError, match='revisions'):
        m.run(tmp_path, tmp_path, tmp_path, freeze)


def test_unfinished_b_guard_prevents_inference(tmp_path, monkeypatch):
    m = module()
    freeze = tmp_path / 'freeze.json'
    freeze.write_text('{}')
    monkeypatch.setattr(m, 'check_source', lambda _: None)
    for name in ('MODEL_REVISION', 'TOKENIZER_REVISION'):
        monkeypatch.setenv(name, m.REVISION)
    monkeypatch.setenv('MAX_MODEL_LEN', '32768')
    m._write(tmp_path / 'advance.exit.json', {'exit_code': 1})
    monkeypatch.setattr(m, 'LLMClient', lambda *a: pytest.fail('must not construct a model client'))
    with pytest.raises(ValueError, match='frozen B'):
        m.run(tmp_path, tmp_path, tmp_path, freeze)
