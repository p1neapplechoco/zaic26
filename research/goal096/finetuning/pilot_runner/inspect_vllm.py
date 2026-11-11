#!/usr/bin/env python3
"""Static installed-code receipts only: never import vLLM model/CUDA classes."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path


def inspect():
    try:
        distribution = importlib.metadata.distribution('vllm')
    except importlib.metadata.PackageNotFoundError:
        return {'installed': False, 'adapter_serving_verified': False,
                'remaining': 'Run this zero-load inspector on the root-owned actual serving environment.'}
    package = Path(distribution.locate_file('vllm'))
    model_root = package / 'model_executor/models'
    selected = {model_root / 'registry.py', model_root / 'interfaces.py'}
    selected.update(model_root.glob('*gemma4*.py'))
    for folder in (package / 'lora', package / 'config'):
        selected.update(p for p in folder.glob('**/*.py') if any(x in p.name for x in ('manager', 'model', 'lora', 'config')))
    keys = ('Gemma4Unified', 'SupportsLoRA', 'supported_lora_modules', 'packed_modules_mapping',
            'hf_to_vllm_mapper', 'qkv_proj', 'q_proj', 'v_proj', 'embed_tokens', 'max_lora_rank')
    receipts = []
    for path in sorted(selected):
        if not path.is_file() or path.stat().st_size > 2 * 1024**2: continue
        text = path.read_text(); lines = text.splitlines()
        hits = [{'line': i + 1, 'text': line.strip()[:300]} for i, line in enumerate(lines) if any(key in line for key in keys)]
        receipts.append({'file': str(path.relative_to(package)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                         'hits': hits[:80]})
    return {'installed': True, 'version': distribution.version, 'package': str(package), 'source_files': receipts,
        'imports_of_model_or_CUDA_classes': 0, 'adapter_serving_verified': False,
        'remaining': ['Read the resolved wrapper/text inheritance and effective SupportsLoRA implementation.',
            'Verify HF text q/v mapping into fused qkv and40 v versus48 q projections.',
            'Verify rank8,dtype,tied embeddings and adapter prefix mapping against the actual adapter.',
            'After separate authorization, compare no-adapter and adapter requests under the same LoRA-enabled engine.']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.output.open('x') as stream: json.dump(inspect(), stream, indent=2)
