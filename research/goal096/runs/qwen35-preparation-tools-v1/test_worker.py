"""Small fictional public-hub/filesystem controls; never downloads actual weights."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


@pytest.fixture
def fake(tmp_path, monkeypatch):
    path = HERE / 'worker.py'
    assert path.exists(), 'the pinned public preparation worker is missing'
    spec = importlib.util.spec_from_file_location('fictional_qwen_download', path)
    worker = importlib.util.module_from_spec(spec); spec.loader.exec_module(worker)
    proof = json.loads((HERE / 'ASSETS.json').read_bytes())
    payload = {n: ('fictional opaque ' + n).encode() for n in proof['files']}
    weights = [n for n in payload if n.endswith('.safetensors')]
    payload['model.safetensors.index.json'] = json.dumps({'metadata': {'total_size': 19306216416},
        'weight_map': {'model.language_model.foo': weights[0], 'mtp.foo': weights[1],
                       'model.visual.foo': weights[2], 'last.foo': weights[3]}}).encode()
    for name, raw in payload.items():
        old = proof['files'][name]
        proof['files'][name] = {'bytes': len(raw), 'git_blob_sha1': blob(raw),
                              'lfs_sha256': sha(raw) if old['lfs_sha256'] else None}
    proof['shard_file_bytes'] = sum(len(v) for n, v in payload.items() if n.endswith('.safetensors'))
    proof['runtime_asset_bytes'] = sum(map(len, payload.values()))
    asset_file = tmp_path / 'ASSETS.json'; asset_file.write_text(json.dumps(proof, sort_keys=True, indent=2) + '\n')
    worker.ROOT = tmp_path / 'owned-qwen'
    worker.ASSETS = asset_file; worker.ASSETS_SHA = sha(asset_file.read_bytes())
    state = SimpleNamespace(downloads=[], info_calls=[], constructors=[], corrupt=False, revision=worker.REVISION, total=9653104368)
    siblings = [SimpleNamespace(rfilename=n, size=r['bytes'], blob_id=r['git_blob_sha1'],
        lfs=SimpleNamespace(sha256=r['lfs_sha256']) if r['lfs_sha256'] else None) for n, r in proof['files'].items()]
    siblings += [SimpleNamespace(rfilename=n) for n in proof['ignored_files']]

    class API:
        def __init__(self, **kw):
            assert kw == {'token': False}; state.constructors.append(kw)

        def model_info(self, repo, **kw):
            assert repo == worker.REPO and kw == dict(revision=worker.REVISION, files_metadata=True, token=False)
            assert 'HF_TOKEN' not in os.environ
            state.info_calls.append(kw)
            return SimpleNamespace(sha=state.revision, last_modified=datetime.fromisoformat(proof['revision_last_modified']),
                safetensors=SimpleNamespace(total=state.total, parameters=proof['parameter_dtypes']), siblings=siblings)

    def download(repo, name, **kw):
        assert repo == worker.REPO and kw['revision'] == worker.REVISION and kw['token'] is False
        assert Path(kw['local_dir']) == worker.ROOT
        assert Path(os.environ['HF_HOME']).is_relative_to(worker.ROOT)
        state.downloads.append(name)
        raw = payload[name]
        if state.corrupt and name == weights[0]:
            raw = b'X' + raw[1:]
        path = worker.ROOT / name; path.write_bytes(raw)
        (worker.ROOT / '.cache').mkdir(exist_ok=True)
        (worker.ROOT / '.cache/partial-retained').write_bytes(b'fictional partial')
        return str(path)

    monkeypatch.setitem(sys.modules, 'huggingface_hub', SimpleNamespace(HfApi=API, hf_hub_download=download))
    monkeypatch.setenv('HF_TOKEN', 'fictional-must-not-be-forwarded')
    for key in ['HF_HOME', 'HF_HUB_CACHE', 'HF_XET_CACHE', 'HF_HUB_DISABLE_IMPLICIT_TOKEN']:
        monkeypatch.setenv(key, '')
    return SimpleNamespace(worker=worker, state=state, proof=proof, payload=payload)


def test_public_download_verifies_every_asset_and_immutable_resume(fake):
    fake.worker.run()
    manifest = fake.worker.ROOT / 'MODEL_MANIFEST.json'; before = manifest.read_bytes()
    value = json.loads(before)
    assert value['total_parameters'] == 9653104368 and len(value['files']) == 13
    assert set(fake.state.downloads) == set(fake.payload)
    fake.worker.run()
    assert manifest.read_bytes() == before and len(fake.state.downloads) == 13
    assert len(list((fake.worker.ROOT / 'attempts').glob('*/RESULT.json'))) == 2


def test_corrupt_shard_fails_closed_and_retains_owned_partial(fake):
    fake.state.corrupt = True
    with pytest.raises(ValueError):
        fake.worker.run()
    assert not (fake.worker.ROOT / 'MODEL_MANIFEST.json').exists()
    assert (fake.worker.ROOT / '.cache/partial-retained').read_bytes() == b'fictional partial'
    result = json.loads(next((fake.worker.ROOT / 'attempts').glob('*/RESULT.json')).read_bytes())
    assert result['status'] == 'FAILED' and result['model_generation_calls'] == 0


@pytest.mark.parametrize('field', ['revision', 'total'])
def test_api_drift_refuses_before_asset_transfer(fake, field):
    setattr(fake.state, field, '0' * 40 if field == 'revision' else 9653104369)
    with pytest.raises(ValueError):
        fake.worker.run()
    assert fake.state.downloads == [] and not (fake.worker.ROOT / 'MODEL_MANIFEST.json').exists()


def test_foreign_nonempty_target_is_not_adopted(fake):
    fake.worker.ROOT.mkdir(); marker = fake.worker.ROOT / 'foreign-model.bin'; marker.write_bytes(b'leave me untouched')
    with pytest.raises(ValueError):
        fake.worker.run()
    assert marker.read_bytes() == b'leave me untouched' and not fake.state.info_calls


def test_asset_atime_change_is_not_content_drift(fake, tmp_path, monkeypatch):
    path = tmp_path / 'metadata.json'; path.write_bytes(fake.payload['config.json'])
    original = Path.stat; calls = []

    def stat(self, *a, **kw):
        value = original(self, *a, **kw)
        if self == path and kw.get('follow_symlinks', True):
            calls.append(True)
            if len(calls) >= 3:
                fields = {n: getattr(value, n) for n in dir(value) if n.startswith('st_')}
                fields['st_atime'] += 99
                return SimpleNamespace(**fields)
        return value

    monkeypatch.setattr(Path, 'stat', stat)
    assert fake.worker.verify(path, fake.proof['files']['config.json'])['sha256'] == sha(path.read_bytes())


def test_failed_receipt_publication_leaves_no_partial_manifest(fake, monkeypatch):
    fake.worker.ROOT.mkdir()
    path = fake.worker.ROOT / 'MODEL_MANIFEST.json'
    def fail(*a, **kw):
        raise OSError(28, 'fictional disk full')
    monkeypatch.setattr(os, 'replace', fail)
    with pytest.raises(OSError):
        fake.worker.immutable(path, {'fictional': True})
    assert not path.exists()
