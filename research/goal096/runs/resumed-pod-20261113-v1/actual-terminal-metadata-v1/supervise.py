"""Record actual native child exit status without changing the sealed runner."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, os, subprocess, sys

ROOT = Path('/marimo/goal096-v61-public-v1')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    mode = sys.argv[1]
    assert mode in {'preflight', 'inference'}
    commands = ROOT / 'DEPLOY_COMMANDS.json'
    spec = json.loads(commands.read_text())
    if mode == 'inference':
        preflight = json.loads((ROOT / 'preflight-result.json').read_text())
        assert preflight['returncode'] == 0 and preflight['status'] == 'passed'
        assert preflight['stdout_sha256'] == sha(ROOT / 'preflight.stdout')
        assert preflight['stderr_sha256'] == sha(ROOT / 'preflight.stderr')
        assert not (ROOT / 'run-v1').exists(), 'first run must use a fresh destination'
    argv = spec['check_inputs_argv' if mode == 'preflight' else 'inference_argv']
    env = dict(os.environ, **spec['environment'])
    for key in ('HF_TOKEN', 'GH_TOKEN', 'GITHUB_TOKEN', 'HUGGING_FACE_HUB_TOKEN', 'MARIMO_TOKEN'):
        env.pop(key, None)
    stdout, stderr = ROOT / (mode + '.stdout'), ROOT / (mode + '.stderr')
    started = datetime.now(timezone.utc).isoformat()
    with stdout.open('xb') as out, stderr.open('xb') as err:
        process = subprocess.Popen(argv, stdout=out, stderr=err, env=env, cwd=ROOT)
        stat = Path('/proc', str(process.pid), 'stat').read_text().rsplit(')', 1)[1].split()
        observation = {'pid': process.pid, 'pgid': os.getpgid(process.pid), 'start_ticks': int(stat[19]),
                       'argv': argv, 'started_utc': started, 'supervisor_sha256': sha(__file__),
                       'commands_sha256': sha(commands), 'mode': mode}
        with (ROOT / (mode + '-process.json')).open('x') as stream:
            json.dump(observation, stream, indent=2)
        returncode = process.wait()
    result = {**observation, 'returncode': returncode, 'status': 'passed' if returncode == 0 else 'failed',
              'finished_utc': datetime.now(timezone.utc).isoformat(),
              'stdout_sha256': sha(stdout), 'stderr_sha256': sha(stderr)}
    with (ROOT / (mode + '-result.json')).open('x') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps({'mode': mode, 'returncode': returncode, 'status': result['status']}), flush=True)
    return returncode


if __name__ == '__main__':
    raise SystemExit(main())
