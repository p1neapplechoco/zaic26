"""Fictional archive controls for the input-only PUBLIC1000 restorer."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
from types import ModuleType, SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent


def load():
    spec = importlib.util.spec_from_file_location('public_input_restorer', HERE / 'restore_public_inputs.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def archive(path, payload, *, link=None):
    with tarfile.open(path, 'w:gz') as stream:
        for name, data in payload.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            stream.addfile(member, io.BytesIO(data))
        if link:
            member = tarfile.TarInfo(link)
            member.type, member.linkname = tarfile.SYMTYPE, '/fictional/private'
            stream.addfile(member)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_exact_regular_file_cache_allowlist_is_restored_with_prefix_removed(tmp_path):
    module = load()
    payload = {'prepared/db/fictional.duckdb': b'fictional database bytes',
               'prepared/sem/fictional.semantic.json': b'{}'}
    path = tmp_path / 'cache.tar.gz'
    pin = archive(path, payload)
    expected = {n: hashlib.sha256(b).hexdigest() for n, b in payload.items()}
    out = tmp_path / 'out'
    module.extract_verified(path, pin, expected, out, strip_prefix='prepared/')
    assert {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob('*') if p.is_file()} == {
        n.removeprefix('prepared/'): b for n, b in payload.items()}


@pytest.mark.parametrize('kind', ['archive_checksum', 'member_checksum', 'foreign_prediction', 'traversal', 'symlink'])
def test_wrong_or_unsafe_archives_cannot_be_adopted(tmp_path, kind):
    module = load()
    payload = {'questions.jsonl': b'fictional input'}
    expected = {'questions.jsonl': hashlib.sha256(payload['questions.jsonl']).hexdigest()}
    link = None
    if kind == 'foreign_prediction': payload['submission.jsonl'] = b'private predictions must never be adopted'
    if kind == 'traversal':
        payload['../escaped'] = b'foreign'
        expected['../escaped'] = hashlib.sha256(b'foreign').hexdigest()
    if kind == 'symlink':
        link = 'alias'
        expected['alias'] = '0' * 64
    path = tmp_path / 'bad.tar.gz'
    pin = archive(path, payload, link=link)
    if kind == 'archive_checksum': pin = '0' * 64
    if kind == 'member_checksum': expected['questions.jsonl'] = '0' * 64
    with pytest.raises(ValueError):
        module.extract_verified(path, pin, expected, tmp_path / 'out')
    assert not (tmp_path / 'escaped').exists()


def make_inputs(tmp_path, monkeypatch, *, extra_raw=None, preparation_overrides=None):
    module = load()
    businesses = [f'fictional_{i:02d}' for i in range(14)]
    questions = [dict(id=f'q{i}', business_id=businesses[i % 14], question='Fictional question?', as_of_date='2047-01-01')
                 for i in range(1000)]
    raw = {'questions.jsonl': ''.join(json.dumps(q) + '\n' for q in questions).encode(),
           'calendar.csv': b'date\n2047-01-01\n', 'rulebook.md': b'Fictional rules'}
    raw.update({f'data/{businesses[i % 14]}/source_{i}.csv': b'fictional raw data' for i in range(94)})
    caches = {f'prepared/{directory}/{business}{suffix}': b'fictional cache bytes' for business in businesses
              for directory, suffix in [('db', '.duckdb'), ('db', '.meta.json'), ('sem', '.sem.duckdb'), ('sem', '.semantic.json')]}
    raw_pins = {n: hashlib.sha256(b).hexdigest() for n, b in raw.items()}
    cache_pins = {n: hashlib.sha256(b).hexdigest() for n, b in caches.items()}
    preparation = {'cache_version': 8, 'semantic_version': 36, 'llm_calls': 0,
                   'businesses': businesses, 'seconds': 0}
    preparation.update(preparation_overrides or {})
    metadata = json.dumps(preparation).encode()
    caches['preparation.json'] = metadata
    monkeypatch.setattr(module, 'IGNORED_PREPARED_MEMBERS', {'preparation.json': hashlib.sha256(metadata).hexdigest()})
    monkeypatch.setattr(module, 'PREPARATION_BYTES', len(metadata))
    if extra_raw: raw.update(extra_raw)
    raw_path, prep_path = tmp_path / 'raw.tar.gz', tmp_path / 'prep.tar.gz'
    raw_sha, prep_sha = archive(raw_path, raw), archive(prep_path, caches)
    for name, value in [('RAW_SHA', raw_sha), ('RAW_BYTES', raw_path.stat().st_size),
                        ('PREP_SHA', prep_sha), ('PREP_BYTES', prep_path.stat().st_size)]:
        monkeypatch.setattr(module, name, value)
    raw_manifest = {'datasets': {'public': {'files': raw_pins, 'file_count': 97, 'archive': 'public-raw.tar.gz',
        'archive_sha256': raw_sha, 'archive_bytes': raw_path.stat().st_size}}}
    prep_manifest = {'revision': module.PREP_REV, 'path_in_repo': module.PREP_PREFIX + '/prepared-contexts.tar.gz',
        'files': cache_pins, 'sha256': prep_sha, 'bytes': prep_path.stat().st_size}
    raw_meta, prep_meta = tmp_path / 'raw.json', tmp_path / 'prep.json'
    raw_meta.write_text(json.dumps(raw_manifest)); prep_meta.write_text(json.dumps(prep_manifest))
    monkeypatch.setattr(module, 'RAW_MANIFEST_SHA', module.sha(raw_meta))
    monkeypatch.setattr(module, 'PREP_MANIFEST_SHA', module.sha(prep_meta))
    downloads = {module.RAW_PREFIX + '/RAW_INPUT_MANIFEST.json': raw_meta,
        module.RAW_PREFIX + '/public-raw.tar.gz': raw_path,
        module.PREP_PREFIX + '/runtime/prepared-backup.json': prep_meta,
        module.PREP_PREFIX + '/prepared-contexts.tar.gz': prep_path}
    hub = ModuleType('huggingface_hub')
    hub.HfApi = lambda token: SimpleNamespace(repo_info=lambda repo: SimpleNamespace(private=True))
    hub.hf_hub_download = lambda repo, name, **kwargs: downloads[name]
    monkeypatch.setitem(sys.modules, 'huggingface_hub', hub)
    monkeypatch.setenv('HF_TOKEN', 'fictional-credential')
    source = tmp_path / 'source'
    (source / 'src/plan').mkdir(parents=True)
    (source / 'src/plan/examples.jsonl').write_text(''.join(json.dumps({'business_id': f'other{i}'}) + '\n' for i in range(238)))
    return module, source, cache_pins


def test_complete_input_only_restore_writes_current_runner_receipt(tmp_path, monkeypatch):
    module, source, cache_pins = make_inputs(tmp_path, monkeypatch)
    out = tmp_path / 'restored'
    receipt = module.main(out, source)
    assert receipt['raw_files'] == 97 and receipt['prepared_files'] == 56 and receipt['question_count'] == 1000
    assert receipt['example_business_disjointness_checked'] is True
    assert receipt['reference_content_copied'] is receipt['prior_predictions_copied'] is False
    assert receipt['baseline_prepared_sha256'] == {n.removeprefix('prepared/'): h for n, h in cache_pins.items()}
    assert module.sha(out / 'public1000/split/questions.jsonl') == receipt['split_sha256']['questions.jsonl']
    assert len([p for p in (out / 'baseline-prepared').rglob('*') if p.is_file()]) == 56
    assert not (out / 'baseline-prepared/preparation.json').exists()
    assert receipt['verified_not_extracted_metadata_sha256'] == module.IGNORED_PREPARED_MEMBERS
    assert not list(out.glob('.public-inputs-*'))


def test_foreign_prediction_member_prevents_any_adopted_input_root(tmp_path, monkeypatch):
    module, source, _ = make_inputs(tmp_path, monkeypatch, extra_raw={'submission.jsonl': b'forbidden'})
    out = tmp_path / 'restored'
    with pytest.raises(ValueError, match='inventory'):
        module.main(out, source)
    assert not (out / 'public1000').exists()
    assert not (out / 'baseline-prepared').exists()
    assert not (out / 'input-restore.json').exists()
    assert not list(out.glob('.public-inputs-*'))


@pytest.mark.parametrize('kind', ['duplicate_id', 'answer_field', 'example_overlap'])
def test_question_and_example_boundaries_fail_before_adoption(tmp_path, monkeypatch, kind):
    module, source, cache_pins = make_inputs(tmp_path, monkeypatch)
    split = tmp_path / 'split'
    split.mkdir()
    questions = [dict(id=f'q{i}', business_id=f'fictional_{i % 14:02d}', question='Question?', as_of_date='2047-01-01')
                 for i in range(1000)]
    if kind == 'duplicate_id': questions[1]['id'] = questions[0]['id']
    if kind == 'answer_field': questions[0]['answer'] = 'must not be an input field'
    if kind == 'example_overlap':
        (source / 'src/plan/examples.jsonl').write_text(''.join(json.dumps({'business_id': 'fictional_00'}) + '\n' for _ in range(238)))
    (split / 'questions.jsonl').write_text(''.join(json.dumps(q) + '\n' for q in questions))
    with pytest.raises(ValueError):
        module.validate_questions(split, cache_pins, source)


@pytest.mark.parametrize('kind', ['valid', 'wrong_hash', 'unknown_extra'])
def test_pinned_ignored_metadata_is_verified_and_never_extracted(tmp_path, kind):
    module = load()
    payload = {'prepared/db/fictional.duckdb': b'cache', 'preparation.json': b'{"cache_version":8}'}
    expected = {'prepared/db/fictional.duckdb': hashlib.sha256(b'cache').hexdigest()}
    ignored = {'preparation.json': hashlib.sha256(payload['preparation.json']).hexdigest()}
    if kind == 'wrong_hash': ignored['preparation.json'] = '0' * 64
    if kind == 'unknown_extra': payload['other-metadata.json'] = b'{}'
    path, out = tmp_path / 'cache.tar.gz', tmp_path / 'out'
    pin = archive(path, payload)
    if kind == 'valid':
        result = module.extract_verified(path, pin, expected, out, strip_prefix='prepared/', ignored_members=ignored)
        assert result == {'preparation.json': payload['preparation.json']}
        assert (out / 'db/fictional.duckdb').read_bytes() == b'cache'
        assert not (out / 'preparation.json').exists()
    else:
        with pytest.raises(ValueError):
            module.extract_verified(path, pin, expected, out, strip_prefix='prepared/', ignored_members=ignored)


@pytest.mark.parametrize('override', [{'cache_version': 7}, {'semantic_version': 37},
                                     {'llm_calls': 1}, {'businesses': ['foreign']}])
def test_pinned_metadata_with_wrong_preparation_provenance_is_not_adopted(tmp_path, monkeypatch, override):
    module, source, _ = make_inputs(tmp_path, monkeypatch, preparation_overrides=override)
    out = tmp_path / 'restored'
    with pytest.raises(ValueError, match='provenance'):
        module.main(out, source)
    assert not (out / 'public1000').exists()
    assert not (out / 'baseline-prepared').exists()
    assert not (out / 'input-restore.json').exists()
