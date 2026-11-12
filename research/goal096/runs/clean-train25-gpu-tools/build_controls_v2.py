"""Metadata-only binding after actual dedicated CPU proof and durable BASE394 closure."""
import argparse
import json
from pathlib import Path
import types

HERE=Path(__file__).resolve().parent


def module(name,path):
    m=types.ModuleType(name);m.__file__=str(path);exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__);return m


def main(args):
    w=module('reviewed_wrapper',HERE/'worker_v2.py');raw=module('reviewed_raw_gate',HERE/'raw_data.py');old=w.legacy()
    cpu=w.read_pin(dict(path=str(args.cpu_compat),sha256=args.cpu_compat_sha256))
    w.require(cpu['status']=='RAW25_TINY_CPU_COMPAT_PASS' and cpu['worker_sha256']==w.sha(HERE/'worker_v2.py')
        and cpu['raw_data_sha256']==w.sha(HERE/'raw_data.py') and cpu['runner_sha256']==w.RUNNER
        and cpu['optimizer_steps']==0 and cpu['finite_loss'] is True and cpu['nonzero_adapter_gradients'] is True
        and cpu['pretrained_weights_loaded'] is False and cpu['GPU_used'] is False,'actual same-worker CPU compatibility')
    old.check_runtime(cpu['runtime'],cpu['runtime']);w.require(cpu['runtime']['python_prefix']==w.TRAIN_PREFIX,'dedicated environment')
    gate=w.read_pin(dict(path=str(args.baseline_gate),sha256=args.baseline_gate_sha256));w.check_baseline(gate)
    w.require(w.sha(args.dataset/'manifest.json')==raw.MANIFEST and w.sha(args.dataset/'train.jsonl')==raw.TRAIN,'approved25 dataset bytes')
    fp=args.source_root/'research/v56-goal/source-freeze.json';w.require(w.sha(fp)==raw.SOURCE,'restored original source20d')
    source=json.loads(fp.read_bytes());w.require(all(w.sha(args.source_root/n)==p for n,p in source.items()),'complete restored source payload')
    files={n:dict(sha256=w.sha(args.model_root/n),bytes=(args.model_root/n).stat().st_size) for n in old.MODEL_SHA}
    w.require({n:p['sha256'] for n,p in files.items()}==old.MODEL_SHA and files['model.safetensors']['bytes']==23919549408,'all seven restored43c model pins')
    old.verify_model_files(args.model_root,files)
    controls=dict(status='RAW25_ACTUAL_RUNTIME_CONTROLS_BOUND_NO_GPU_TRAINING',runtime=cpu['runtime'],hyperparameters=w.HYPER,
        worker_sha256=w.sha(HERE/'worker_v2.py'),raw_data_sha256=w.sha(HERE/'raw_data.py'),model_revision=old.REVISION,
        model_files=files,cpu_compat=dict(path=str(args.cpu_compat),sha256=args.cpu_compat_sha256),baseline=gate,
        train_sha256=raw.TRAIN,dataset_manifest_sha256=raw.MANIFEST,source_freeze_sha256=raw.SOURCE,
        cohort_denominator=128,accepted=25,quarantined=103,quality_measured=False,optimizer_steps=0)
    with args.output.open('x') as stream:json.dump(controls,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(controls_sha256=w.sha(args.output),pretrained_weights_loaded=False,optimizer_steps=0)))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('cpu-compat','baseline-gate','dataset','source-root','model-root','output'):p.add_argument('--'+name,type=Path,required=True)
    for name in ('cpu-compat-sha256','baseline-gate-sha256'):p.add_argument('--'+name,required=True)
    main(p.parse_args())
