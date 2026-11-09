"""Runtime boundary tests use only synthetic local data and fake HF transport."""
import io
import json
import multiprocessing
import os
from pathlib import Path
import threading
from types import SimpleNamespace
import zipfile

import pytest


def _lock_worker(directory, ready):
    from scripts.molab_runtime import experiment_lock
    with experiment_lock(directory):
        ready.send(True)
        threading.Event().wait(30)


def test_lock_rejects_overlap_and_is_released_after_process_crash(tmp_path):
    from scripts.molab_runtime import experiment_lock
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=_lock_worker, args=(tmp_path, child))
    worker.start()
    try:
        assert parent.poll(5) and parent.recv()
        with pytest.raises(RuntimeError, match="already|locked"):
            with experiment_lock(tmp_path):
                pytest.fail("two experiments cannot own the directory")
    finally:
        worker.terminate()
        worker.join(5)
    with experiment_lock(tmp_path):
        pass
    with pytest.raises(ValueError, match="main"):
        with experiment_lock(tmp_path):
            raise ValueError("main operation")
    with experiment_lock(tmp_path):
        pass


def test_copy_complete_discards_incomplete_utf8_and_can_trim_in_place(tmp_path):
    from scripts.molab_runtime import copy_complete
    source, target = tmp_path / "records.jsonl", tmp_path / "copy.jsonl"
    source.write_bytes(b'{"id": 1}\n{"text":"\xc3')
    copy_complete(source, target)
    assert target.read_bytes() == b'{"id": 1}\n'
    assert source.read_bytes().endswith(b'\xc3')
    copy_complete(source, source)
    assert source.read_bytes() == b'{"id": 1}\n'


def test_copy_complete_never_captures_appends_after_initial_size(tmp_path, monkeypatch):
    from scripts import molab_runtime as runtime
    source, target = tmp_path / "records.jsonl", tmp_path / "copy.jsonl"
    source.write_bytes(b'{"id": 1}\n')
    original = runtime.os.fstat
    def fstat(fd):
        before = original(fd)
        with source.open("ab") as stream:
            stream.write(b'{"id": 2}\n')
        return before
    monkeypatch.setattr(runtime.os, "fstat", fstat)
    runtime.copy_complete(source, target)
    assert target.read_bytes() == b'{"id": 1}\n'
    assert source.read_bytes() == b'{"id": 1}\n{"id": 2}\n'


class Hub:
    def __init__(self, *, private=True, failures=0):
        self.private, self.failures = private, failures
        self.uploads, self.paths, self.downloads, self.created = [], [], [], []
        self.remote = {}
        self.uploaded = threading.Event()
    def create_repo(self, repo_id, **kwargs):
        self.created.append((repo_id, kwargs))
    def repo_info(self, repo_id, **kwargs):
        return SimpleNamespace(private=self.private, sha="pinned-revision")
    def upload_folder(self, **kwargs):
        self.paths.append(Path(kwargs["folder_path"]))
        if self.failures:
            self.failures -= 1
            raise OSError("transport unavailable")
        root = Path(kwargs["folder_path"])
        payload = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        assert set(kwargs["allow_patterns"]) == set(payload)
        self.uploads.append(payload)
        self.uploaded.set()
        return SimpleNamespace(oid=f"commit-{len(self.uploads)}")
    def list_repo_files(self, repo_id, **kwargs):
        assert kwargs == {"repo_type": "model", "revision": "pinned-revision"}
        return list(self.remote)


def test_checkpoint_uploads_only_mapping_with_fresh_complete_snapshots(tmp_path):
    from scripts.molab_runtime import HubCheckpoint
    source, stale = tmp_path / "dev.jsonl", tmp_path / "status.json"
    source.write_bytes(b'{"id": 1}\n{"id":')
    stale.write_text('{"state":"running"}')
    (tmp_path / "credentials").write_text("secret")
    files = {"dev.jsonl": source, "meta/status.json": stale}
    hub = Hub()
    mirror = HubCheckpoint("owner/private", "studies/run", lambda: files, api=hub)
    assert mirror.flush()
    del files["meta/status.json"]
    assert mirror.flush(final=True)
    assert hub.uploads == [
        {"dev.jsonl": b'{"id": 1}\n', "meta/status.json": b'{"state":"running"}'},
        {"dev.jsonl": b'{"id": 1}\n'},
    ]
    assert hub.paths[0] != hub.paths[1]
    assert all(not path.exists() for path in hub.paths)
    assert mirror.last_revision == "commit-2" and mirror.last_error is None
    assert hub.created[0] == ("owner/private", {"private": True, "exist_ok": True, "repo_type": "model"})


def test_checkpoint_rejects_existing_public_repo_without_uploading(tmp_path):
    from scripts.molab_runtime import HubCheckpoint
    source = tmp_path / "status.json"
    source.write_text("{}")
    hub = Hub(private=False)
    with pytest.raises(ValueError, match="private"):
        HubCheckpoint("owner/public", "run", {"status.json": source}, api=hub).flush(final=True)
    assert hub.uploads == []


def test_checkpoint_retries_final_upload_and_exposes_permanent_failure(tmp_path):
    from scripts.molab_runtime import HubCheckpoint
    source = tmp_path / "status.json"
    source.write_text("{}")
    hub = Hub(failures=2)
    mirror = HubCheckpoint("owner/private", "run", {"status.json": source}, api=hub)
    assert mirror.flush(final=True) and len(hub.paths) == 3
    failed = Hub(failures=10)
    mirror = HubCheckpoint("owner/private", "run", {"status.json": source}, api=failed)
    assert mirror.flush() is False
    assert isinstance(mirror.last_error, OSError)
    with pytest.raises(RuntimeError, match="checkpoint"):
        mirror.flush(final=True)
    assert len(failed.paths) == 4


def test_periodic_upload_runs_during_blocking_work_and_preserves_main_error(tmp_path):
    from scripts.molab_runtime import HubCheckpoint
    source = tmp_path / "dev.jsonl"
    source.write_bytes(b'{"id": 1}\n')
    hub = Hub()
    mirror = HubCheckpoint("owner/private", "run", {"dev.jsonl": source}, interval_seconds=0.01, api=hub)
    with pytest.raises(ValueError, match="main"):
        with mirror.periodic():
            assert hub.uploaded.wait(2), "backup must run while inference blocks"
            raise ValueError("main failed")
    count = len(hub.uploads)
    threading.Event().wait(0.04)
    assert len(hub.uploads) == count


def test_restore_pins_revision_uses_actual_targets_and_keeps_local_progress(tmp_path, monkeypatch):
    from scripts import molab_runtime as runtime
    hub = Hub()
    hub.remote = {"run/dev.jsonl": b'{"id": 1}\n{"id":',
                  "run/public/records.jsonl": b'{"id": 3}\n', "run/cache/secret": b"secret"}
    cached = tmp_path / "download"
    cached.mkdir()
    def download(**kwargs):
        assert kwargs["repo_id"] == "owner/private" and kwargs["repo_type"] == "model"
        assert kwargs["revision"] == "pinned-revision"
        hub.downloads.append(kwargs["filename"])
        target = cached / str(len(hub.downloads))
        target.write_bytes(hub.remote[kwargs["filename"]])
        return str(target)
    monkeypatch.setattr(runtime, "hf_hub_download", download)
    dev, public = tmp_path / "actual/dev.jsonl", tmp_path / "actual-submit/records.jsonl"
    public.parent.mkdir()
    public.write_bytes(b'{"id": 7}\n{"id":')
    mirror = runtime.HubCheckpoint("owner/private", "run", {"dev.jsonl": dev, "public/records.jsonl": public}, api=hub)
    assert mirror.restore() == ["dev.jsonl"]
    assert dev.read_bytes() == b'{"id": 1}\n'
    assert public.read_bytes() == b'{"id": 7}\n'
    assert hub.downloads == ["run/dev.jsonl"]
    assert mirror.last_revision == "pinned-revision"


@pytest.mark.parametrize("prefix,name", [("../run", "ok.json"), ("/run", "ok.json"), ("run", "../secret"), ("run", "/secret"), ("run", "a\\secret"), ("run", ".git/config")])
def test_checkpoint_rejects_unsafe_repository_paths(tmp_path, prefix, name):
    from scripts.molab_runtime import HubCheckpoint
    with pytest.raises(ValueError):
        HubCheckpoint("owner/private", prefix, {name: tmp_path / "source"}, api=Hub())


def _dataset_entries(root="bundle/train"):
    entries = {f"{root}/questions.jsonl": '{"id": 1}\n',
               f"{root}/rulebook.md": "# Synthetic rules\n",
               f"{root}/calendar.csv": "date,weekday\n2026-01-01,4\n",
               f"{root}/data/biz/source.csv": "a\n1\n"}
    if root.split("/")[-1] == "train":
        entries[f"{root}/answers.jsonl"] = '{"id": 1, "answer": 1}\n'
    return entries


def _archive(entries=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as zf:
        for name, value in (entries if entries is not None else _dataset_entries()).items():
            zf.writestr(name, value)
    return stream.getvalue()


def _url_responses(monkeypatch, payloads):
    from scripts import molab_runtime as runtime
    calls = []
    def urlopen(url, *, timeout):
        calls.append((url, timeout))
        payload, advertised_length = payloads.pop(0)
        response = io.BytesIO(payload)
        response.headers = {"Content-Length": str(advertised_length)}
        return response
    monkeypatch.setattr(runtime.urllib.request, "urlopen", urlopen)
    return calls


def test_dataset_retries_corrupt_and_short_downloads_then_reuses_valid_install(tmp_path, monkeypatch):
    from scripts import molab_runtime as runtime
    good = _archive()
    calls = _url_responses(monkeypatch, [(b"not a zip", 9), (good, len(good) + 1), (good, len(good))])
    split = runtime.ensure_dataset(tmp_path, "train", "https://example.invalid/train.zip")
    assert split == tmp_path / "train"
    assert (split / "questions.jsonl").read_text() == '{"id": 1}\n'
    assert (split / "data/biz/source.csv").exists()
    assert (tmp_path / "train.zip").read_bytes() == good
    assert not (tmp_path / "train.zip.part").exists()
    assert len(calls) == 3 and all(0 < timeout <= 120 for _, timeout in calls)
    provenance = json.loads((tmp_path / "train.source.json").read_text())
    assert len(provenance["sha256"]) == 64 and provenance["url"].startswith("https:")
    assert runtime.ensure_dataset(tmp_path, "train", "https://unused.invalid") == split
    assert len(calls) == 3


@pytest.mark.parametrize("member", ["../escape", "/absolute", "bundle/../../escape", "bundle\\..\\escape"])
def test_dataset_rejects_unsafe_archive_before_install(tmp_path, monkeypatch, member):
    from scripts import molab_runtime as runtime
    unsafe = _archive({**_dataset_entries("train"), member: "bad"})
    calls = _url_responses(monkeypatch, [(unsafe, len(unsafe))] * 2)
    with pytest.raises(RuntimeError, match="dataset"):
        runtime.ensure_dataset(tmp_path, "train", "https://example.invalid/train.zip", attempts=2)
    assert len(calls) == 2
    assert not (tmp_path / "train").exists()
    assert not (tmp_path / "train.zip").exists()
    assert not (tmp_path / "train.zip.part").exists()


def test_dataset_recovers_from_partial_extraction_using_verified_local_archive(tmp_path, monkeypatch):
    from scripts import molab_runtime as runtime
    (tmp_path / "train").mkdir()
    (tmp_path / "train/questions.jsonl").write_text('{"id": 999}\n')
    (tmp_path / "train.zip").write_bytes(_archive())
    monkeypatch.setattr(runtime.urllib.request, "urlopen", lambda *a, **kw: pytest.fail("valid archive needs no network"))
    split = runtime.ensure_dataset(tmp_path, "train", "https://example.invalid/train.zip")
    assert (split / "questions.jsonl").read_text() == '{"id": 1}\n'
    assert (split / "data/biz/source.csv").is_file()


def test_dataset_retries_when_http_stream_ends_abruptly(tmp_path, monkeypatch):
    import http.client
    from scripts import molab_runtime as runtime
    good = _archive()
    class Interrupted(io.BytesIO):
        headers = {"Content-Length": str(len(good))}
        def read(self, size=-1):
            raise http.client.IncompleteRead(b"partial", len(good))
    responses = [Interrupted(), io.BytesIO(good)]
    responses[1].headers = {"Content-Length": str(len(good))}
    calls = []
    def urlopen(*args, **kwargs):
        calls.append(True)
        return responses.pop(0)
    monkeypatch.setattr(runtime.urllib.request, "urlopen", urlopen)
    split = runtime.ensure_dataset(tmp_path, "train", "https://example.invalid/train.zip", attempts=2)
    assert (split / "data/biz/source.csv").read_text() == "a\n1\n"
    assert len(calls) == 2


@pytest.mark.parametrize("compression,bad_offset,bad_byte", [(zipfile.ZIP_DEFLATED, 0, 0x07), (zipfile.ZIP_LZMA, 4, 0xFF)], ids=["deflate", "lzma"])
@pytest.mark.parametrize("recover", [True, False])
def test_dataset_retries_corrupt_compression_and_cleans_partial_download(tmp_path, monkeypatch, recover, compression, bad_offset, bad_byte):
    import struct
    from scripts import molab_runtime as runtime
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=compression) as zf:
        for name, value in _dataset_entries("train").items():
            zf.writestr(name, value)
        offset = zf.getinfo("train/questions.jsonl").header_offset
    good = stream.getvalue()
    corrupt = bytearray(good)
    filename_length, extra_length = struct.unpack_from("<HH", corrupt, offset + 26)
    corrupt[offset + 30 + filename_length + extra_length + bad_offset] = bad_byte
    corrupt = bytes(corrupt)
    second = good if recover else corrupt
    calls = _url_responses(monkeypatch, [(corrupt, len(corrupt)), (second, len(second))])
    if recover:
        split = runtime.ensure_dataset(tmp_path, "train", "https://example.invalid/train.zip", attempts=2)
        assert (split / "data/biz/source.csv").read_text() == "a\n1\n"
        assert (tmp_path / "train.zip").read_bytes() == good
    else:
        with pytest.raises(RuntimeError, match="dataset"):
            runtime.ensure_dataset(tmp_path, "train", "https://example.invalid/train.zip", attempts=2)
        assert not (tmp_path / "train.zip").exists()
        assert not (tmp_path / "train").exists()
    assert len(calls) == 2
    assert not (tmp_path / "train.zip.part").exists()


_REQUIRED_ROOT_FILES = [("train", "answers.jsonl"), ("train", "rulebook.md"), ("train", "calendar.csv"),
                        ("public_test", "rulebook.md"), ("public_test", "calendar.csv")]


@pytest.mark.parametrize("split,missing", _REQUIRED_ROOT_FILES)
def test_dataset_repairs_existing_split_missing_required_root_file(tmp_path, monkeypatch, split, missing):
    from scripts import molab_runtime as runtime
    entries = _dataset_entries(split)
    for name, value in entries.items():
        if name != f"{split}/{missing}":
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value)
    good = _archive(entries)
    calls = _url_responses(monkeypatch, [(good, len(good))])
    target = runtime.ensure_dataset(tmp_path, split, "https://example.invalid/data.zip")
    assert (target / missing).read_text() == entries[f"{split}/{missing}"]
    assert len(calls) == 1


@pytest.mark.parametrize("split,missing", _REQUIRED_ROOT_FILES)
def test_dataset_rejects_archive_missing_required_root_file(tmp_path, monkeypatch, split, missing):
    from scripts import molab_runtime as runtime
    entries = _dataset_entries(split)
    del entries[f"{split}/{missing}"]
    incomplete = _archive(entries)
    calls = _url_responses(monkeypatch, [(incomplete, len(incomplete))] * 2)
    with pytest.raises(RuntimeError, match="dataset"):
        runtime.ensure_dataset(tmp_path, split, "https://example.invalid/data.zip", attempts=2)
    assert len(calls) == 2
    assert not (tmp_path / split).exists()
    assert not (tmp_path / f"{split}.zip").exists()
    assert not (tmp_path / f"{split}.zip.part").exists()


@pytest.mark.parametrize("answers", ["", "not JSON\n"])
def test_dataset_rejects_archive_with_empty_or_invalid_train_answers(tmp_path, monkeypatch, answers):
    from scripts import molab_runtime as runtime
    entries = _dataset_entries("train")
    entries["train/answers.jsonl"] = answers
    invalid = _archive(entries)
    calls = _url_responses(monkeypatch, [(invalid, len(invalid))])
    with pytest.raises(RuntimeError, match="dataset"):
        runtime.ensure_dataset(tmp_path, "train", "https://example.invalid/data.zip", attempts=1)
    assert len(calls) == 1
    assert not (tmp_path / "train").exists()
    assert not (tmp_path / "train.zip.part").exists()


def test_dataset_accepts_public_split_without_answers_or_every_question_business(tmp_path, monkeypatch):
    from scripts import molab_runtime as runtime
    entries = _dataset_entries("public_test")
    entries["public_test/questions.jsonl"] = '{"id": 1, "business_id": "absent"}\n'
    good = _archive(entries)
    calls = _url_responses(monkeypatch, [(good, len(good))])
    target = runtime.ensure_dataset(tmp_path, "public_test", "https://example.invalid/public.zip")
    assert (target / "questions.jsonl").read_text() == '{"id": 1, "business_id": "absent"}\n'
    assert not (target / "answers.jsonl").exists()
    assert not (target / "data/absent").exists()
    assert len(calls) == 1
