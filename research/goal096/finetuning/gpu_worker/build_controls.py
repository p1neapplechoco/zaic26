"""Bind completed native export/runtime/benchmark receipts before real GPU use."""
import argparse
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('planner_GPU_worker', Path(__file__).with_name('worker.py'))
worker = importlib.util.module_from_spec(spec); spec.loader.exec_module(worker)


def build(args):
    require = worker.require
    require(not args.output.exists() and not args.output.is_symlink(), 'fresh_controls_output')
    native = worker.read_pinned(args.native_receipt, args.native_receipt_sha256)
    cpu = worker.read_pinned(args.cpu_compat, args.cpu_compat_sha256)
    worker.check_runtime(cpu['runtime'], worker.runtime())
    require(cpu['status'] == 'tiny_random_CPU_compatibility_verified'
            and cpu['worker_sha256'] == worker.sha(Path(worker.__file__)) and cpu['runner_sha256'] == worker.RUNNER_SHA
            and cpu['tokenizer'] == worker.TOKENIZER_PINS and cpu['optimizer_steps'] == 0
            and cpu['finite_loss'] is True and cpu['nonzero_adapter_gradients'] is True
            and cpu['pretrained_weights_loaded'] is False and cpu['GPU_used'] is False, 'completed_CPU_compatibility_probe')
    freeze = args.source_root / 'research/v48-goal/source-freeze.json'
    require(worker.sha(freeze) == worker.FREEZE, 'source_freeze_pin')
    source = {n: p for n, p in json.loads(freeze.read_text()).items() if n.startswith('src/')}
    require(len(source) == 58, 'source58_count')
    for name, pin in source.items(): require(worker.sha(args.source_root / name) == pin, 'source_pin')
    model_files = {n: {'bytes': (args.model_root / n).stat().st_size, 'sha256': pin}
                   for n, pin in worker.MODEL_SHA.items()}
    worker.verify_model_files(args.model_root, model_files)
    require(model_files['model.safetensors']['bytes'] == 23919549408, 'exact_weight_size')
    manifest = args.dataset / 'manifest.json'
    require(worker.sha(manifest) == native['dataset_manifest_sha256'], 'native_dataset_manifest_pin')
    dataset = json.loads(manifest.read_text())
    require(dataset['source_files'] == source, 'native_dataset_source58')
    for name, pin in dataset['files'].items():
        require(Path(name).name == name and worker.sha(args.dataset / name) == pin, 'native_dataset_file_pin')
    controls = {'format': 1, 'model_id': 'google/gemma-4-12B-it', 'model_revision': worker.REVISION,
        'tokenizer_revision': worker.REVISION, 'source_freeze_sha256': worker.FREEZE,
        'source_files': source, 'model_files': model_files,
        'dataset_manifest_sha256': worker.sha(manifest), 'retrieval_pool_sha256': worker.POOL_SHA,
        'tokenizer': worker.TOKENIZER_PINS, 'max_length': 16384, 'train': 153, 'validation': 93,
        'pipeline_validation_denominator': 94, 'runtime': cpu['runtime'],
        'native_receipt_sha256': args.native_receipt_sha256, 'native_receipt_contract_sha256': worker.NATIVE_CONTRACT_SHA, 'CPU_compat_sha256': args.cpu_compat_sha256,
        'hyperparameters': {'rank': 8, 'alpha': 16, 'dropout': 0, 'lr': .0001, 'weight_decay': 0,
                           'accumulation': 8, 'epochs': 1, 'seed': 20261111, 'microbatch': 1},
        'benchmark': {'metrics_sha256': worker.sha(args.benchmark_run / 'metrics.json'),
                      'launch_sha256': worker.sha(args.benchmark_launch)}}
    worker.check_native(native, controls)
    worker.check_benchmark(args.benchmark_run, args.benchmark_launch, controls['benchmark'])
    with args.output.open('x') as stream:
        json.dump(controls, stream, ensure_ascii=False, indent=2); stream.write('\n')
    return {'status': 'controls_frozen_no_model_or_GPU_use', 'controls_sha256': worker.sha(args.output),
            'dataset_manifest_sha256': controls['dataset_manifest_sha256'], 'source_freeze_sha256': worker.FREEZE}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['native-receipt', 'cpu-compat', 'source-root', 'model-root', 'dataset', 'benchmark-run', 'benchmark-launch', 'output']:
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--native-receipt-sha256', required=True)
    parser.add_argument('--cpu-compat-sha256', required=True)
    print(json.dumps(build(parser.parse_args())))


if __name__ == '__main__': main()
