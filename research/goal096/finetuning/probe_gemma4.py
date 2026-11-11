#!/usr/bin/env python3
"""Offline CPU compatibility only: config/tokenizer, optional meta graph and tiny backward.

Never loads pretrained weights, calls a server, generates text or takes an optimizer step.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
TARGETS = r'^model\.language_model\.layers\.\d+\.self_attn\.(q_proj|v_proj)$'
PARAMETER_CAP = 5_000_000
SEED = 20261111
MESSAGES = [{'role': 'system', 'content': 'Return one JSON plan.'},
            {'role': 'user', 'content': 'Tổng doanh thu hôm nay là bao nhiêu?'}]
TARGET = '{"type":"number","measure":"revenue","period":{"kind":"today"}}'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def checked_vocab_size(value):
    # Even untied input/output embeddings plus the tiny transformer fit this cap.
    if type(value) is not int or value <= 0 or 2 * 8 * value + 100_000 > PARAMETER_CAP:
        raise ValueError('synthetic parameter cap would be exceeded')
    return value


def ids(value):
    return list(value['input_ids']) if hasattr(value, 'keys') else list(value)


def tokenizer_probe(tokenizer):
    from src.agent.sft import tokenize_turns
    results = []
    for thinking in (False, True):
        kw = {'enable_thinking': thinking}
        prompt = ids(tokenizer.apply_chat_template(MESSAGES, tokenize=True, add_generation_prompt=True, **kw))
        complete = ids(tokenizer.apply_chat_template(MESSAGES + [{'role': 'assistant', 'content': TARGET}],
                                                    tokenize=True, add_generation_prompt=False, **kw))
        turn, = tokenize_turns(tokenizer, MESSAGES + [{'role': 'assistant', 'content': TARGET}], 2048, kw)
        boundary = turn['positions'][0]
        prefix = tokenizer.apply_chat_template(MESSAGES, tokenize=False, add_generation_prompt=True, **kw)
        continuation = tokenizer.decode(turn['input_ids'][boundary:])
        assert turn['input_ids'][:boundary] == prompt
        assert tokenizer.decode(turn['input_ids'][:boundary]) == prefix
        assert continuation == TARGET + '<turn|>'
        assert turn['positions'] == list(range(boundary, len(turn['input_ids'])))
        assert turn['input_ids'][-1] in tokenizer.all_special_ids
        # Constructed inference continuation is the training sequence; a rendered
        # completed chat is not assumed to contain an inference-only prefill.
        assert ids(tokenizer(prefix + continuation, add_special_tokens=False)) == turn['input_ids']
        native_prefix = complete[:len(turn['input_ids'])] == turn['input_ids']
        if thinking:
            assert native_prefix
        results.append({'thinking': thinking, 'prompt_tokens': len(prompt), 'target_tokens': len(turn['positions']),
                        'completed_chat_prefix_exact': complete[:len(prompt)] == prompt,
                        'constructed_sequence_prefix_of_native_completed_chat': native_prefix,
                        'constructed_inference_prefix_exact': True, 'assistant_only_positions_exact': True,
                        'json_and_end_of_turn_only': True})
    return results


def meta_probe(config):
    from accelerate import init_empty_weights
    from peft import LoraConfig, get_peft_model
    from transformers import Gemma4UnifiedForConditionalGeneration
    from src.agent.sft import TARGET_MODULES
    with init_empty_weights(include_buffers=True):
        model = Gemma4UnifiedForConditionalGeneration(config)
    base_parameters = sum(p.numel() for p in model.parameters())
    assert base_parameters < 15_000_000_000
    pilot = [name for name, _ in model.named_modules() if re.fullmatch(TARGETS, name)]
    legacy = [name for name, _ in model.named_modules() if re.fullmatch(TARGET_MODULES, name)]
    assert pilot and all('.language_model.' in name for name in legacy)
    model = get_peft_model(model, LoraConfig(r=8, lora_alpha=16, lora_dropout=0,
                                           target_modules=TARGETS, task_type='CAUSAL_LM'))
    assert all(not p.requires_grad for name, p in model.named_parameters() if 'lora_' not in name)
    return {'device': 'meta', 'pretrained_weights_loaded': False, 'forward_calls': 0,
            'base_parameters': base_parameters, 'pilot_projection_modules': len(pilot),
            'legacy_projection_modules': len(legacy),
            'pilot_trainable_parameters': sum(p.numel() for p in model.parameters() if p.requires_grad),
            'base_frozen': True}


def synthetic_probe(tokenizer, scratch_directory):
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import Gemma4UnifiedConfig, Gemma4UnifiedForConditionalGeneration, Gemma4UnifiedTextConfig
    from src.agent.sft import _loss, tokenize_turns
    text = Gemma4UnifiedTextConfig(vocab_size=checked_vocab_size(len(tokenizer)), hidden_size=8,
        intermediate_size=32, num_hidden_layers=2, num_attention_heads=2, num_key_value_heads=1,
        head_dim=8, global_head_dim=8, num_global_key_value_heads=1, max_position_embeddings=512,
        sliding_window=64, layer_types=['sliding_attention', 'full_attention'], attention_k_eq_v=True)
    config = Gemma4UnifiedConfig(text_config=text, vision_config=None, audio_config=None)
    config._attn_implementation = 'sdpa'

    def base():
        torch.manual_seed(SEED)
        return Gemma4UnifiedForConditionalGeneration(config).to(device='cpu', dtype=torch.float32)

    model = base()
    base_count = sum(p.numel() for p in model.parameters())
    assert base_count <= PARAMETER_CAP and all(p.device.type == 'cpu' for p in model.parameters())
    model = get_peft_model(model, LoraConfig(r=2, lora_alpha=4, lora_dropout=0,
        init_lora_weights=False, target_modules=TARGETS, task_type='CAUSAL_LM'))
    losses = []
    for thinking in (False, True):
        turn, = tokenize_turns(tokenizer, MESSAGES + [{'role': 'assistant', 'content': TARGET}], 512,
                               {'enable_thinking': thinking})
        inputs = torch.tensor([turn['input_ids']], dtype=torch.long, device='cpu')
        model.zero_grad(set_to_none=True)
        loss = _loss(model, inputs, turn['positions'])
        assert torch.isfinite(loss)
        loss.backward()
        gradients = [p.grad for p in model.parameters() if p.requires_grad and p.grad is not None]
        assert gradients and all(torch.isfinite(g).all() for g in gradients)
        assert any(torch.count_nonzero(g).item() for g in gradients)
        assert all(p.grad is None for p in model.parameters() if not p.requires_grad)
        losses.append({'thinking': thinking, 'finite_loss': True, 'finite_nonzero_adapter_gradients': True})
    model.eval()
    with torch.no_grad():
        expected = _loss(model, inputs, turn['positions']).item()
    with tempfile.TemporaryDirectory(prefix='gemma4-synthetic-', dir=scratch_directory) as directory:
        model.save_pretrained(directory, save_embedding_layers=False)
        reloaded = PeftModel.from_pretrained(base(), directory, is_trainable=True).eval()
        with torch.no_grad():
            actual = _loss(reloaded, inputs, turn['positions']).item()
        assert abs(actual - expected) <= 1e-6
    return {'random_base_parameters': base_count, 'parameter_cap': PARAMETER_CAP,
            'trainable_parameters': sum(p.numel() for p in model.parameters() if p.requires_grad),
            'dtype': 'float32', 'device': 'cpu', 'optimizer_steps': 0,
            'pretrained_weights_loaded': False, 'mode_checks': losses, 'adapter_save_reload_exact_loss': True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--meta', action='store_true')
    parser.add_argument('--synthetic-backward', action='store_true')
    args = parser.parse_args(argv)
    if not args.model_dir.is_dir() or args.output.exists():
        raise ValueError('require a local model directory and a new output file')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['CUDA_VISIBLE_DEVICES'] = ''
    import torch
    from transformers import AutoConfig, AutoTokenizer
    torch.set_num_threads(2)
    config = AutoConfig.from_pretrained(args.model_dir, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(args.model_dir, local_files_only=True)
    report = {'scope': 'offline CPU structural/synthetic compatibility, not fine-tuning or accuracy',
        'pretrained_weights_loaded': False, 'network_allowed': False, 'optimizer_steps': 0,
        'libraries': {name: importlib.metadata.version(name) for name in
                      ('transformers', 'peft', 'torch', 'accelerate', 'safetensors', 'tokenizers')},
        'model_type': config.model_type, 'architectures': config.architectures,
        'local_file_sha256': {name: sha(args.model_dir / name) for name in
                             ('config.json', 'tokenizer_config.json', 'tokenizer.json', 'chat_template.jinja')},
        'probe_sha256': sha(__file__), 'legacy_sft_sha256': sha(ROOT / 'src/agent/sft.py'),
        'pilot_target_modules': TARGETS, 'tokenizer': tokenizer_probe(tokenizer)}
    if args.meta:
        report['meta'] = meta_probe(config)
    if args.synthetic_backward:
        report['synthetic'] = synthetic_probe(tokenizer, args.output.parent)
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps({'output': str(args.output), 'checks_completed': sorted(report.keys())}))


if __name__ == '__main__':
    main()
