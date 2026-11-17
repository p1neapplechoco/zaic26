"""Wait for the pinned local server, then evaluate and score all suites."""
from pathlib import Path
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = Path('/marimo/v46-synthetic-eval-20261116')


def status(phase, **details):
    target = ROOT / 'evaluation-status.json'
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps({'phase': phase, 'pid': os.getpid(), 'updated_unix': time.time(), **details}, indent=2))
    temporary.replace(target)
    print(phase, details, flush=True)


def main():
    status('waiting_for_model')
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3) as response:
                if response.status == 200:
                    break
        except Exception:
            pass
        time.sleep(5)
    else:
        status('failed', reason='model startup timed out')
        return 2
    for phase, script in [('inference', 'run_evaluation.py'), ('scoring', 'score_evaluation.py')]:
        status(phase)
        with (ROOT / f'{phase}.log').open('ab') as stream:
            result = subprocess.run([sys.executable, str(ROOT / script), '--root', str(ROOT)],
                                    stdout=stream, stderr=subprocess.STDOUT, env=dict(os.environ))
        if result.returncode:
            status('failed', failed_stage=phase, returncode=result.returncode)
            return result.returncode
    status('complete')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
