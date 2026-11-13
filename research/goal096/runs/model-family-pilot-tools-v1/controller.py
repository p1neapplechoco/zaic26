"""One family/phase, one actual child wait; grading remains a separate root gate."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

def require(value, reason):
    if not value: raise ValueError(reason)
def sha(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()
def read(path): return json.loads(Path(path).read_bytes())
def write(path, value):
    with Path(path).open('x') as stream: json.dump(value, stream, indent=2); stream.write('\n')
def now(): return datetime.now(timezone.utc).isoformat()

def preflight_admitted(base, family, binding_sha, driver_sha):
    waited = read(base/'control/preflight'/family/'RESULT.json'); path = base/'out/preflight'/family/'RESULT.json'; result = read(path)
    require(type(waited['returncode']) is int and waited['returncode'] == 0 and waited['family'] == family
        and waited['binding_sha256'] == binding_sha and waited['driver_sha256'] == driver_sha
        and waited['result_sha256'] == sha(path) and type(waited['pid']) is int and waited['pid'] > 1
        and type(waited['start_ticks']) is int and waited['start_ticks'] > 0, 'actual same-binding preflight wait')
    require(result['status'] == 'PASS_SOURCE_ONLY_PREFLIGHT' and result['protected_unchanged'] is True
        and result['generation_calls'] == 0 and result['selected'] == 160, 'complete source-only preflight')

def main(a):
    driver = Path(__file__).with_name('driver.py')
    require(sha(a.binding) == a.binding_sha256 and sha(driver) == a.driver_sha256, 'exact binding/driver pins')
    binding = read(a.binding); require(binding.get('family') == a.family, 'family binding')
    base = Path(binding['native_root'])
    if a.mode == 'inference': preflight_admitted(base, a.family, a.binding_sha256, a.driver_sha256)
    control = base/'control'/a.mode/a.family; control.parent.mkdir(parents=True, exist_ok=True); control.mkdir()
    env = os.environ.copy()
    for key in ['HF_TOKEN', 'GH_TOKEN', 'GITHUB_TOKEN', 'MARIMO_TOKEN', 'HUGGING_FACE_HUB_TOKEN']: env.pop(key, None)
    env.update(PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    argv = ['/marimo/zaic26-evaluation-venv/bin/python', '-B', '-I', str(driver), '--binding', str(a.binding), '--binding-sha256', a.binding_sha256, '--family', a.family, '--mode', a.mode]
    with (control/'stdout').open('xb') as stdout, (control/'stderr').open('xb') as stderr:
        child = subprocess.Popen(argv, cwd=base, env=env, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, start_new_session=True)
        fields = Path('/proc', str(child.pid), 'stat').read_text().rsplit(')', 1)[1].split()
        launch = dict(family=a.family, mode=a.mode, pid=child.pid, pgid=os.getpgid(child.pid), start_ticks=int(fields[19]), argv=argv, binding_sha256=a.binding_sha256, driver_sha256=a.driver_sha256, started_utc=now())
        write(control/'LAUNCH.json', launch); rc = child.wait()
    result = base/'out'/a.mode/a.family/'RESULT.json'
    receipt = dict(**launch, returncode=rc, finished_utc=now(), stdout_sha256=sha(control/'stdout'), stderr_sha256=sha(control/'stderr'))
    if result.exists(): receipt.update(result_sha256=sha(result), status=read(result)['status'])
    write(control/'RESULT.json', receipt)
    require(type(rc) is int and rc == 0, 'actual child exit zero')
    expected = 'PASS_SOURCE_ONLY_PREFLIGHT' if a.mode == 'preflight' else 'COMPLETE_UNSCORED_DEV160_FAMILY'
    require(receipt.get('status') == expected and read(result)['protected_unchanged'] is True, 'completed protected family phase')
    write(control/'COMPLETE.json', dict(status='ACTUAL_FAMILY_CHILD_EXIT_ZERO', family=a.family, mode=a.mode, result_sha256=sha(control/'RESULT.json'), finished_utc=now()))

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binding', type=Path, required=True); p.add_argument('--binding-sha256', required=True); p.add_argument('--driver-sha256', required=True)
    p.add_argument('--family', choices=('gemma', 'qwen35'), required=True); p.add_argument('--mode', choices=('preflight', 'inference'), required=True)
    main(p.parse_args())
