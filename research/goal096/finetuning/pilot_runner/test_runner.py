"""Only a random capped CPU Gemma4Unified wrapper is optimized in these tests."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture(scope='module')
def runner():
    path = Path(__file__).with_name('runner.py')
    assert path.exists(), 'bounded pilot runner is missing'
    spec = importlib.util.spec_from_file_location('pilot_runner_test', path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    import torch
    torch.set_num_threads(2)
    return mod


@pytest.fixture(scope='module')
def tokenizer(runner):
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(runner.TOKENIZER, local_files_only=True)


@pytest.fixture(scope='module')
def rows(runner, tokenizer):
    return [runner.synthetic_row(tokenizer, i, 'train') for i in range(3)]


@pytest.mark.parametrize('fault', ['mask', 'truncation', 'answer', 'prefix'])
def test_mask_and_native_continuation_tampering_fails(runner, tokenizer, rows, fault):
    row = deepcopy(rows[0])
    if fault == 'mask': row['labels'][0] = row['input_ids'][0]
    if fault == 'truncation': row['input_ids'].pop()
    if fault == 'answer': row['gold'] = 9
    if fault == 'prefix': row['messages'][1]['content'] += 'changed'
    with pytest.raises(ValueError): runner.validate_row(row, tokenizer, 512)


def test_partial_accumulation_has_actual_group_normalization(runner, rows):
    import torch
    left, right = runner.tiny_model(), runner.tiny_model()
    a = torch.optim.SGD((p for p in left.parameters() if p.requires_grad), lr=.05)
    b = torch.optim.SGD((p for p in right.parameters() if p.requires_grad), lr=.05)
    runner.train_epoch(left, a, rows[:1], accumulation=8, seed=23, clip=None)
    runner.train_epoch(right, b, rows[:1], accumulation=1, seed=23, clip=None)
    assert all(torch.equal(p, q) for p, q in zip(left.parameters(), right.parameters()))


def test_variable_lengths_frozen_base_and_save_reload(runner, tokenizer, rows, tmp_path):
    import torch
    from peft import PeftModel
    model = runner.tiny_model(); runner.adapter_policy(model, synthetic=True)
    assert len({len(row['input_ids']) for row in rows}) > 1
    opt = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=1e-4)
    stats = runner.train_epoch(model, opt, rows, accumulation=2, seed=23)
    assert stats['optimizer_steps'] == 2 and stats['group_sizes'] == [2, 1]
    assert all(p.grad is None for p in model.parameters() if not p.requires_grad)
    val = [runner.synthetic_row(tokenizer, 4, 'validation')]
    before = [p.detach().clone() for p in model.parameters() if p.requires_grad]
    evaluation = runner.evaluate(model, val)
    assert all(torch.equal(a, p) for a, p in zip(before, (p for p in model.parameters() if p.requires_grad)))
    identity = {'kind': 'tiny_random_cpu_only', 'dataset_sha256': 'a' * 64, 'seed': 23}
    runner.save_adapter(model, tmp_path / 'adapter', identity, stats)
    runner.verify_adapter(tmp_path / 'adapter', identity)
    reloaded = PeftModel.from_pretrained(runner.tiny_model(adapt=False), tmp_path / 'adapter').eval()
    assert abs(runner.evaluate(reloaded, val)['example_mean_loss'] - evaluation['example_mean_loss']) < 1e-6
    with pytest.raises(ValueError): runner.verify_adapter(tmp_path / 'adapter', {**identity, 'seed': 24})


def test_validation_never_enters_optimizer(runner, tokenizer):
    import torch
    model = runner.tiny_model(); opt = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad))
    with pytest.raises(ValueError): runner.train_epoch(model, opt,
        [runner.synthetic_row(tokenizer, 0, 'validation')], accumulation=1, seed=0)


def test_real_gpu_preflight_is_not_silently_enabled(runner, rows):
    with pytest.raises(ValueError): runner.gpu_preflight(runner.tiny_model(), rows)


def test_old_unfiltered_pool_cannot_pass_new_dataset_gate(runner, tokenizer, rows, tmp_path):
    paths = {}
    for split, data in [('train', rows[:1]), ('validation', [runner.synthetic_row(tokenizer, 4, 'validation')])]:
        for row in data: row['provenance'] = {'retrieved_teacher_ids': []}
        path = tmp_path / (split + '.jsonl'); path.write_text(''.join(json.dumps(r) + '\n' for r in data))
        paths[path.name] = runner.sha(path)
    expected = {'source_freeze_sha256': 'c' * 64, 'retrieval_pool_sha256': 'b' * 64,
                'model_revision': runner.REVISION, 'tokenizer': {name: runner.sha(runner.TOKENIZER / name) for name in
                    ('config.json', 'tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja')}, 'max_length': 512}
    manifest = {**expected, 'files': paths, 'validation_excluded_from_demonstrations': True}
    path = tmp_path / 'manifest.json'; path.write_text(json.dumps(manifest))
    expected['dataset_manifest_sha256'] = runner.sha(path)
    loaded, _ = runner.load_dataset(tmp_path, expected, tokenizer)
    assert len(loaded['train']) == len(loaded['validation']) == 1
    manifest['retrieval_pool_sha256'] = 'a55ffa31883561d30e835f3fad5c3d7671a8354f85d7022dfc66b7e9b443e856'
    path.write_text(json.dumps(manifest)); expected['dataset_manifest_sha256'] = runner.sha(path)
    with pytest.raises(ValueError, match='retrieval_pool_sha256'): runner.load_dataset(tmp_path, expected, tokenizer)


def test_streamed_source_and_model_hashes_fail_on_tampering(runner, tmp_path):
    source = tmp_path / 'source'; model = tmp_path / 'model'; model.mkdir()
    pins = {}
    for i in range(58):
        path = source / 'src' / (str(i) + '.py'); path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('synthetic'); pins[str(path.relative_to(source))] = runner.sha(path)
    contents = {'config.json': json.dumps({'architectures': ['Gemma4UnifiedForConditionalGeneration'], 'model_type': 'gemma4_unified'}),
        'tokenizer.json': '{}', 'tokenizer_config.json': '{}', 'chat_template.jinja': 'synthetic',
        'model.safetensors.index.json': json.dumps({'weight_map': {'synthetic': 'one.safetensors'}}), 'one.safetensors': 'not real weights'}
    for name, text in contents.items(): (model / name).write_text(text)
    expected = {'model_revision': runner.REVISION, 'source_files': pins,
                'model_files': {n: runner.sha(model / n) for n in contents}}
    assert runner.verify_runtime_files(source, model, expected)['pretrained_weights_loaded'] is False
    (model / 'one.safetensors').write_text('changed')
    with pytest.raises(ValueError, match='model_file_pin'): runner.verify_runtime_files(source, model, expected)
