"""Offline restore contract: exact source payloads only, fresh output, bounded ZIP."""
import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import struct
import zipfile

import pytest


def worker():
    path = Path(__file__).with_name('restore_dev_sources.py')
    assert path.exists(), 'native DEV source restorer is missing'
    spec = importlib.util.spec_from_file_location('native_dev_restore_test', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fixture(tmp_path, *, changed=False, duplicate=False, unsafe=False, symlink=False):
    data = {'data/biz_102/Danh sách.xlsx': b'raw-source-bytes',
            'data/biz_102/README.md': b'# Fictional source',
            'calendar.csv': b'date,weekday\n2049-01-01,5\n', 'rulebook.md': b'# Source policy'}
    manifest = {'format': 1, 'split': 'train', 'businesses': ['biz_102'],
                'files': {n: {'sha256': hashlib.sha256(b).hexdigest(), 'bytes': len(b)} for n, b in data.items()}}
    p = tmp_path / 'manifest.json'; p.write_text(json.dumps(manifest))
    archive = tmp_path / 'official.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_STORED) as z:
        for name, raw in data.items():
            if changed and name.endswith('README.md'): raw = b'changed'
            canonical = 'train/' + name
            stored = canonical.encode('utf-8').decode('cp437') if name.endswith('.xlsx') else canonical
            info = zipfile.ZipInfo(stored)
            info.create_system = 3; info.external_attr = (stat.S_IFREG | 0o600) << 16
            if symlink and name.endswith('README.md'): info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, raw)
            if duplicate and name.endswith('.xlsx'): z.writestr(canonical, raw)
        z.writestr('train/questions.jsonl', b'question bytes deliberately not valid JSON')
        z.writestr('train/answers.jsonl', b'answer bytes deliberately not valid JSON')
        z.writestr('train/data/biz_101/private.bin', b'held-out bytes')
        if unsafe: z.writestr('train/../escape', b'x')
    return archive, p, hashlib.sha256(p.read_bytes()).hexdigest(), data


def test_restore_only_exact_sources_without_reading_qa_or_holdout(tmp_path):
    mod = worker(); archive, manifest, pin, data = fixture(tmp_path)
    # Corrupt excluded payloads without updating CRC. Opening them would fail.
    raw = bytearray(archive.read_bytes())
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if info.filename.endswith(('questions.jsonl', 'answers.jsonl', 'private.bin')):
                offset = info.header_offset
                namelen, extra = struct.unpack_from('<HH', raw, offset + 26)
                raw[offset + 30 + namelen + extra] ^= 1
    archive.write_bytes(raw)
    out = tmp_path / 'restored'
    result = mod.restore(archive, manifest, pin, out)
    assert result['source_files_verified'] == len(data) and result['QA_or_holdout_payloads_opened'] == 0
    actual = {p.relative_to(out / 'data/train').as_posix(): p.read_bytes()
              for p in (out / 'data/train').rglob('*') if p.is_file()}
    assert actual == data and len(result['canonicalized_names']) == 1
    assert not (out / 'data/train/answers.jsonl').exists()


@pytest.mark.parametrize('fault', ['changed', 'duplicate', 'unsafe', 'symlink'])
def test_bad_archive_never_publishes_a_destination(tmp_path, fault):
    mod = worker(); archive, manifest, pin, _ = fixture(tmp_path, **{fault: True})
    out = tmp_path / 'restored'
    with pytest.raises(ValueError): mod.restore(archive, manifest, pin, out)
    assert not out.exists()


def test_existing_destination_and_wrong_manifest_pin_are_rejected(tmp_path):
    mod = worker(); archive, manifest, pin, _ = fixture(tmp_path)
    out = tmp_path / 'restored'; out.mkdir(); sentinel = out / 'keep'; sentinel.write_text('original')
    with pytest.raises(ValueError): mod.restore(archive, manifest, pin, out)
    assert sentinel.read_text() == 'original'
    with pytest.raises(ValueError): mod.restore(archive, manifest, '0' * 64, tmp_path / 'new')
    assert not (tmp_path / 'new').exists()


def test_size_limit_rejects_before_publication(tmp_path, monkeypatch):
    mod = worker(); archive, manifest, pin, _ = fixture(tmp_path)
    monkeypatch.setattr(mod, 'MAX_SELECTED_BYTES', 2)
    with pytest.raises(ValueError): mod.restore(archive, manifest, pin, tmp_path / 'new')
    assert not (tmp_path / 'new').exists()


def test_publication_cannot_replace_an_empty_destination_created_during_restore(tmp_path, monkeypatch):
    mod = worker(); archive, manifest, pin, _ = fixture(tmp_path)
    out = tmp_path / 'restored'; original = mod.fresh; observations = []
    def race(path):
        result = original(path)
        if Path(path) == out:
            observations.append(True)
            if len(observations) == 2:
                out.mkdir()
        return result
    monkeypatch.setattr(mod, 'fresh', race)
    with pytest.raises(FileExistsError): mod.restore(archive, manifest, pin, out)
    assert out.is_dir() and not list(out.iterdir())
