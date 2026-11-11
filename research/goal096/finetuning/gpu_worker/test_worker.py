"""CPU-only gates and durable LoRA continuation; never loads pretrained weights."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest


def worker():
    path = Path(__file__).with_name('worker.py')
    assert path.exists(), 'real-weight worker is missing'
    spec = importlib.util.spec_from_file_location('gpu_worker_test', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def test_default_is_zero_step_preflight_and_resume_is_explicit():
    mod = worker()
    assert mod.parse(['--output', '/does/not/run']).mode == 'preflight'
    assert mod.parse(['--output', '/does/not/run', '--train']).mode == 'train'
    with pytest.raises(ValueError): mod.parse(['--output', '/does/not/run', '--resume', '/checkpoint'])


def native_receipt(mod):
    return dict(status='native_context_export_verified', source_freeze_sha256=mod.FREEZE,
        model_revision=mod.REVISION, tokenizer=mod.TOKENIZER_PINS,
        retrieval_pool_sha256=mod.POOL_SHA, dataset_manifest_sha256='a' * 64,
        cpu_dataset_manifest_sha256=mod.CPU_DATASET_SHA,
        all_247_targets_terminal=True, source_typed_execution_matches=247,
        request_source_gate_decisions_match_CPU=True, quarantine_unchanged=True,
        teacher_loss_counts={'train': 153, 'validation': 93}, pipeline_validation_denominator=94,
        native_export_rows_roundtrip_verified=True, native_runtime={'duckdb': '1.5.4'},
        input_pins_unchanged=True, model_calls=0, optimizer_steps=0,
        CPU_exact_context_and_token_parity=True, derivation='explicit_native_reexport',
        worker_sha256=mod.NATIVE_WORKER_SHA, bundle_manifest_sha256=mod.NATIVE_BUNDLE_SHA)


def test_native_gate_requires_export_and_an_explicit_derivation_for_changed_contexts():
    mod = worker(); receipt = native_receipt(mod)
    controls = {'dataset_manifest_sha256': 'a' * 64}
    mod.check_native(receipt, controls)
    for key, value in [('status', 'native_replay_completed'), ('quarantine_unchanged', False),
                       ('source_typed_execution_matches', 246), ('pipeline_validation_denominator', 93),
                       ('native_export_rows_roundtrip_verified', False)]:
        changed = {**receipt, key: value}
        with pytest.raises(ValueError): mod.check_native(changed, controls)
    receipt['CPU_exact_context_and_token_parity'] = False
    receipt.pop('derivation')
    with pytest.raises(ValueError): mod.check_native(receipt, controls)
    receipt['derivation'] = 'explicit_native_reexport'
    mod.check_native(receipt, controls)
    with pytest.raises(ValueError): mod.check_native(receipt, {'dataset_manifest_sha256': mod.CPU_DATASET_SHA})


def test_training_requires_matching_zero_step_completed_gpu_preflight():
    mod = worker()
    proof = dict(status='gpu_preflight_verified', experiment_id='a' * 64,
        optimizer_steps=0, finite_loss=True, nonzero_adapter_gradients=True, base_gradients=False,
        peak_allocated_bytes=1, peak_reserved_bytes=2, runtime={'test': 'runtime'}, gpu_uuid='GPU-test')
    mod.check_preflight(proof, 'a' * 64, {'test': 'runtime'}, 'GPU-test')
    for key, value in [('experiment_id', 'b' * 64), ('optimizer_steps', 1),
                       ('status', 'started'), ('finite_loss', False), ('base_gradients', True),
                       ('gpu_uuid', 'other')]:
        with pytest.raises(ValueError): mod.check_preflight({**proof, key: value}, 'a' * 64, {'test': 'runtime'}, 'GPU-test')


def test_exact_single_weight_verifier_needs_no_shard_index(tmp_path):
    mod = worker(); model = tmp_path / 'model'; model.mkdir()
    paths = {'config.json': json.dumps({'architectures': ['Gemma4UnifiedForConditionalGeneration'],
             'model_type': 'gemma4_unified'}).encode(), 'model.safetensors': b'not real weights'}
    pins = {}
    for name, raw in paths.items():
        p=model/name;p.write_bytes(raw);pins[name]={'bytes':len(raw),'sha256':mod.sha(p)}
    mod.verify_model_files(model, pins)
    (model/'model.safetensors.index.json').write_text('{}')
    with pytest.raises(ValueError): mod.verify_model_files(model, pins)
    (model/'model.safetensors.index.json').unlink()
    (model/'model.safetensors').write_bytes(b'changed')
    with pytest.raises(ValueError): mod.verify_model_files(model, pins)


@pytest.fixture(scope='module')
def primitives():
    mod=worker();runner=mod.primitives()
    import torch
    from transformers import AutoTokenizer
    torch.set_num_threads(2)
    tokenizer=AutoTokenizer.from_pretrained(runner.TOKENIZER,local_files_only=True)
    return mod,runner,tokenizer


def test_checkpoint_resume_matches_uninterrupted_tiny_cpu_updates(primitives,tmp_path):
    import torch
    from peft import PeftModel
    mod,runner,tokenizer=primitives
    rows=[runner.synthetic_row(tokenizer,i,'train') for i in range(3)]
    identity={'kind':'tiny_random_cpu_test_only','seed':17}
    full=runner.tiny_model();opt=torch.optim.AdamW((p for p in full.parameters() if p.requires_grad),lr=1e-4,weight_decay=0)
    full_result=mod.train_groups(full,opt,rows,tmp_path/'full',identity,accumulation=2,seed=17,synthetic=True)
    stopped=runner.tiny_model();opt2=torch.optim.AdamW((p for p in stopped.parameters() if p.requires_grad),lr=1e-4,weight_decay=0)
    initial=mod.train_groups(stopped,opt2,rows,tmp_path/'stopped',identity,accumulation=2,seed=17,synthetic=True,stop_after=1)
    checkpoint=Path(initial['last_checkpoint']);pin=mod.sha(checkpoint/'checkpoint.json')
    _,state=mod.read_checkpoint(checkpoint,pin,identity,rows,2,17)
    restored=PeftModel.from_pretrained(runner.tiny_model(adapt=False),checkpoint/'adapter',is_trainable=True)
    opt3=torch.optim.AdamW((p for p in restored.parameters() if p.requires_grad),lr=1e-4,weight_decay=0)
    opt3.load_state_dict(state['optimizer']);mod.restore_rng(state['rng'],cuda=False)
    result=mod.train_groups(restored,opt3,rows,tmp_path/'continued',identity,accumulation=2,seed=17,synthetic=True,resume_state=state)
    assert full_result['optimizer_steps_total']==result['optimizer_steps_total']==2
    assert result['optimizer_steps_this_invocation']==1 and len(result['completed_teacher_ids'])==3
    for left,right in zip(full.parameters(),restored.parameters()):torch.testing.assert_close(left,right,rtol=0,atol=0)
    with pytest.raises(ValueError):mod.read_checkpoint(checkpoint,'0'*64,identity,rows,2,17)
    with pytest.raises(ValueError):mod.read_checkpoint(checkpoint,pin,{'kind':'wrong'},rows,2,17)
    assert all(p.grad is None for p in restored.parameters() if not p.requires_grad)
    (checkpoint/'state.pt').write_bytes(b'tampered')
    with pytest.raises(ValueError):mod.read_checkpoint(checkpoint,pin,identity,rows,2,17)


def test_validation_rows_cannot_be_optimized_and_existing_output_is_preserved(primitives,tmp_path):
    import torch
    mod,runner,tokenizer=primitives;model=runner.tiny_model()
    opt=torch.optim.AdamW((p for p in model.parameters() if p.requires_grad),lr=1e-4)
    row=runner.synthetic_row(tokenizer,0,'validation')
    with pytest.raises(ValueError):mod.train_groups(model,opt,[row],tmp_path/'bad',{},synthetic=True)
    existing=tmp_path/'existing';existing.mkdir();(existing/'keep').write_text('original')
    row=runner.synthetic_row(tokenizer,0,'train')
    with pytest.raises(ValueError):mod.train_groups(model,opt,[row],existing,{},synthetic=True)
    assert (existing/'keep').read_text()=='original'


def test_incomplete_default_call_creates_nothing_and_loads_no_model(tmp_path):
    mod=worker();output=tmp_path/'unstarted'
    with pytest.raises(ValueError,match='all_real_runtime_controls_required'):
        mod.run(mod.parse(['--output',str(output)]))
    assert not output.exists()


def test_live_benchmark_cannot_be_treated_as_a_finished_run(tmp_path):
    import os
    mod=worker();run=tmp_path/'run';run.mkdir()
    metrics={'run_id':mod.V48_RUN,'n':1000,'all_terminal_noninfra':True,
             'infrastructure_record_ids':[],'evaluation':{'all':{'n':1000}}}
    (run/'metrics.json').write_text(json.dumps(metrics))
    launch=tmp_path/'launch.json'
    launch.write_text(json.dumps({'pid':99999999,'start_ticks':0}))
    pins={'metrics_sha256':mod.sha(run/'metrics.json'),'launch_sha256':mod.sha(launch)}
    mod.check_benchmark(run,launch,pins)
    fields=Path('/proc',str(os.getpid()),'stat').read_text().rsplit(')',1)[1].split()
    launch.write_text(json.dumps({'pid':os.getpid(),'start_ticks':int(fields[19])}))
    pins['launch_sha256']=mod.sha(launch)
    with pytest.raises(ValueError,match='V48_process_live'):
        mod.check_benchmark(run,launch,pins)


def test_python_numpy_and_torch_rng_roundtrip_without_cuda():
    import random
    import numpy as np
    import torch
    mod=worker();mod.seed_all(17)
    saved=mod.capture_rng()
    expected=(random.random(),float(np.random.rand()),torch.rand(3))
    mod.seed_all(999);mod.restore_rng(saved)
    actual=(random.random(),float(np.random.rand()),torch.rand(3))
    assert expected[:2]==actual[:2]
    torch.testing.assert_close(expected[2],actual[2],rtol=0,atol=0)


def test_final_storage_check_rejects_dataset_change_without_manifest_change(tmp_path):
    from types import SimpleNamespace
    mod=worker();model=tmp_path/'model';model.mkdir();dataset=tmp_path/'data';dataset.mkdir()
    config={'architectures':['Gemma4UnifiedForConditionalGeneration'],'model_type':'gemma4_unified'}
    (model/'config.json').write_text(json.dumps(config));(model/'model.safetensors').write_bytes(b'not real weights')
    model_pins={p.name:{'bytes':p.stat().st_size,'sha256':mod.sha(p)} for p in model.iterdir()}
    (dataset/'train.jsonl').write_text('original')
    (dataset/'manifest.json').write_text(json.dumps({'files':{'train.jsonl':mod.sha(dataset/'train.jsonl')}}))
    controls={'model_files':model_pins,'dataset_manifest_sha256':mod.sha(dataset/'manifest.json')}
    path=tmp_path/'controls.json';path.write_text(json.dumps(controls))
    native=tmp_path/'native.json';native.write_text('{}');cpu=tmp_path/'cpu.json';cpu.write_text('{}')
    args=SimpleNamespace(model_root=model,dataset=dataset,source_root=tmp_path,
        controls=path,controls_sha256=mod.sha(path),native_receipt=native,native_receipt_sha256=mod.sha(native),
        cpu_compat_receipt=cpu,cpu_compat_sha256=mod.sha(cpu))
    assert mod.verify_after(args,controls,{}) is True
    (dataset/'train.jsonl').write_text('changed')
    with pytest.raises(ValueError,match='frozen_dataset_file_changed'):
        mod.verify_after(args,controls,{})
