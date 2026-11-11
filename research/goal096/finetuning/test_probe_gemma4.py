"""Offline research probe; never loads a pretrained model or calls a server."""
import importlib.util
import os
from pathlib import Path


def test_synthetic_config_and_continuation_safeguards():
    path = Path(__file__).with_name('probe_gemma4.py')
    assert path.exists(), 'bounded compatibility probe is missing'
    spec = importlib.util.spec_from_file_location('probe_gemma4', path)
    probe = importlib.util.module_from_spec(spec)
    environment = {key: os.environ.get(key) for key in ('HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE', 'CUDA_VISIBLE_DEVICES')}
    spec.loader.exec_module(probe)
    assert {key: os.environ.get(key) for key in environment} == environment
    assert probe.checked_vocab_size(262144) == 262144
    try:
        probe.checked_vocab_size(1000000)
    except ValueError:
        pass
    else:
        raise AssertionError('oversized synthetic embedding was allowed')
