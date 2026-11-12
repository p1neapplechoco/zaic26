"""Explicit V48 GPU preflight/training worker. Default mode never takes an optimizer step."""
import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
FREEZE = '5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a'
CPU_DATASET_SHA = '0fd11fec657692d21953a60236f61b65ad7560f0c9c6ddb8b59457235992958c'
POOL_SHA = 'cc4e271727e78cfb529a7e13a6914aaf5f1cbf15804923d78bdbcdbb3a988a7a'
MODEL_SHA = {
    'chat_template.jinja': 'ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4',
    'config.json': '478c46e8d2c52d5c2d85bf67e3b3e8c90e7c9d91086cee27e3c267907e936bd9',
    'generation_config.json': 'a8349d9bd64cc5841297fcb5002f0fdc4749c473c8f1b10ea337f9ce4ee7014e',
    'processor_config.json': '6b938e76555b3e9946890770e1abcd442a4718f34041a58e8139dc8ad34545c9',
    'tokenizer.json': '9788bdb6a021b3170357cd3587b5d622b1177561ad3c5bf43d73728fd71aeacb',
    'tokenizer_config.json': 'a62f4e85a47c0c136edaaa3a4f591fd6783717299a9def47e5ad03a49f6a5eb9',
    'model.safetensors': '5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d'}
RUNNER_SHA = 'c3a8673e18f80c6fdd670c800d2095134c23ba9cbf9d2f57064642b8c75f5d3d'
NATIVE_WORKER_SHA = '96b8a7de195a47da87b305714a16a986076c78b5a05436ea2e3a234b7029cba7'
NATIVE_BUNDLE_SHA = '466f18d4bda006891a21b8662c58e5b3f510b6a8aeada68214c77292bac1c9ca'
NATIVE_CONTRACT_SHA = '302dd6c554ababa792106ea9559d0a60b8ae12345fb7afab43ce8fcb755b4539'
V48_RUN = '6c51e40867372646f3ab9dc918e530b18cc1365c326bec5587f5f0820dd4c0eb'
TOKENIZER_PINS = {
    'config.json': '478c46e8d2c52d5c2d85bf67e3b3e8c90e7c9d91086cee27e3c267907e936bd9',
    'tokenizer_config.json': 'a62f4e85a47c0c136edaaa3a4f591fd6783717299a9def47e5ad03a49f6a5eb9',
    'tokenizer.json': '9788bdb6a021b3170357cd3587b5d622b1177561ad3c5bf43d73728fd71aeacb',
    'chat_template.jinja': 'ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4'}


def require(value, reason):
    if not value: raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def write(path, value):
    path = Path(path); temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
    temporary.replace(path)


def primitives():
    path = Path(__file__).resolve().parents[1] / 'pilot_runner/runner.py'
    require(sha(path) == RUNNER_SHA, 'reviewed_primitives_changed')
    spec = importlib.util.spec_from_file_location('reviewed_planner_primitives', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def read_pinned(path, pin):
    require(Path(path).is_file() and not Path(path).is_symlink() and sha(path) == pin, 'receipt_pin')
    return json.loads(Path(path).read_text())


def check_native(receipt, controls):
    expected = {'status': 'native_context_export_verified', 'source_freeze_sha256': FREEZE,
        'model_revision': REVISION, 'tokenizer': TOKENIZER_PINS, 'retrieval_pool_sha256': POOL_SHA,
        'dataset_manifest_sha256': controls['dataset_manifest_sha256'],
        'cpu_dataset_manifest_sha256': CPU_DATASET_SHA, 'all_247_targets_terminal': True,
        'source_typed_execution_matches': 247, 'request_source_gate_decisions_match_CPU': True,
        'quarantine_unchanged': True, 'teacher_loss_counts': {'train': 153, 'validation': 93},
        'pipeline_validation_denominator': 94, 'native_export_rows_roundtrip_verified': True,
        'input_pins_unchanged': True, 'model_calls': 0, 'optimizer_steps': 0,
        'derivation': 'explicit_native_reexport', 'worker_sha256': NATIVE_WORKER_SHA,
        'bundle_manifest_sha256': NATIVE_BUNDLE_SHA}
    for key, value in expected.items(): require(receipt.get(key) == value, 'native_gate:' + key)
    require(receipt.get('native_runtime', {}).get('duckdb') == '1.5.4', 'native_DuckDB_1_5_4')
    exact = receipt.get('CPU_exact_context_and_token_parity')
    require(type(exact) is bool, 'native_context_comparison_missing')
    require(controls['dataset_manifest_sha256'] != CPU_DATASET_SHA, 'no_CPU_token_fallback')


def check_preflight(proof, identity, runtime, gpu_uuid):
    require(proof.get('status') == 'gpu_preflight_verified' and proof.get('experiment_id') == identity,
            'matching_completed_GPU_preflight_required')
    for key, value in {'optimizer_steps': 0, 'finite_loss': True,
                       'nonzero_adapter_gradients': True, 'base_gradients': False,
                       'runtime': runtime, 'gpu_uuid': gpu_uuid}.items():
        require(proof.get(key) == value, 'GPU_preflight:' + key)
    require(proof.get('peak_allocated_bytes', 0) > 0 and proof.get('peak_reserved_bytes', 0) > 0,
            'GPU_memory_measurement_missing')


def verify_model_files(root, pins):
    """The official pinned model is one unsharded safetensors file, without an index."""
    root = Path(root)
    require(set(p.name for p in root.glob('*.safetensors')) == {'model.safetensors'}
            and not (root / 'model.safetensors.index.json').exists(), 'exact_unsharded_model_required')
    for name, pin in pins.items():
        require(Path(name).name == name and (root / name).is_file()
                and (root / name).stat().st_size == pin['bytes'] and sha(root / name) == pin['sha256'],
                'model_file:' + name)
    config = json.loads((root / 'config.json').read_text())
    require(config.get('architectures') == ['Gemma4UnifiedForConditionalGeneration']
            and config.get('model_type') == 'gemma4_unified' and not config.get('quantization_config'),
            'exact_unquantized_architecture')


def verify_after(args, controls, source):
    verify_model_files(args.model_root, controls['model_files'])
    for name, pin in source.items():
        require(sha(args.source_root / name) == pin, 'frozen_source_changed')
    require(sha(args.dataset / 'manifest.json') == controls['dataset_manifest_sha256'], 'frozen_dataset_manifest_changed')
    for name, pin in json.loads((args.dataset / 'manifest.json').read_text())['files'].items():
        require(Path(name).name == name and sha(args.dataset / name) == pin, 'frozen_dataset_file_changed')
    for path, pin in [(args.controls, args.controls_sha256),
                      (args.native_receipt, args.native_receipt_sha256),
                      (args.cpu_compat_receipt, args.cpu_compat_sha256)]:
        require(sha(path) == pin, 'frozen_control_receipt_changed')
    return True


def runtime():
    return {'python_prefix': str(Path(sys.prefix).resolve()), 'python': sys.version.split()[0],
            'packages': {n: importlib.metadata.version(n) for n in ['torch', 'transformers', 'peft', 'tokenizers']}}


def check_runtime(actual, expected):
    require(actual == expected and actual['python_prefix'] != '/marimo/zaic26-evaluation-venv',
            'dedicated_pinned_training_environment_required')
    packages = actual['packages']
    require(packages['torch'].split('+')[0] == '2.14.0'
            and packages['transformers'] in {'5.20.2', '5.22.1'}
            and packages['peft'] == '0.21.2', 'runtime_profile_requires_CPU_compatibility_probe')


def gpu_idle():
    command = ['nvidia-smi', '--query-compute-apps=pid', '--format=csv,noheader,nounits']
    result = subprocess.run(command, text=True, capture_output=True, check=True, timeout=15)
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    require(all(line.isdigit() for line in lines), 'unknown_GPU_process_query')
    pids = list(map(int, lines))
    require(not set(pids) - {os.getpid()}, 'GPU_busy_preserving_other_processes')
    result = subprocess.run(['nvidia-smi', '--query-gpu=uuid', '--format=csv,noheader'],
                            text=True, capture_output=True, check=True, timeout=15)
    devices = result.stdout.splitlines(); require(len(devices) == 1, 'one_GPU_required')
    return devices[0].strip()


def check_benchmark(run, launch, pins):
    metrics = read_pinned(Path(run) / 'metrics.json', pins['metrics_sha256'])
    handle = read_pinned(launch, pins['launch_sha256'])
    require(metrics.get('run_id') == V48_RUN and metrics.get('n') == 1000
            and metrics.get('all_terminal_noninfra') is True and metrics.get('infrastructure_record_ids') == []
            and metrics.get('evaluation', {}).get('all', {}).get('n') == 1000, 'V48_terminal_required')
    process = Path('/proc', str(handle['pid'])) / 'stat'
    if process.exists():
        fields = process.read_text().rsplit(')', 1)[1].split()
        require(int(fields[19]) == handle['start_ticks'] and fields[0] in {'Z', 'X'}, 'V48_process_live_or_PID_reused')


def seed_all(seed, *, cuda=False):
    import numpy as np
    import torch
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    if cuda: torch.cuda.manual_seed_all(seed)


def capture_rng(*, cuda=False):
    import numpy as np
    import torch
    state = np.random.get_state()
    return {'python': random.getstate(), 'torch': torch.get_rng_state(),
            'numpy': (state[0], state[1].tolist(), state[2], state[3], state[4]),
            'cuda': torch.cuda.get_rng_state_all() if cuda else []}


def restore_rng(value, *, cuda=False):
    import numpy as np
    import torch
    random.setstate(value['python']); torch.set_rng_state(value['torch'])
    n = value['numpy']; np.random.set_state((n[0], np.array(n[1], dtype=np.uint32), *n[2:]))
    if cuda: torch.cuda.set_rng_state_all(value['cuda'])


def groups(rows, accumulation, seed):
    require(rows and all(r['split'] == 'train' for r in rows)
            and type(accumulation) is int and accumulation > 0, 'training_rows_only')
    order = list(range(len(rows))); random.Random(seed).shuffle(order)
    return [order[i:i + accumulation] for i in range(0, len(order), accumulation)]


def save_checkpoint(model, optimizer, output, identity, state, *, cuda=False):
    import torch
    runner = primitives(); destination = output / ('group-%04d' % state['next_group'])
    require(not destination.exists(), 'preserving_checkpoint')
    with tempfile.TemporaryDirectory(prefix='.group-', dir=output) as temporary:
        staging = Path(temporary)
        runner.save_adapter(model, staging / 'adapter', identity, {'completed_groups': state['next_group']})
        torch.save({**state, 'optimizer': optimizer.state_dict(), 'rng': capture_rng(cuda=cuda)}, staging / 'state.pt')
        files = {p.relative_to(staging).as_posix(): sha(p) for p in sorted(staging.rglob('*')) if p.is_file()}
        write(staging / 'checkpoint.json', {'identity': identity, 'next_group': state['next_group'], 'files': files})
        for p in staging.rglob('*'):
            if p.is_file():
                with p.open('rb') as stream: os.fsync(stream.fileno())
        destination.mkdir(mode=0o700)
        for p in list(staging.iterdir()):
            if p.name != 'checkpoint.json': p.rename(destination / p.name)
        (staging / 'checkpoint.json').rename(destination / 'checkpoint.json')
    write(output / 'latest.json', {'checkpoint': str(destination), 'checkpoint_sha256': sha(destination / 'checkpoint.json'),
                                  'next_group': state['next_group']})
    return destination


def read_checkpoint(path, pin, identity, rows, accumulation, seed):
    import torch
    path = Path(path); receipt = read_pinned(path / 'checkpoint.json', pin)
    require(receipt['identity'] == identity, 'checkpoint_identity')
    actual = {p.relative_to(path).as_posix() for p in path.rglob('*') if p.is_file()} - {'checkpoint.json'}
    require(actual == set(receipt['files']), 'checkpoint_payload_inventory')
    for name, expected in receipt['files'].items():
        require(not Path(name).is_absolute() and '..' not in Path(name).parts
                and not (path / name).is_symlink() and sha(path / name) == expected, 'checkpoint_payload_pin')
    primitives().verify_adapter(path / 'adapter', identity)
    state = torch.load(path / 'state.pt', map_location='cpu', weights_only=True)
    batch = groups(rows, accumulation, seed); next_group = state['next_group']
    require(type(next_group) is int and 1 <= next_group <= len(batch) and next_group == receipt['next_group'], 'checkpoint_group_bound')
    completed = [rows[i]['teacher_id'] for group in batch[:next_group] for i in group]
    require(state['completed_teacher_ids'] == completed and len(state['history']) == next_group, 'checkpoint_training_prefix')
    return receipt, state


def train_groups(model, optimizer, rows, output, identity, *, accumulation=8, seed=20261111,
                 synthetic=False, resume_state=None, stop_after=None, initial_validation=None):
    output = Path(output); require(not output.exists(), 'fresh_training_output_required')
    batch = groups(rows, accumulation, seed); runner = primitives()
    runner.adapter_policy(model, synthetic=synthetic)
    output.mkdir(parents=True, mode=0o700)
    state = {k: v for k, v in (resume_state or {}).items() if k not in {'optimizer', 'rng'}}
    state.setdefault('next_group', 0); state.setdefault('completed_teacher_ids', []); state.setdefault('history', [])
    state.setdefault('initial_validation', initial_validation)
    start = state['next_group']; last = None
    for index in range(start, len(batch)):
        selected = [rows[i] for i in batch[index]]
        stats = runner.train_epoch(model, optimizer, selected, accumulation=accumulation, seed=seed + index)
        require(stats['optimizer_steps'] == 1 and stats['group_sizes'] == [len(selected)], 'one_actual_accumulation_group')
        state['next_group'] = index + 1
        state['completed_teacher_ids'].extend(r['teacher_id'] for r in selected)
        state['history'].append({'group': index + 1, 'size': len(selected), 'mean_loss': stats['example_mean_loss'], 'seed': seed + index})
        last = save_checkpoint(model, optimizer, output, identity, state, cuda=not synthetic)
        print(json.dumps({'completed_groups': index + 1, 'total_groups': len(batch), 'checkpoint': str(last)}), flush=True)
        if stop_after is not None and index + 1 >= stop_after: break
    return {'optimizer_steps_total': state['next_group'], 'optimizer_steps_this_invocation': state['next_group'] - start,
            'completed_teacher_ids': state['completed_teacher_ids'], 'history': state['history'],
            'last_checkpoint': str(last) if last else None, 'initial_validation': state['initial_validation']}


def cpu_compat(output):
    os.environ['CUDA_VISIBLE_DEVICES'] = ''
    import torch
    from transformers import AutoTokenizer
    runner = primitives(); torch.set_num_threads(2)
    tok = AutoTokenizer.from_pretrained(runner.TOKENIZER, local_files_only=True)
    for name, pin in TOKENIZER_PINS.items(): require(sha(Path(tok.name_or_path) / name) == pin, 'CPU_tokenizer_pin')
    seed_all(runner.SEED); model = runner.tiny_model(); runner.adapter_policy(model, synthetic=True)
    row = runner.synthetic_row(tok, 0, 'train'); loss = runner.masked_loss(model, row)
    require(torch.isfinite(loss), 'CPU_finite_loss'); loss.backward(); runner.check_gradients(model)
    report = {'status': 'tiny_random_CPU_compatibility_verified', 'runtime': runtime(),
        'worker_sha256': sha(Path(__file__)), 'runner_sha256': RUNNER_SHA, 'tokenizer': TOKENIZER_PINS,
        'finite_loss': True, 'nonzero_adapter_gradients': True, 'optimizer_steps': 0,
        'pretrained_weights_loaded': False, 'GPU_used': False}
    output.mkdir(parents=True, mode=0o700); write(output / 'CPU_COMPAT.json', report)
    return report


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--preflight-only', action='store_const', const='preflight', dest='mode')
    modes.add_argument('--train', action='store_const', const='train', dest='mode')
    modes.add_argument('--cpu-compat', action='store_const', const='cpu', dest='mode')
    parser.set_defaults(mode='preflight')
    parser.add_argument('--output', type=Path, required=True)
    for name in ['controls', 'source-root', 'model-root', 'dataset', 'native-receipt', 'cpu-compat-receipt', 'benchmark-run', 'benchmark-launch', 'preflight', 'resume']:
        parser.add_argument('--' + name, type=Path)
    for name in ['controls-sha256', 'native-receipt-sha256', 'cpu-compat-sha256', 'preflight-sha256', 'resume-sha256']:
        parser.add_argument('--' + name)
    args = parser.parse_args(argv)
    require(not args.resume or args.mode == 'train' and args.resume_sha256, 'resume_requires_explicit_train_and_pin')
    return args


def load_real(model_root, resume):
    import torch
    from transformers import Gemma4UnifiedForConditionalGeneration
    from peft import LoraConfig, PeftModel, get_peft_model
    runner = primitives()
    base, info = Gemma4UnifiedForConditionalGeneration.from_pretrained(model_root, local_files_only=True,
        dtype=torch.bfloat16, device_map={'': 'cuda:0'}, attn_implementation='sdpa', output_loading_info=True)
    require(not any(info.get(k) for k in ['missing_keys', 'unexpected_keys', 'mismatched_keys', 'error_msgs']), 'complete_pinned_weight_load')
    base.requires_grad_(False)
    if resume:
        model = PeftModel.from_pretrained(base, resume / 'adapter', is_trainable=True, local_files_only=True)
    else:
        model = get_peft_model(base, LoraConfig(r=8, lora_alpha=16, lora_dropout=0,
                        target_modules=runner.TARGETS, task_type='CAUSAL_LM'))
    runner.adapter_policy(model)
    return model


def run(args):
    require(not args.output.exists() and not args.output.is_symlink()
            and not any(p.is_symlink() for p in args.output.absolute().parents), 'fresh_output_required')
    if args.mode == 'cpu': return cpu_compat(args.output)
    required = ['controls', 'controls_sha256', 'source_root', 'model_root', 'dataset', 'native_receipt',
                'native_receipt_sha256', 'cpu_compat_receipt', 'cpu_compat_sha256', 'benchmark_run', 'benchmark_launch']
    require(all(getattr(args, name) for name in required), 'all_real_runtime_controls_required')
    controls = read_pinned(args.controls, args.controls_sha256)
    require(controls['model_id'] == 'google/gemma-4-12B-it' and controls['model_revision'] == REVISION
            and controls['tokenizer_revision'] == REVISION and controls['source_freeze_sha256'] == FREEZE
            and controls['max_length'] == 16384
            and {n: p['sha256'] for n, p in controls['model_files'].items()} == MODEL_SHA
            and controls['model_files']['model.safetensors']['bytes'] == 23919549408
            and controls['retrieval_pool_sha256'] == POOL_SHA and controls['tokenizer'] == TOKENIZER_PINS
            and controls['train'] == 153 and controls['validation'] == 93
            and controls['pipeline_validation_denominator'] == 94
            and controls['hyperparameters'] == {'rank': 8, 'alpha': 16, 'dropout': 0, 'lr': 0.0001,
                'weight_decay': 0, 'accumulation': 8, 'epochs': 1, 'seed': 20261111, 'microbatch': 1}, 'exact_pilot_controls')
    require(controls['native_receipt_sha256'] == args.native_receipt_sha256
            and controls['CPU_compat_sha256'] == args.cpu_compat_sha256
            and controls['native_receipt_contract_sha256'] == NATIVE_CONTRACT_SHA, 'exact_receipt_controls')
    current = runtime(); check_runtime(current, controls['runtime'])
    cpu = read_pinned(args.cpu_compat_receipt, args.cpu_compat_sha256)
    require(cpu.get('status') == 'tiny_random_CPU_compatibility_verified' and cpu.get('runtime') == current
            and cpu.get('runner_sha256') == RUNNER_SHA and cpu.get('worker_sha256') == sha(Path(__file__))
            and cpu.get('tokenizer') == TOKENIZER_PINS and cpu.get('optimizer_steps') == 0
            and cpu.get('finite_loss') is True and cpu.get('nonzero_adapter_gradients') is True
            and cpu.get('pretrained_weights_loaded') is False and cpu.get('GPU_used') is False, 'matching_CPU_compatibility_required')
    native = read_pinned(args.native_receipt, args.native_receipt_sha256); check_native(native, controls)
    freeze_path = args.source_root / 'research/v48-goal/source-freeze.json'
    require(sha(freeze_path) == FREEZE, 'V48_source_freeze_pin')
    freeze = json.loads(freeze_path.read_text()); source = {n: p for n, p in freeze.items() if n.startswith('src/')}
    require(len(source) == 58 and controls['source_files'] == source, 'source58_manifest')
    for name, pin in source.items(): require(sha(args.source_root / name) == pin, 'source58_bytes:' + name)
    verify_model_files(args.model_root, controls['model_files'])
    check_benchmark(args.benchmark_run, args.benchmark_launch, controls['benchmark'])
    uuid = gpu_idle()
    from transformers import AutoTokenizer
    runner = primitives(); tokenizer = AutoTokenizer.from_pretrained(args.model_root, local_files_only=True)
    partitions, _ = runner.load_dataset(args.dataset, controls, tokenizer)
    require(len(partitions['train']) == 153 and len(partitions['validation']) == 93, 'native_dataset_counts')
    identity = {'controls_sha256': args.controls_sha256, 'native_receipt_sha256': args.native_receipt_sha256,
                'CPU_compat_sha256': args.cpu_compat_sha256, 'worker_sha256': sha(Path(__file__)),
                'runner_sha256': RUNNER_SHA, 'model_revision': REVISION, 'source_freeze_sha256': FREEZE,
                'dataset_manifest_sha256': controls['dataset_manifest_sha256']}
    experiment = digest(identity)
    import torch
    require(torch.cuda.is_available() and torch.cuda.device_count() == 1 and torch.cuda.is_bf16_supported(), 'one_BF16_GPU_required')
    if args.mode == 'train':
        require(args.preflight and args.preflight_sha256, 'explicit_pinned_preflight_required')
        check_preflight(read_pinned(args.preflight, args.preflight_sha256), experiment, current, uuid)
    resume_state = None
    if args.resume:
        _, resume_state = read_checkpoint(args.resume, args.resume_sha256, identity, partitions['train'], 8, runner.SEED)
        require(resume_state['next_group'] < 20, 'resume_already_completed_use_saved_adapter')
    seed_all(runner.SEED, cuda=True)
    args.output.mkdir(parents=True, mode=0o700)
    write(args.output / 'START.json', {'mode': args.mode, 'identity': identity, 'experiment_id': experiment,
                                     'runtime': current, 'gpu_uuid': uuid, 'pretrained_training_steps_started': 0})
    model = load_real(args.model_root, args.resume)
    if args.mode == 'preflight':
        report = runner.gpu_preflight(model, partitions['train'], authorized=True)
        verify_after(args, controls, source)
        report.update(status='gpu_preflight_verified', experiment_id=experiment, runtime=current, gpu_uuid=uuid,
                      frozen_inputs_unchanged=True,
                      identity=identity, pretrained_weights_loaded=True, adapter_serving_verified=False)
        write(args.output / 'GPU_PREFLIGHT.json', report)
        return report
    model.config.use_cache = False
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})
    model.enable_input_require_grads()
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=0.0001, weight_decay=0)
    if resume_state:
        optimizer.load_state_dict(resume_state['optimizer']); restore_rng(resume_state['rng'], cuda=True)
        initial = resume_state['initial_validation']
        require(initial and initial['examples'] == 93 and initial['optimizer_steps'] == 0, 'resumed_base_validation_receipt')
    else:
        initial = runner.evaluate(model, partitions['validation'])
    result = train_groups(model, optimizer, partitions['train'], args.output / 'training', identity,
        initial_validation=initial, resume_state=resume_state)
    require(result['optimizer_steps_total'] == 20 and len(result['completed_teacher_ids']) == 153, 'complete_one_epoch_20_groups')
    final_validation = runner.evaluate(model, partitions['validation'])
    verify_after(args, controls, source)
    report = {'status': 'one_epoch_adapter_saved_pipeline_accuracy_unmeasured', 'experiment_id': experiment,
        'identity': identity, **result, 'final_validation': final_validation,
        'teacher_loss_validation_examples': 93, 'pipeline_validation_denominator': 94,
        'pipeline_validation_measured': False, 'public_PA_measured': False,
        'adapter_serving_verified': False, 'pretrained_weights_loaded': True, 'frozen_inputs_unchanged': True}
    write(args.output / 'TRAINING_COMPLETE.json', report)
    return report


def main():
    os.environ['HF_HUB_OFFLINE'] = '1'; os.environ['TRANSFORMERS_OFFLINE'] = '1'; os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    args = parse()
    result = run(args)
    print(json.dumps({k: v for k, v in result.items() if k not in {'history', 'completed_teacher_ids', 'identity'}}, ensure_ascii=False))


if __name__ == '__main__': main()
