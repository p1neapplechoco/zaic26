"""Public pinned asset preparation only: no model import, load, serving or generation."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import time

REPO = 'Qwen/Qwen3.5-9B'
REVISION = 'c202236235762e1c871ad0ccb60c8ee5ba337b9a'
ROOT = Path('/marimo/goal096-models/qwen35-c20223623576')
ASSETS = Path(__file__).with_name('ASSETS.json')
ASSETS_SHA = 'bb1a49207b4e7b65bcad9fc3ef13a1ff1fd780d57b7770115ae8b3e49cfddb55'


def require(value, reason):
    if not value: raise ValueError(reason)


def immutable(path, value):
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    if path.exists(): require(path.read_bytes() == raw, 'immutable receipt differs')
    else:
        pending = ROOT / '.cache/receipts' / (str(time.time_ns()) + '.pending')
        pending.parent.mkdir(parents=True, exist_ok=True)
        with pending.open('xb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(pending, path)  # All receipt writers hold the owned-root lock.


def identity(info):
    return tuple(getattr(info, k) for k in ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns'))


def verify(path, expected):
    require(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)), 'regular owned asset')
    before = path.stat(); require(before.st_nlink == 1 and before.st_size == expected['bytes'], 'asset size/link differs')
    h = hashlib.sha256(); git = hashlib.sha1(b'blob ' + str(before.st_size).encode() + b'\0')
    with path.open('rb') as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before), 'asset changed before open')
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
            if not expected['lfs_sha256']: git.update(chunk)
    after = path.stat()
    require(not path.is_symlink() and after.st_nlink == 1 and identity(after) == identity(before), 'asset changed during verification')
    require(h.hexdigest() == expected['lfs_sha256'] if expected['lfs_sha256'] else git.hexdigest() == expected['git_blob_sha1'], 'asset digest differs')
    return dict(bytes=before.st_size, sha256=h.hexdigest(), git_blob_sha1=expected['git_blob_sha1'], lfs_sha256=expected['lfs_sha256'])


def run():
    proof_raw = ASSETS.read_bytes(); require(hashlib.sha256(proof_raw).hexdigest() == ASSETS_SHA, 'asset proof pin')
    proof = json.loads(proof_raw); require(proof['repo'] == REPO and proof['revision'] == REVISION and len(proof['files']) == 13, 'fixed asset set')
    require(not any(p.is_symlink() for p in (ROOT, *ROOT.parents)), 'owned root must not follow links')
    owner = dict(repo=REPO, revision=REVISION, assets_sha256=ASSETS_SHA, model_root=str(ROOT))
    if ROOT.exists():
        require(ROOT.is_dir() and ((ROOT / 'OWNER.json').exists() or not any(ROOT.iterdir())), 'foreign target cannot be adopted')
        require(all(not p.is_symlink() and (not p.is_file() or p.stat().st_nlink == 1) for p in ROOT.rglob('*')), 'linked owned input')
        require({p.name for p in ROOT.iterdir()} <= set(proof['files']) | {'OWNER.json', 'MODEL_MANIFEST.json', '.lock', '.cache', 'attempts'}, 'foreign owned-root entry')
    ROOT.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(ROOT / '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), 'r+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        immutable(ROOT / 'OWNER.json', owner)
        attempt = ROOT / 'attempts' / (str(time.time_ns()) + '-' + str(os.getpid())); attempt.mkdir(parents=True)
        result = dict(status='RUNNING', pid=os.getpid(), pgid=os.getpgid(0), start_ticks=int(Path('/proc/self/stat').read_text().rsplit(')', 1)[1].split()[19]),
            repo=REPO, revision=REVISION, started_utc=datetime.now(timezone.utc).isoformat(), model_generation_calls=0, model_loaded=False, quality_measured=False)
        try:
            for key in ['HF_TOKEN', 'HUGGING_FACE_HUB_TOKEN']: os.environ.pop(key, None)
            os.environ.update(HF_HOME=str(ROOT / '.cache/hf-home'), HF_HUB_CACHE=str(ROOT / '.cache/hub'),
                HF_XET_CACHE=str(ROOT / '.cache/xet'), HF_HUB_DISABLE_IMPLICIT_TOKEN='1')
            from huggingface_hub import HfApi, hf_hub_download
            info = HfApi(token=False).model_info(REPO, revision=REVISION, files_metadata=True, token=False)
            require(info.sha == REVISION and info.last_modified.isoformat() == proof['revision_last_modified']
                and info.last_modified < datetime(2026, 10, 1, tzinfo=timezone.utc), 'revision/release differs')
            require(type(info.safetensors.total) is int and info.safetensors.total == proof['total_parameters'] == 9653104368
                and info.safetensors.total <= 15000000000 and info.safetensors.parameters == proof['parameter_dtypes'], 'full parameter eligibility differs')
            remote = {x.rfilename: x for x in info.siblings}
            require(len(remote) == len(info.siblings) and set(remote) == set(proof['files']) | set(proof['ignored_files']), 'remote asset inventory differs')
            for name, expected in proof['files'].items():
                r = remote[name]
                require((r.size, r.blob_id, getattr(r.lfs, 'sha256', None)) == (expected['bytes'], expected['git_blob_sha1'], expected['lfs_sha256']), 'remote file pin differs')
            complete = (ROOT / 'MODEL_MANIFEST.json').exists(); files = {}
            names = sorted(proof['files'], key=lambda n: (n != 'model.safetensors.index.json', n.endswith('.safetensors'), n))
            for name in names:
                expected = proof['files'][name]; path = ROOT / name; verified = None
                if path.exists():
                    try: verified = verify(path, expected)
                    except ValueError:
                        if complete: raise
                require(not complete or verified is not None, 'completed checkpoint missing asset')
                if verified is None:
                    downloaded = hf_hub_download(REPO, name, revision=REVISION, token=False, local_dir=str(ROOT), force_download=path.exists())
                    require(Path(downloaded) == path, 'download escaped owned root')
                    verified = verify(path, expected)
                files[name] = verified
                if name == 'model.safetensors.index.json':
                    index = json.loads(path.read_bytes()); weights = {n for n in proof['files'] if n.endswith('.safetensors')}
                    require(index['metadata']['total_size'] == proof['tensor_data_bytes'] == 19306216416
                        and set(index['weight_map'].values()) == weights and len(weights) == 4
                        and any(k.startswith('mtp.') for k in index['weight_map']) and any('.visual.' in k for k in index['weight_map']), 'complete vision/MTP tensor index required')
            manifest = dict(repo=REPO, revision=REVISION, total_parameters=9653104368, tensor_data_bytes=19306216416,
                shard_file_bytes=proof['shard_file_bytes'], runtime_asset_bytes=proof['runtime_asset_bytes'], assets_sha256=ASSETS_SHA,
                full_checkpoint_including_vision_and_MTP=True, files=files, model_loaded=False, quality_measured=False)
            immutable(ROOT / 'MODEL_MANIFEST.json', manifest)
            result.update(status='MODEL_ASSETS_VERIFIED', manifest_sha256=hashlib.sha256((ROOT / 'MODEL_MANIFEST.json').read_bytes()).hexdigest(),
                files_verified=len(files), public_read_token=False)
        except BaseException as error:
            result.update(status='FAILED', error_type=type(error).__name__, error_errno=getattr(error, 'errno', None))
            raise
        finally:
            result['finished_utc'] = datetime.now(timezone.utc).isoformat()
            immutable(attempt / 'RESULT.json', result)
        print(json.dumps(result, sort_keys=True)); return result


if __name__ == '__main__':
    try: run()
    except BaseException: sys.exit(1)
