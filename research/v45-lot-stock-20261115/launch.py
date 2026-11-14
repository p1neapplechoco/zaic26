"""Record the actual recovery worker exit without exposing credentials to it."""
import json
import os
from pathlib import Path
import subprocess
import time

root = Path(__file__).resolve().parent
(root / 'offline-home').mkdir(exist_ok=True)
argv = ['unshare', '--user', '--map-root-user', '--mount', '--net', '--pid', '--fork', '--mount-proc',
        str(root / 'env/bin/python'), '-u', str(root / 'gpu_lot_worker.py')]
env = {'PATH': str(root / 'env/bin') + ':/usr/local/bin:/usr/bin:/bin', 'HOME': str(root / 'offline-home'),
       'PYTHONUNBUFFERED': '1', 'PYTHONHASHSEED': '0', 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
       'HF_HUB_DISABLE_TELEMETRY': '1', 'DO_NOT_TRACK': '1', 'VLLM_NO_USAGE_STATS': '1',
       'FLASHINFER_NO_DOWNLOAD': '1', 'MODEL_PATH': str(root / 'models/gemma'), 'TENSOR_PARALLEL_SIZE': '1',
       'MODEL_REVISION': '43c9d014b231474fa7212dbb48a762566c2b255d',
       'TOKENIZER_REVISION': '43c9d014b231474fa7212dbb48a762566c2b255d'}
for name in ['LD_LIBRARY_PATH', 'CUDA_HOME', 'CUDA_PATH']:
    if os.environ.get(name):
        env[name] = os.environ[name]
began = time.monotonic()
with (root / 'worker.log').open('a') as stream:
    child = subprocess.Popen(argv, stdout=stream, stderr=subprocess.STDOUT, env=env, cwd=root)
    try:
        try:
            start_ticks = Path(f'/proc/{child.pid}/stat').read_text().split()[21]
        except FileNotFoundError:
            start_ticks = None
        (root / 'worker-launch.json').write_text(json.dumps({'pid': child.pid,
            'start_ticks': start_ticks, 'argv': argv,
            'network': 'private loopback-only namespace', 'credential_environment_present': False}, indent=2) + '\n')
    finally:
        code = child.wait()
        (root / 'worker-exit.json').write_text(json.dumps({'returncode': code, 'pid': child.pid,
            'wall_s': time.monotonic() - began}, indent=2) + '\n')
raise SystemExit(code)
