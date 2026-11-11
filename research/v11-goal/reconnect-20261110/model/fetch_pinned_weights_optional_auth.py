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
ROOT = Path('/marimo/zaic26-v6')
OUT = ROOT / 'local/v8-goal/weight-recovery'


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


if __name__ == '__main__':
    main()
