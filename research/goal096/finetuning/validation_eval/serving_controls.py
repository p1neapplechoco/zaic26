#!/usr/bin/env python3
"""Bind a running shared-base service and an optional completed adapter; no model calls."""
import argparse
import importlib.util
import json
from pathlib import Path

spec=importlib.util.spec_from_file_location('validation_eval',Path(__file__).with_name('evaluate.py'))
ev=importlib.util.module_from_spec(spec);spec.loader.exec_module(ev)


def build(args):
    ev.require(not args.output.exists(),'fresh_serving_controls')
    inputs=ev.pinned(args.inputs,args.inputs_sha256)
    ev.snapshot(inputs)
    launch=json.loads(args.service_receipt.read_text())
    proc=Path('/proc')/str(launch['pid'])
    fields=(proc/'stat').read_text().rsplit(')',1)[1].split()
    argv=[s.decode() for s in (proc/'cmdline').read_bytes().split(b'\0') if s]
    ev.require(argv==launch['argv'] and fields[0] not in {'Z','X'},'actual_serving_launch_identity')
    def value(flag):
        return argv[argv.index(flag)+1] if flag in argv else None
    ev.require(value('--max-num-seqs')=='48' and value('--reasoning-parser')=='gemma4'
               and value('--max-model-len')=='32768','same_native_serving_budget_and_parser')
    ev.require(value('--revision')==ev.REVISION and value('--tokenizer-revision')==ev.REVISION
               and '--quantization' not in argv,'pinned_unquantized_base_and_tokenizer_revision')
    control=dict(base_alias=args.base_alias,expected_base_root=args.expected_base_root,
        engine_process=dict(pid=launch['pid'],pgid=int(fields[2]),start_ticks=int(fields[19]),argv=argv),
        engine_common=dict(max_num_seqs=48,server_argv=argv,service_receipt_sha256=ev.sha(args.service_receipt)),
        service_receipt=str(args.service_receipt.resolve()),service_receipt_sha256=ev.sha(args.service_receipt))
    if args.adapter_root is not None:
        ev.require(args.training_complete is not None and '--enable-lora' in argv,'LoRA_service_and_completed_training_required')
        names=['adapter_config.json','adapter_model.safetensors','adapter_identity.json']
        control['adapter']=dict(root=str(args.adapter_root.resolve()),files={n:ev.sha(args.adapter_root/n) for n in names},
            training_complete=str(args.training_complete.resolve()),training_complete_sha256=ev.sha(args.training_complete))
        ev.check_adapter(control,inputs)
    ev.server_process(control)
    ev.write(args.output,control)
    return {'status':'serving_controls_pinned_no_model_calls','serving_controls_sha256':ev.sha(args.output),
            'adapter_metadata_bound':'adapter' in control,'model_calls':0}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['inputs','service-receipt','output']:
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--inputs-sha256',required=True)
    parser.add_argument('--base-alias',required=True)
    parser.add_argument('--expected-base-root',default='google/gemma-4-12B-it')
    parser.add_argument('--adapter-root',type=Path)
    parser.add_argument('--training-complete',type=Path)
    print(json.dumps(build(parser.parse_args()),indent=2))
