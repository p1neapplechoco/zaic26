"""Retain the actual namespace process exit independently of notebook execution."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

root = Path(__file__).resolve().parent
argv = ['unshare', '--user', '--map-users=0:0:65536', '--map-groups=0:0:65536',
        '--mount', '--net', '--pid', '--fork', '--mount-proc', sys.executable, str(root / 'namespace.py')]
started = time.monotonic()
with (root / 'namespace.log').open('a') as stream:
    child = subprocess.Popen(argv, stdout=stream, stderr=subprocess.STDOUT)
    (root / 'launch.json').write_text(json.dumps({'pid': child.pid, 'worker_pid': os.getpid(),
        'argv': argv, 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}) + '\n')
    returncode = child.wait()
(root / 'namespace-exit.json').write_text(json.dumps({'returncode': returncode,
    'wall_seconds': time.monotonic() - started,
    'completed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}) + '\n')
raise SystemExit(returncode)
