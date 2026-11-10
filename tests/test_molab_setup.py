"""Recovery must not overwrite progress or accept secret/escaping file paths."""
import importlib.util
import os
import re
from pathlib import Path

import pytest


@pytest.fixture
def setup_tools():
    path = Path(__file__).resolve().parents[1] / 'notebooks/molab_setup.py'
    assert path.exists(), 'Reusable setup notebook is missing'
    spec = importlib.util.spec_from_file_location('molab_setup_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _, definitions = module.recovery_tools.run(Path=Path, os=os, re=re)
    return definitions


def test_checkpoint_copies_complete_records_only(setup_tools, tmp_path):
    (tmp_path / 'outputs').mkdir()
    (tmp_path / 'outputs/attempt-records.jsonl').write_bytes(b'{"id":1}\n{"id":')
    bundle = setup_tools['setup_capture'](tmp_path, ['outputs/attempt-records.jsonl'])
    assert bundle['files']['outputs/attempt-records.jsonl'] == b'{"id":1}\n'


@pytest.mark.parametrize('name', ['.env', 'nested/.env', '../outside.json', '/tmp/file.json',
                                  '.git/config', 'secrets.env', 'hf_token.json'])
def test_checkpoint_rejects_secret_or_escaping_names(setup_tools, tmp_path, name):
    with pytest.raises(ValueError):
        setup_tools['setup_capture'](tmp_path, [name])


def test_checkpoint_rejects_links_and_known_secret_values(setup_tools, tmp_path, monkeypatch):
    (tmp_path / 'target.json').write_text('{}')
    (tmp_path / 'link.json').symlink_to(tmp_path / 'target.json')
    with pytest.raises(ValueError):
        setup_tools['setup_capture'](tmp_path, ['link.json'])
    monkeypatch.setenv('HF_TOKEN', 'hf_synthetic_private_value')
    (tmp_path / 'state.json').write_text('{"accidental":"hf_synthetic_private_value"}')
    with pytest.raises(ValueError, match='credential'):
        setup_tools['setup_capture'](tmp_path, ['state.json'])


def test_restore_hash_gate_and_no_overwrite(setup_tools, tmp_path):
    captured = tmp_path / 'capture'
    captured.mkdir()
    (captured / 'records.jsonl').write_text('{"id":1}\n')
    bundle = setup_tools['setup_capture'](captured, ['records.jsonl'])
    restored = tmp_path / 'restored'
    setup_tools['setup_restore'](restored, bundle['manifest'], bundle['files'])
    assert (restored / 'records.jsonl').read_text() == '{"id":1}\n'
    with pytest.raises(FileExistsError):
        setup_tools['setup_restore'](restored, bundle['manifest'], bundle['files'])
    with pytest.raises(ValueError, match='hash'):
        setup_tools['setup_restore'](tmp_path / 'corrupt', bundle['manifest'], {'records.jsonl': b'corrupt'})
    assert not (tmp_path / 'corrupt/records.jsonl').exists()


def test_download_stops_when_server_exceeds_limit(setup_tools, monkeypatch):
    import sys
    from types import SimpleNamespace

    class Response:
        headers = {}
        def raise_for_status(self):
            pass
        def iter_bytes(self, chunk_size):
            yield b'12345'
            yield b'67890'
            pytest.fail('Downloader continued beyond its byte limit')
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    class Client(Response):
        def __init__(self, **kwargs):
            pass
        def stream(self, *args, **kwargs):
            return Response()

    monkeypatch.setitem(sys.modules, 'httpx', SimpleNamespace(Client=Client))
    assert 'setup_download' in setup_tools, 'Restore needs a byte-bounded downloader'
    with pytest.raises(ValueError, match='limit'):
        setup_tools['setup_download']('https://huggingface.co/owner/repo/resolve/commit/file.json', 'synthetic', 8)
