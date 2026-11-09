"""Process locks, explicit private Hub checkpoints, and verified dataset downloads."""
from contextlib import contextmanager
import fcntl
import hashlib
import http.client
import json
import lzma
import math
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import threading
import urllib.request
import zipfile
import zlib


# Keep owned handles across reactive notebook reruns in this kernel only.
MODEL_SERVERS = {}


def HfApi():
    """Keep Hub imports and authentication lazy, and the transport replaceable."""
    from huggingface_hub import HfApi as Api
    return Api()


def hf_hub_download(**kwargs):
    from huggingface_hub import hf_hub_download as download
    return download(**kwargs)


@contextmanager
def experiment_lock(directory):
    """Reject overlapping runs; the kernel releases ownership after a crash."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".experiment.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"experiment already locked: {directory}") from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def copy_complete(source, destination):
    """Atomically copy the initial bytes, keeping only newline-terminated JSONL."""
    source, destination = Path(source), Path(destination)
    with source.open("rb") as stream:
        payload = stream.read(os.fstat(stream.fileno()).st_size)
    if source.suffix == ".jsonl" or destination.suffix == ".jsonl":
        payload = payload[:payload.rfind(b"\n") + 1]
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
    return destination


def _relative(value):
    value = str(value)
    if (not value or "\\" in value or "\x00" in value
            or any(part in {"", ".", "..", ".git"} for part in value.split("/"))
            or ":" in value.split("/")[0]):
        raise ValueError(f"unsafe relative artifact path: {value!r}")
    return value


class HubCheckpoint:
    """Mirror only named artifacts using a fresh immutable snapshot per upload."""
    def __init__(self, repo_id, prefix, files, interval_seconds=180, api=None):
        self.repo_id, self.prefix, self.files = repo_id, _relative(prefix), files
        self.interval_seconds = float(interval_seconds)
        if not math.isfinite(self.interval_seconds) or self.interval_seconds <= 0:
            raise ValueError("checkpoint interval must be positive and finite")
        self.api = api
        self.last_revision = self.last_error = None
        self.upload_count = 0
        self._lock = threading.Lock()
        if not callable(files):
            self._mapping()

    def _mapping(self):
        files = self.files() if callable(self.files) else self.files
        return {_relative(name): Path(path) for name, path in files.items()}

    def _private_api(self):
        if self.api is None:
            self.api = HfApi()
        self.api.create_repo(self.repo_id, private=True, exist_ok=True, repo_type="model")
        info = self.api.repo_info(self.repo_id, repo_type="model")
        if info.private is not True:
            raise ValueError(f"checkpoint repository must be private: {self.repo_id}")
        return info

    def flush(self, final=False):
        """Attempt a backup; final backups retry three times then raise visibly."""
        with self._lock:
            for _ in range(3 if final else 1):
                try:
                    self._private_api()
                    with tempfile.TemporaryDirectory(prefix="molab-checkpoint-") as folder:
                        names = []
                        for name, source in self._mapping().items():
                            if not source.exists():
                                continue
                            if not source.is_file():
                                raise ValueError(f"checkpoint artifact must be a file: {source}")
                            copy_complete(source, Path(folder) / name)
                            names.append(name)
                        if names:
                            result = self.api.upload_folder(
                                repo_id=self.repo_id, repo_type="model", folder_path=folder,
                                path_in_repo=self.prefix, allow_patterns=names,
                                commit_message="Molab final checkpoint" if final else "Molab progress checkpoint")
                            self.last_revision = getattr(result, "oid", None) or getattr(result, "commit_oid", None)
                            self.upload_count += 1
                    self.last_error = None
                    return True
                except ValueError as exc:
                    self.last_error = exc
                    raise
                except Exception as exc:
                    self.last_error = exc
            print(f"checkpoint failed: {self.last_error}", file=sys.stderr, flush=True)
            if final:
                raise RuntimeError("final checkpoint failed after 3 attempts") from self.last_error
            return False

    def restore(self):
        """Restore missing mapped files at one pinned revision, retaining local progress."""
        with self._lock:
            try:
                info = self._private_api()
                self.last_revision = info.sha
                available = set(self.api.list_repo_files(self.repo_id, repo_type="model", revision=info.sha))
                restored = []
                for name, target in self._mapping().items():
                    if target.exists():
                        if target.suffix == ".jsonl":
                            copy_complete(target, target)
                        continue
                    remote = f"{self.prefix}/{name}"
                    if remote not in available:
                        continue
                    cached = hf_hub_download(repo_id=self.repo_id, repo_type="model", filename=remote, revision=info.sha)
                    copy_complete(cached, target)
                    restored.append(name)
                self.last_error = None
                return restored
            except Exception as exc:
                self.last_error = exc
                raise

    @contextmanager
    def periodic(self):
        """Back up during blocking inference; stop and join even when inference raises."""
        stopped = threading.Event()
        def tick():
            while not stopped.wait(self.interval_seconds):
                try:
                    self.flush()
                except Exception as exc:
                    self.last_error = exc
                    print(f"checkpoint failed: {exc}", file=sys.stderr, flush=True)
        worker = threading.Thread(target=tick, name="molab-checkpoint", daemon=True)
        worker.start()
        try:
            yield self
        finally:
            stopped.set()
            worker.join()


def _prepared(directory):
    try:
        for name in ("rulebook.md", "calendar.csv"):
            if not (directory / name).read_text(encoding="utf-8").strip():
                return False
        records = ["questions.jsonl"] + (["answers.jsonl"] if directory.name == "train" else [])
        for name in records:
            rows = [json.loads(line) for line in (directory / name).read_text(encoding="utf-8").splitlines() if line.strip()]
            if not rows:
                return False
        return any(path.is_file() for path in (directory / "data").rglob("*"))
    except (OSError, ValueError):
        return False


def _extract(archive, destination, split):
    with zipfile.ZipFile(archive) as zf:
        for member in zf.infolist():
            _relative(member.filename.rstrip("/"))
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError("dataset archive contains a symbolic link")
        if zf.testzip() is not None:
            raise ValueError("dataset archive failed CRC validation")
        zf.extractall(destination)
    candidates = [path.parent for path in destination.rglob("questions.jsonl")
                  if path.parent.name == split and _prepared(path.parent)]
    if len(candidates) != 1:
        raise ValueError(f"dataset archive must contain one complete {split} split")
    return candidates[0]


def ensure_dataset(data_dir, split, url, attempts=3):
    """Reuse prepared data, or verify a bounded download before atomic installation."""
    if "/" in _relative(split) or attempts < 1:
        raise ValueError("split must be one directory and attempts must be positive")
    data_dir = Path(data_dir)
    target = data_dir / split
    if _prepared(target):
        return target
    data_dir.mkdir(parents=True, exist_ok=True)
    archive, partial = data_dir / f"{split}.zip", data_dir / f"{split}.zip.part"
    last_error = None
    for _ in range(attempts):
        try:
            candidate_archive = archive
            if not archive.exists():
                with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as stream:
                    shutil.copyfileobj(response, stream)
                    expected = response.headers.get("Content-Length")
                if expected is not None and partial.stat().st_size != int(expected):
                    raise ValueError("dataset download length does not match Content-Length")
                candidate_archive = partial
            with tempfile.TemporaryDirectory(prefix=f".{split}-", dir=data_dir) as folder:
                candidate = _extract(candidate_archive, Path(folder), split)
                if candidate_archive == partial:
                    partial.replace(archive)
                if target.exists():
                    shutil.rmtree(target)
                candidate.replace(target)
            with archive.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            provenance = data_dir / f"{split}.source.json"
            provenance.write_text(json.dumps({"url": url, "sha256": digest, "bytes": archive.stat().st_size}) + "\n")
            return target
        except (OSError, ValueError, zipfile.BadZipFile, EOFError,
                http.client.HTTPException, zlib.error, lzma.LZMAError) as exc:
            last_error = exc
            partial.unlink(missing_ok=True)
            archive.unlink(missing_ok=True)
    raise RuntimeError(f"dataset {split} failed after {attempts} attempts") from last_error
