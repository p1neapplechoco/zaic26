"""Use the completed image filesystem and proven Molab namespace mount helpers."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess

RELEASE = Path('/marimo/v45-container-release')
EXPERIMENT = Path('/marimo/v45-no-examples-20261114')
spec = importlib.util.spec_from_file_location('image_validation_mounts', RELEASE / 'image-validate.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
rootfs = RELEASE / 'image-rootfs'
subprocess.run(['mount', '--make-rprivate', '/'], check=True)
assert [name for _, name in socket.if_nameindex()] == ['lo']
with socket.socket() as sock:
    sock.bind(('127.0.0.1', 0))
helper.mounts(rootfs, rootfs, readonly=True)
for name in ['tmp', 'run', 'root']:
    subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=8G,nosuid,nodev,mode=1777',
                    'tmpfs', str(rootfs / name)], check=True)
for name in ['dev', 'proc', 'sys']:
    helper.mounts('/' + name, rootfs / name, readonly=name == 'sys')
subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=8G,nosuid,nodev,mode=1777',
                'tmpfs', str(rootfs / 'dev/shm')], check=True)
helper.mounts(RELEASE / 'inputs/public_test', rootfs / 'data', readonly=True)
helper.mounts(EXPERIMENT, rootfs / 'result')
helper.mounts(EXPERIMENT / 'source', rootfs / 'result/source', readonly=True)
helper.mounts(RELEASE / 'gpu-driver-libraries', rootfs / 'opt/nvidia-driver', readonly=True)
env = helper.environment(RELEASE / 'context/Dockerfile')
env['MODEL_REVISION'] = env['TOKENIZER_REVISION'] = '43c9d014b231474fa7212dbb48a762566c2b255d'
(EXPERIMENT / 'namespace.json').write_text(json.dumps({'interfaces': [n for _, n in socket.if_nameindex()],
    'net_namespace': os.readlink('/proc/self/ns/net'), 'offline': True, 'tensor_parallel_size': 1,
    'filesystem': 'verified frozen V45 image mounted read-only with private writable result/tmp'}) + '\n')
os.execvp('chroot', ['chroot', str(rootfs), '/usr/bin/env', '-i',
          *[k + '=' + v for k, v in sorted(env.items())], '/bin/sh', '-c',
          'cd /result && exec /opt/venv/bin/python3 -u /result/experiment.py'])
