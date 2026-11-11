#!/usr/bin/env python3
"""Assistant-only planner primitives. CLI never loads pretrained weights or uses GPUs.

Real training is deliberately not a CLI mode. gpu_preflight accepts an already
loaded, identity-verified model only when separately authorized by its caller.
"""
import argparse
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import re

TARGETS = r'^model\.language_model\.layers\.\d+\.self_attn\.(q_proj|v_proj)$'
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
TOKENIZER = Path.home() / ('.cache/huggingface/hub/models--google--gemma-4-12B-it/snapshots/' + REVISION)
BASE_PARAMETERS = 11_959_730_176
ADAPTER_PARAMETERS = 5_193_728
SEED = 20261111


def require(value, reason):
    if not value: raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode()).hexdigest()


def has_answers(value):
    if isinstance(value, dict):
        return bool(set(value) & {'answer', 'gold', 'prediction', 'expected_answer', 'correct', 'sql_results'}) \
            or any(has_answers(x) for x in value.values())
    return isinstance(value, list) and any(has_answers(x) for x in value)


def ids(value):
    return list(value['input_ids']) if hasattr(value, 'keys') else list(value)


def validate_row(row, tokenizer, maximum):
    require(not has_answers(row), 'answer_fields')
    require(row['split'] in {'train', 'validation'} and len(row['input_ids']) <= maximum, 'split_or_length')
    sequence, labels = row['input_ids'], row['labels']
    require(sequence and len(sequence) == len(labels) == len(row['attention_mask']), 'sequence_shapes')
    require(all(type(x) is int and x >= 0 for x in sequence) and row['attention_mask'] == [1] * len(sequence), 'no_padding_or_invalid_ids')
    positions = [i for i, x in enumerate(labels) if x != -100]
    require(positions and positions[0] > 0 and positions == list(range(positions[0], len(sequence))), 'contiguous_assistant_mask')
    require(row['loss_positions'] == positions and labels == [-100] * positions[0] + sequence[positions[0]:], 'labels_match_targets')
    require([m['role'] for m in row['messages']] == ['system', 'user'], 'initial_context_only')
    target = row['target_json']; plan = json.loads(target)
    require(isinstance(plan, dict) and not has_answers(plan), 'plan_target_only')
    prompt = ids(tokenizer.apply_chat_template(row['messages'], tokenize=True,
                    add_generation_prompt=True, enable_thinking=True))
    continuation = ids(tokenizer(target + '<turn|>', add_special_tokens=False))
    complete = ids(tokenizer.apply_chat_template(row['messages'] + [{'role': 'assistant', 'content': target}],
                    tokenize=True, add_generation_prompt=False, enable_thinking=True))
    require(sequence == prompt + continuation and complete[:len(sequence)] == sequence
            and sequence[-1] in tokenizer.all_special_ids and len(prompt) == positions[0], 'native_thinking_true_prefix')
    return row


def load_dataset(directory, expected, tokenizer):
    manifest_path = directory / 'manifest.json'
    require(sha(manifest_path) == expected['dataset_manifest_sha256'], 'dataset_manifest_pin')
    require(expected['model_revision'] == REVISION and set(expected['tokenizer']) ==
            {'config.json', 'tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja'}, 'complete_native_tokenizer_manifest')
    manifest = json.loads(manifest_path.read_text())
    # No fallback to old V45/R1-256 exports: current validation isolation must be explicit.
    for key in ('source_freeze_sha256', 'retrieval_pool_sha256', 'model_revision', 'tokenizer'):
        require(manifest.get(key) == expected[key], 'dataset_control:' + key)
    for name, pin in expected['tokenizer'].items():
        require(Path(name).name == name and sha(Path(tokenizer.name_or_path) / name) == pin, 'loaded_tokenizer_pin')
    require(manifest.get('validation_excluded_from_demonstrations') is True, 'validation_demonstration_gate')
    partitions = {}
    for split in ('train', 'validation'):
        filename = split + '.jsonl'; require(sha(directory / filename) == manifest['files'][filename], 'dataset_file_pin')
        partitions[split] = [json.loads(line) for line in (directory / filename).read_text().splitlines() if line.strip()]
        require(partitions[split], 'empty_dataset_split')
        for row in partitions[split]:
            require(row['split'] == split, 'wrong_partition')
            validate_row(row, tokenizer, expected['max_length'])
    train_ids = {r['teacher_id'] for r in partitions['train']}; val_ids = {r['teacher_id'] for r in partitions['validation']}
    require(len(train_ids) == len(partitions['train']) and len(val_ids) == len(partitions['validation'])
            and not train_ids & val_ids, 'duplicate_or_validation_target')
    for row in partitions['train'] + partitions['validation']:
        selected = row.get('provenance', {}).get('retrieved_teacher_ids')
        require(isinstance(selected, list) and not set(selected) & val_ids and row['teacher_id'] not in selected,
                'retrieval_identity_missing_or_leaked')
    return partitions, manifest


def verify_runtime_files(source_root, model_root, expected):
    """Stream hashes only; does not instantiate or load any pretrained model."""
    require(expected['model_revision'] == REVISION and len(expected['source_files']) == 58, 'revision_or_source58')
    for name, pin in expected['source_files'].items():
        require(name.startswith('src/') and '..' not in Path(name).parts
                and sha(source_root / name) == pin, 'source_pin')
    files = expected['model_files']
    required = {'config.json', 'tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja', 'model.safetensors.index.json'}
    require(required <= set(files), 'complete_local_model_manifest')
    for name, pin in files.items():
        require(Path(name).name == name and sha(model_root / name) == pin, 'model_file_pin')
    config = json.loads((model_root / 'config.json').read_text())
    require(config.get('architectures') == ['Gemma4UnifiedForConditionalGeneration']
            and config.get('model_type') == 'gemma4_unified' and not config.get('quantization_config'), 'exact_unquantized_architecture')
    index = json.loads((model_root / 'model.safetensors.index.json').read_text())
    shards = set(index['weight_map'].values())
    require(shards and shards == {name for name in files if name.endswith('.safetensors')}, 'all_weight_shards_pinned')
    return {'verified': True, 'model_revision': REVISION, 'source_files_sha256': digest(expected['source_files']),
            'model_files_sha256': digest(files), 'pretrained_weights_loaded': False}


def masked_loss(model, row):
    import torch
    import torch.nn.functional as F
    device = next(model.parameters()).device
    inputs = torch.tensor([row['input_ids']], device=device, dtype=torch.long)
    positions = torch.tensor(row['loss_positions'], device=device, dtype=torch.long)
    output = model(input_ids=inputs, attention_mask=torch.ones_like(inputs),
                   logits_to_keep=positions - 1, use_cache=False)
    require(output.logits.shape[1] == len(positions), 'selective_logits_unsupported')
    return F.cross_entropy(output.logits[0].float(), inputs[0, positions])


def adapter_policy(model, *, synthetic=False):
    configs = list(model.peft_config.values()); require(len(configs) == 1, 'one_adapter_only')
    cfg = configs[0]
    require((cfg.r, cfg.lora_alpha, cfg.lora_dropout, cfg.target_modules) == (8, 16, 0, TARGETS), 'adapter_config')
    trainable = [(name, p) for name, p in model.named_parameters() if p.requires_grad]
    require(trainable and all('.lora_A.' in name or '.lora_B.' in name for name, _ in trainable), 'base_must_be_frozen')
    modules = [name.removeprefix('base_model.model.') for name, layer in model.named_modules() if hasattr(layer, 'lora_A')]
    require(modules and all(re.fullmatch(TARGETS, name) for name in modules), 'text_qv_only')
    count = sum(p.numel() for _, p in trainable)
    if synthetic:
        require(sum(p.numel() for p in model.parameters()) <= 5_000_000, 'tiny_random_cap')
    else:
        require(count == ADAPTER_PARAMETERS and len(modules) == 88
                and sum(p.numel() for p in model.parameters()) - count == BASE_PARAMETERS, 'exact_12B_layout')
    return {'trainable_parameters': count, 'adapted_modules': len(modules), 'base_frozen': True}


def check_gradients(model):
    import torch
    gradients = [p.grad for p in model.parameters() if p.requires_grad and p.grad is not None]
    require(gradients and all(torch.isfinite(g).all() for g in gradients)
            and any(torch.count_nonzero(g).item() for g in gradients), 'finite_nonzero_adapter_gradients')
    require(all(p.grad is None for p in model.parameters() if not p.requires_grad), 'base_gradient')


def train_epoch(model, optimizer, rows, *, accumulation, seed, clip=1.0):
    import torch
    require(type(accumulation) is int and accumulation > 0 and rows
            and all(r['split'] == 'train' for r in rows), 'training_partition_only')
    require(all('lora_' in name for name, p in model.named_parameters() if p.requires_grad), 'base_frozen')
    order = list(range(len(rows))); random.Random(seed).shuffle(order)
    model.train(); group_sizes, losses = [], []
    for start in range(0, len(order), accumulation):
        group = order[start:start + accumulation]; group_sizes.append(len(group))
        optimizer.zero_grad(set_to_none=True)
        for index in group:
            loss = masked_loss(model, rows[index]); require(torch.isfinite(loss), 'finite_loss')
            losses.append(loss.item()); (loss / len(group)).backward()
        check_gradients(model)
        if clip is not None: torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], clip, error_if_nonfinite=True)
        optimizer.step()
    return {'optimizer_steps': len(group_sizes), 'group_sizes': group_sizes,
            'example_mean_loss': sum(losses) / len(losses), 'objective': 'equal_example_mean_per_actual_group', 'seed': seed}


def evaluate(model, rows):
    import torch
    require(rows and all(r['split'] == 'validation' for r in rows), 'validation_partition_only')
    was_training = model.training; model.eval(); losses, counts = [], []
    with torch.no_grad():
        for row in rows:
            loss = masked_loss(model, row); require(torch.isfinite(loss), 'finite_validation_loss')
            losses.append(loss.item()); counts.append(len(row['loss_positions']))
    model.train(was_training)
    return {'examples': len(rows), 'example_mean_loss': sum(losses) / len(losses),
            'target_token_mean_loss': sum(a * n for a, n in zip(losses, counts)) / sum(counts), 'optimizer_steps': 0}


def save_adapter(model, path, identity, metrics):
    require(not path.exists(), 'fresh_adapter_directory')
    model.save_pretrained(path, save_embedding_layers=False)
    receipt = {'identity': identity, 'metrics': metrics,
        'libraries': {name: importlib.metadata.version(name) for name in ('torch', 'transformers', 'peft')},
        'files': {p.name: sha(p) for p in path.iterdir() if p.is_file()}}
    (path / 'adapter_identity.json').write_text(json.dumps(receipt, indent=2) + '\n')


def verify_adapter(path, identity):
    receipt = json.loads((path / 'adapter_identity.json').read_text())
    require(receipt['identity'] == identity, 'adapter_identity')
    for name, pin in receipt['files'].items(): require(Path(name).name == name and sha(path / name) == pin, 'adapter_file_pin')
    config = json.loads((path / 'adapter_config.json').read_text())
    require((config['r'], config['lora_alpha'], config['lora_dropout'], config['target_modules']) == (8, 16, 0, TARGETS), 'saved_adapter_policy')
    return receipt


def gpu_preflight(model, train_rows, *, authorized=False):
    import torch
    require(authorized, 'root_authorization_required_for_future_pretrained_preflight')
    require(torch.cuda.is_available() and torch.cuda.is_bf16_supported(), 'BF16_GPU_required')
    require(all(r['split'] == 'train' for r in train_rows), 'preflight_uses_training_only')
    policy = adapter_policy(model)
    require(next(model.parameters()).device.type == 'cuda' and model.dtype == torch.bfloat16, 'BF16_GPU_model')
    model.config.use_cache = False
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.enable_input_require_grads(); model.train(); model.zero_grad(set_to_none=True)
    row = max(train_rows, key=lambda r: len(r['input_ids']))
    torch.cuda.synchronize(); torch.cuda.reset_peak_memory_stats()
    loss = masked_loss(model, row); require(torch.isfinite(loss), 'finite_preflight_loss')
    loss.backward(); check_gradients(model); torch.cuda.synchronize()
    report = {**policy, 'tokens': len(row['input_ids']), 'teacher_id': row['teacher_id'],
        'finite_loss': True, 'nonzero_adapter_gradients': True, 'base_gradients': False,
        'optimizer_steps': 0, 'peak_allocated_bytes': torch.cuda.max_memory_allocated(),
        'peak_reserved_bytes': torch.cuda.max_memory_reserved(), 'device': torch.cuda.get_device_name()}
    model.zero_grad(set_to_none=True)
    return report


def synthetic_row(tokenizer, index, split):
    messages = [{'role': 'system', 'content': 'Return one JSON plan.'},
                {'role': 'user', 'content': 'Tổng doanh thu hôm nay' + ' của cửa hàng' * index + '?'}]
    target = '{"type":"number","measure":"revenue","period":{"kind":"today"}}'
    prompt = ids(tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, enable_thinking=True))
    tail = ids(tokenizer(target + '<turn|>', add_special_tokens=False)); sequence = prompt + tail
    row = {'teacher_id': 'cpu_random:' + str(index), 'split': split, 'messages': messages, 'target_json': target,
           'input_ids': sequence, 'labels': [-100] * len(prompt) + tail,
           'attention_mask': [1] * len(sequence), 'loss_positions': list(range(len(prompt), len(sequence)))}
    return validate_row(row, tokenizer, 512)


def tiny_model(*, adapt=True):
    import torch
    from transformers import Gemma4UnifiedConfig, Gemma4UnifiedTextConfig, Gemma4UnifiedForConditionalGeneration
    torch.manual_seed(SEED)
    text = Gemma4UnifiedTextConfig(vocab_size=262144, hidden_size=8, intermediate_size=32,
        num_hidden_layers=2, num_attention_heads=2, num_key_value_heads=1, head_dim=8,
        global_head_dim=8, num_global_key_value_heads=1, max_position_embeddings=512,
        sliding_window=64, layer_types=['sliding_attention', 'full_attention'], attention_k_eq_v=True)
    cfg = Gemma4UnifiedConfig(text_config=text, vision_config=None, audio_config=None); cfg._attn_implementation = 'sdpa'
    model = Gemma4UnifiedForConditionalGeneration(cfg).to('cpu')
    if adapt:
        from peft import LoraConfig, get_peft_model
        model = get_peft_model(model, LoraConfig(r=8, lora_alpha=16, lora_dropout=0, target_modules=TARGETS, task_type='CAUSAL_LM'))
    return model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cpu-smoke-output', type=Path)
    args = parser.parse_args()
    if args.cpu_smoke_output:
        os.environ['HF_HUB_OFFLINE'] = '1'; os.environ['TRANSFORMERS_OFFLINE'] = '1'; os.environ['CUDA_VISIBLE_DEVICES'] = ''
        import torch
        from transformers import AutoTokenizer
        torch.set_num_threads(2)
        tok = AutoTokenizer.from_pretrained(TOKENIZER, local_files_only=True)
        model = tiny_model(); policy = adapter_policy(model, synthetic=True)
        opt = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=1e-4)
        stats = train_epoch(model, opt, [synthetic_row(tok, 0, 'train')], accumulation=8, seed=SEED)
        report = {'scope': 'tiny_random_CPU_only', 'pretrained_weights_loaded': False,
                  'GPU_used': False, 'actual_12B_memory_proven': False,
                  'random_base_parameters': sum(p.numel() for p in model.parameters()) - policy['trainable_parameters'],
                  'dtype': str(next(model.parameters()).dtype), **policy, **stats}
        with args.cpu_smoke_output.open('x') as stream: json.dump(report, stream, indent=2)
        print(json.dumps(report))
    else:
        print(json.dumps({'status': 'primitives_ready_data_and_real_preflight_pending',
                          'pretrained_training_CLI': False, 'model_revision': REVISION, 'target_modules': TARGETS}))


if __name__ == '__main__': main()
