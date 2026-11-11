"""Verify the exact pinned local weights/metadata, then start one local model service."""
from pathlib import Path
import hashlib
import json
import os
import socket
import subprocess
import sys
import time

ROOT = Path('/marimo/v14-model')
WEIGHT = Path('/marimo/zaic26-v6/local/v8-goal/weight-recovery/model.safetensors')
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
SNAPSHOT = Path.home() / f'.cache/huggingface/hub/models--google--gemma-4-12B-it/snapshots/{REVISION}'
STATUS = ROOT / 'model-startup.json'
EXPECTED = '5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d'


def digest(path):
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            sha.update(block)
    return sha.hexdigest()


def main():
    status = {'phase': 'verifying', 'started_unix': time.time(), 'weight_sha256': EXPECTED}
    STATUS.write_text(json.dumps(status, indent=2))
    try:
        assert WEIGHT.stat().st_size == 23919549408 and digest(WEIGHT) == EXPECTED
        manifest = json.loads((ROOT / 'metadata-manifest.json').read_text())
        for name, expected in manifest['metadata_files_sha256'].items():
            assert digest(SNAPSHOT / name) == expected
        target = SNAPSHOT / 'model.safetensors'
        if target.exists():
            assert target.resolve() == WEIGHT.resolve() or digest(target) == EXPECTED
        else:
            target.symlink_to(WEIGHT)
        with socket.socket() as probe:
            probe.settimeout(2)
            if probe.connect_ex(('127.0.0.1', 8000)) == 0:
                raise RuntimeError('port 8000 already has a listener; preserving it')
        env = dict(os.environ)
        env.update(HF_HUB_OFFLINE='1', MODEL_PATH=str(SNAPSHOT), MODEL_REVISION=REVISION,
                   TOKENIZER_REVISION=REVISION, VLLM_USE_FLASHINFER_SAMPLER='0')
        argv = [sys.executable, '-m', 'vllm.entrypoints.cli.main', 'serve', 'google/gemma-4-12B-it',
                '--served-model-name', 'gemma-43c9d014b231-43c9d014b231',
                '--revision', REVISION, '--tokenizer-revision', REVISION,
                '--port', '8000', '--max-model-len', '32768', '--gpu-memory-utilization', '0.85',
                '--max-num-seqs', '48', '--enable-prefix-caching', '--reasoning-parser', 'gemma4']
        with (ROOT / 'model-service.log').open('xb') as log:
            process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, env=env)
        receipt = {'pid': process.pid, 'argv': argv, 'snapshot': str(SNAPSHOT),
                   'weight_sha256': EXPECTED, 'metadata_verified': True}
        (ROOT / 'model-service.pid.json').write_text(json.dumps(receipt, indent=2))
        status.update(phase='server_starting', pid=process.pid, snapshot=str(SNAPSHOT), finished_unix=time.time())
    except Exception as error:
        status.update(phase='failed', error_type=type(error).__name__, finished_unix=time.time())
        STATUS.write_text(json.dumps(status, indent=2))
        raise RuntimeError('model startup stopped: ' + type(error).__name__) from None
    STATUS.write_text(json.dumps(status, indent=2))
    print('VERIFIED_MODEL_SERVICE_STARTED', status['pid'], flush=True)


if __name__ == '__main__':
    main()
