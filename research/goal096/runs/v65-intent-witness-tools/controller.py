"""Record actual exits for two source-only contract diagnostic children."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import subprocess

CONTROL = Path(__file__).resolve().parent
BASE = Path('/marimo/goal096-v65-intent-witness-v1')
BINDING = 'ac47cf66e7be945568e2814094e7a973b7f4298149eaa436c8d8e65afb48d33f'


def write(name, value):
    with (CONTROL / name).open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')


def run(version):
    assert hashlib.sha256((BASE / 'BINDING.json').read_bytes()).hexdigest() == BINDING
    env = os.environ.copy()
    for key in ('HF_TOKEN', 'GH_TOKEN', 'GITHUB_TOKEN', 'MARIMO_TOKEN', 'HUGGING_FACE_HUB_TOKEN'):
        env.pop(key, None)
    env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONHASHSEED='0', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    argv = ['/marimo/zaic26-evaluation-venv/bin/python', '-B', str(BASE / 'worker.py'),
            '--version', version, '--binding-sha256', BINDING]
    with (CONTROL / (version + '.stdout')).open('xb') as out, (CONTROL / (version + '.stderr')).open('xb') as err:
        child = subprocess.Popen(argv, env=env, cwd=BASE, stdout=out, stderr=err, start_new_session=True)
        birth = int(Path('/proc', str(child.pid), 'stat').read_text().rsplit(')', 1)[1].split()[19])
        launch = dict(version=version, pid=child.pid, pgid=os.getpgid(child.pid), start_ticks=birth,
                      argv=argv, started_utc=datetime.now(timezone.utc).isoformat(), binding_sha256=BINDING)
        write(version + '-launch.json', launch)
        code = child.wait()
    result = dict(launch, returncode=code, observed_finished_utc=datetime.now(timezone.utc).isoformat())
    write(version + '-result.json', result)
    print(json.dumps(result), flush=True)
    return code


if __name__ == '__main__':
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(run, ['V64', 'V65']))
    raise SystemExit(0 if codes == [0, 0] else 1)
