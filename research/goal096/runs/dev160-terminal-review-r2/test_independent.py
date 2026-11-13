"""Independent closure negatives; all terminal data and labels are fictional."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


TOOLS = Path(__file__).parents[1] / 'dev160-terminal-tools-v1'
spec = importlib.util.spec_from_file_location('terminal_peer_fixture', TOOLS / 'test_terminal.py')
peer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(peer)
fixture = peer.fixture


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def rewrite_arm(f, arm, *, question=None, runtime=None, snapshot=None, model=None):
    m, blobs, *_ = f
    out = 'out/inference/' + arm + '/'
    qs = [json.loads(line) for line in blobs[out + 'questions.jsonl'].splitlines()]
    identity = json.loads(blobs[out + 'records.run.json'])
    records = [json.loads(line) for line in blobs[out + 'records.jsonl'].splitlines()]
    if question is not None:
        qs[0]['question'] = question
        blobs[out + 'questions.jsonl'] = b''.join(json.dumps(q).encode() + b'\n' for q in qs)
        records[0]['question'] = question
        records[0]['question_hash'] = m.digest(qs[0])
        identity['questions'] = [m.digest(q) for q in qs]
    if runtime is not None:
        for name in ['runtime-before.json', 'runtime-after.json']:
            blobs[out + name] = encode({'stable': runtime})
        identity['pilot']['runtime'] = runtime
    if snapshot is not None:
        for name in ['frozen-before.json', 'frozen-after.json']:
            blobs[out + name] = encode(snapshot)
        identity['pilot']['protected_snapshot_sha256'] = m.digest(snapshot)
        split = json.loads(blobs['BINDING.json'])['split']
        identity['source_files'] = sorted([[str(Path(n).relative_to(split)), v]
                                           for n, v in snapshot['source_inputs'].items()])
    if model is not None:
        identity['model'] = model
    identity.pop('run_id')
    identity['run_id'] = m.digest(identity)
    blobs[out + 'records.run.json'] = encode(identity)
    for row in records:
        row['run_id'] = identity['run_id']
    blobs[out + 'records.jsonl'] = b''.join(json.dumps(row).encode() + b'\n' for row in records)
    result = json.loads(blobs[out + 'RESULT.json'])
    result.update(run_id=identity['run_id'], records_sha256=sha(blobs[out + 'records.jsonl']))
    blobs[out + 'RESULT.json'] = encode(result)
    child = 'control/inference/' + arm + '/RESULT.json'
    value = json.loads(blobs[child]); value['result_sha256'] = sha(blobs[out + 'RESULT.json'])
    blobs[child] = encode(value)


def must_refuse(f, monkeypatch):
    m = f[0]
    monkeypatch.setattr(m, 'selected_references', lambda *_: (_ for _ in ()).throw(
        AssertionError('reference boundary crossed before closure')))
    with pytest.raises((ValueError, RuntimeError, KeyError)):
        peer.invoke(f)


@pytest.mark.parametrize('defect', ['nonzero', 'birth'])
def test_owned_controller_exit_and_birth_are_required(fixture, monkeypatch, defect):
    _, blobs, *_ = fixture
    value = json.loads(blobs['ROOT_INFERENCE_POLL.json'])
    if defect == 'nonzero':
        value['returncode'] = 7
    else:
        value['start_ticks'] += 1
    blobs['ROOT_INFERENCE_POLL.json'] = encode(value)
    must_refuse(fixture, monkeypatch)


def test_model_weights_mismatch_cannot_reach_labels(fixture, monkeypatch):
    m, blobs, *_ = fixture
    for arm in m.ARMS:
        value = json.loads(blobs['out/inference/' + arm + '/records.run.json'])['model']
        value['local_files'] = [[name, 'f' * 64 if name == 'model.safetensors' else pin]
                                for name, pin in value['local_files']]
        rewrite_arm(fixture, arm, model=value)
    must_refuse(fixture, monkeypatch)


def test_duplicate_terminal_cannot_reach_labels(fixture, monkeypatch):
    m, blobs, *_ = fixture
    arm = m.ARMS[0]; out = 'out/inference/' + arm + '/'
    rows = blobs[out + 'records.jsonl'].splitlines(keepends=True)
    rows[-1] = rows[0]
    blobs[out + 'records.jsonl'] = b''.join(rows)
    result = json.loads(blobs[out + 'RESULT.json'])
    result['records_sha256'] = sha(blobs[out + 'records.jsonl'])
    blobs[out + 'RESULT.json'] = encode(result)
    child = 'control/inference/' + arm + '/RESULT.json'
    value = json.loads(blobs[child]); value['result_sha256'] = sha(blobs[out + 'RESULT.json'])
    blobs[child] = encode(value)
    must_refuse(fixture, monkeypatch)


def test_checkpoint_must_name_exact_bundle_bytes(fixture, monkeypatch):
    f = list(fixture); original = f[2]

    def seal_wrong_bundle():
        original()
        value = json.loads(f[4].read_bytes())
        value['files'][f[3].name]['sha256'] = 'f' * 64
        f[4].write_bytes(encode(value))
        return sha(f[4].read_bytes())

    f[2] = seal_wrong_bundle
    must_refuse(tuple(f), monkeypatch)


def test_cross_arm_runtime_mismatch_cannot_reach_labels(fixture, monkeypatch):
    m, blobs, *_ = fixture
    arm = m.ARMS[0]
    value = json.loads(blobs['out/inference/' + arm + '/runtime-before.json'])['stable']
    value['process']['start_ticks'] += 1
    rewrite_arm(fixture, arm, runtime=value)
    must_refuse(fixture, monkeypatch)


def test_coherent_question_substitution_cannot_reach_labels(fixture, monkeypatch):
    m = fixture[0]
    for arm in m.ARMS:
        rewrite_arm(fixture, arm, question='A different wholly fictional request')
    must_refuse(fixture, monkeypatch)


def test_cross_arm_raw_source_substitution_cannot_reach_labels(fixture, monkeypatch):
    m, blobs, *_ = fixture
    value = json.loads(blobs['out/inference/' + m.ARMS[0] + '/frozen-before.json'])
    key = next(iter(value['source_inputs']))
    value['source_inputs'][key] = '0' * 64 if value['source_inputs'][key] != '0' * 64 else '1' * 64
    for arm in m.ARMS:
        rewrite_arm(fixture, arm, snapshot=copy.deepcopy(value))
    must_refuse(fixture, monkeypatch)
