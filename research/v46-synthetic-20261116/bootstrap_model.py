"""Recover the pinned checkpoint over HTTP ranges; never log credentials/URLs."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import threading
import time

import requests

REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
SIZE = 23919549408
SHA256 = '5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d'
CHUNK = 64 * 1024 * 1024
REQUEST_BYTES = 4 * 1024 * 1024
ROOT = Path('/marimo/v46-synthetic-eval-20261116')
OUT = ROOT / 'model'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / 'model.safetensors.partial'
    status_path = OUT / 'status.json'
    status = {'pid': os.getpid(), 'phase': 'downloading', 'revision': REVISION,
              'expected_bytes': SIZE, 'expected_sha256': SHA256,
              'started_unix': time.time(), 'completed_parts': {}}
    if status_path.exists():
        previous = json.loads(status_path.read_text())
        if previous.get('phase') == 'complete':
            print('WEIGHT_RECOVERY_ALREADY_COMPLETE', flush=True)
            return
        assert previous['revision'] == REVISION and previous['expected_sha256'] == SHA256
        status['completed_parts'] = previous['completed_parts']
    lock = threading.Lock()

    def save():
        status['completed_bytes'] = sum(v['bytes'] for v in status['completed_parts'].values())
        temp = status_path.with_suffix('.tmp')
        temp.write_text(json.dumps(status, indent=2) + '\n')
        temp.replace(status_path)

    fd = os.open(target, os.O_CREAT | os.O_RDWR, 0o600)
    os.ftruncate(fd, SIZE)
    for key, part in status['completed_parts'].items():
        start = int(key) * CHUNK
        if hashlib.sha256(os.pread(fd, part['bytes'], start)).hexdigest() != part['sha256']:
            raise RuntimeError('saved range hash mismatch; refusing recovery')
    save()

    def fetch(index):
        start, end = index * CHUNK, min((index + 1) * CHUNK, SIZE) - 1
        for attempt in range(3):
            try:
                digest, count = hashlib.sha256(), 0
                for request_start in range(start, end + 1, REQUEST_BYTES):
                    request_end = min(request_start + REQUEST_BYTES - 1, end)
                    url = (f'https://huggingface.co/google/gemma-4-12B-it/resolve/{REVISION}/model.safetensors'
                           f'?download=true&range_start={request_start}&range_attempt={attempt}&session={os.getpid()}')
                    headers = {'Range': f'bytes={request_start}-{request_end}', 'Accept-Encoding': 'identity'}
                    if os.environ.get('HF_TOKEN'):
                        headers['Authorization'] = 'Bearer ' + os.environ['HF_TOKEN']
                    request_clock = time.monotonic()
                    request_count = 0
                    with requests.get(url, headers=headers, stream=True, timeout=(15, 15)) as response:
                        if response.status_code != 206 or response.headers.get('Content-Range') != f'bytes {request_start}-{request_end}/{SIZE}':
                            raise RuntimeError('unexpected range response')
                        for block in response.iter_content(1024 * 1024):
                            if time.monotonic() - request_clock > 30:
                                raise TimeoutError('range exceeded wall-clock limit')
                            if request_count + len(block) > request_end - request_start + 1:
                                raise RuntimeError('range exceeds declared length')
                            written = os.pwrite(fd, block, start + count)
                            if written != len(block):
                                raise RuntimeError('short range write')
                            digest.update(block)
                            count += written
                            request_count += written
                        if request_count != request_end - request_start + 1:
                            raise RuntimeError('short range response')
                with lock:
                    status['completed_parts'][str(index)] = {'bytes': count, 'sha256': digest.hexdigest()}
                    save()
                    print('WEIGHT_RANGE', index, status['completed_bytes'], '/', SIZE, flush=True)
                return
            except Exception as error:
                # Request exceptions may contain signed URLs. Keep only their type.
                print('WEIGHT_RANGE_RETRY', index, attempt + 1, type(error).__name__, flush=True)
                if attempt == 2:
                    raise RuntimeError(f'range {index} failed after three attempts') from None

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(fetch, i) for i in range((SIZE + CHUNK - 1) // CHUNK)
                       if str(i) not in status['completed_parts']]
            for future in as_completed(futures):
                future.result()
        os.fsync(fd)
        status['phase'] = 'verifying'
        save()
        digest = hashlib.sha256()
        with target.open('rb') as stream:
            for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
                digest.update(block)
        if digest.hexdigest() != SHA256:
            raise RuntimeError('complete checkpoint SHA256 mismatch')
        target.rename(OUT / 'model.safetensors')
        status.update(phase='complete', verified_sha256=SHA256, finished_unix=time.time())
        save()
        print('WEIGHT_RECOVERY_VERIFIED', SHA256, flush=True)
    except Exception as error:
        status.update(phase='failed', error=f'{type(error).__name__}: {error}', finished_unix=time.time())
        save()
        raise
    finally:
        os.close(fd)




METADATA={'created_utc': '2026-11-10T08:08:15.386700+00:00', 'metadata_download_verified_in_this_task': False, 'metadata_files_sha256': {'chat_template.jinja': 'ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4', 'config.json': '478c46e8d2c52d5c2d85bf67e3b3e8c90e7c9d91086cee27e3c267907e936bd9', 'generation_config.json': 'a8349d9bd64cc5841297fcb5002f0fdc4749c473c8f1b10ea337f9ce4ee7014e', 'processor_config.json': '6b938e76555b3e9946890770e1abcd442a4718f34041a58e8139dc8ad34545c9', 'tokenizer.json': '9788bdb6a021b3170357cd3587b5d622b1177561ad3c5bf43d73728fd71aeacb', 'tokenizer_config.json': 'a62f4e85a47c0c136edaaa3a4f591fd6783717299a9def47e5ad03a49f6a5eb9'}, 'network_calls': 0, 'notes': ['This is the six nonweight files fingerprinted in the completed V8 model identity; README/license assets are not implied absent.', 'Root confirmed current anonymous official-HF range access; root owns any anonymous-capable recovery clone.'], 'repo_id': 'google/gemma-4-12B-it', 'revision': '43c9d014b231474fa7212dbb48a762566c2b255d', 'source_run_manifest': 'research/v8-goal/full-public-v8/records.run.json', 'source_run_manifest_sha256': '59185c8e6a01535af3743c6ea3d3e18d000e9f9a3703962f170f3c5912c45f0a', 'tokenizer_revision': '43c9d014b231474fa7212dbb48a762566c2b255d', 'weight': {'bytes': 23919549408, 'name': 'model.safetensors', 'sha256': '5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d'}}


def launch():
    import socket
    import subprocess
    import sys
    main()
    for name, expected in METADATA['metadata_files_sha256'].items():
        target = OUT / name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            continue
        url = f'https://huggingface.co/google/gemma-4-12B-it/resolve/{REVISION}/{name}'
        headers = {'Authorization': 'Bearer ' + os.environ['HF_TOKEN']} if os.environ.get('HF_TOKEN') else {}
        with requests.get(url, headers=headers, timeout=60) as response:
            if response.status_code != 200:
                raise RuntimeError(f'metadata download failed: {name}, HTTP {response.status_code}')
            content = response.content
        if hashlib.sha256(content).hexdigest() != expected:
            raise RuntimeError('metadata hash mismatch: ' + name)
        target.write_bytes(content)
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',8000)) == 0:
            raise RuntimeError('Port 8000 is occupied; existing service preserved')
    env = dict(os.environ)
    env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',VLLM_USE_FLASHINFER_SAMPLER='0',MODEL_REVISION=REVISION,TOKENIZER_REVISION=REVISION)
    args=[sys.executable,'-m','vllm.entrypoints.cli.main','serve',str(OUT),'--served-model-name','gemma-43c9d014b231-43c9d014b231','--port','8000','--max-model-len','32768','--gpu-memory-utilization','0.85','--max-num-seqs','48','--enable-prefix-caching','--reasoning-parser','gemma4']
    log=open(ROOT/'model-service.log','ab')
    proc=subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT,env=env,start_new_session=True)
    (ROOT/'model-service.json').write_text(json.dumps({'pid':proc.pid,'argv':args,'revision':REVISION,'weight_sha256':SHA256,'metadata_verified':True,'started_unix':time.time()},indent=2))
    print('VERIFIED_MODEL_SERVICE_STARTING', proc.pid, flush=True)

if __name__ == '__main__':
    launch()
