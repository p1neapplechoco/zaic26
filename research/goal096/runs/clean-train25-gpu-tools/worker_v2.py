"""Raw25 pilot. Default is zero-step GPU preflight; no tokenizer or dataset rewriting."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tarfile
import types

HERE=Path(__file__).resolve().parent
OLD='cb041dee9687be74e3edc4cdf0acad804c5e5ed4123fc001b22413c10e483d2e'
RUNNER='c3a8673e18f80c6fdd670c800d2095134c23ba9cbf9d2f57064642b8c75f5d3d'
TRAIN_PREFIX='/marimo/zaic26-training-venv'
HYPER=dict(rank=8,alpha=16,dropout=0,lr=2e-5,weight_decay=0,accumulation=8,epochs=1,seed=20261111,microbatch=1)


def require(value,message):
    if not value:raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def load(name,path,pin):
    require(sha(path)==pin,'held source bytes')
    m=types.ModuleType(name);m.__file__=str(path)
    exec(compile(Path(path).read_bytes(),str(path),'exec'),m.__dict__);return m


def read_pin(entry):
    p=Path(entry['path']);require(p.is_file() and not p.is_symlink() and sha(p)==entry['sha256'],'actual receipt bytes required')
    return json.loads(p.read_bytes())


def legacy():return load('reviewed_gpu',HERE/'legacy/gpu_worker/worker.py',OLD)


def check_baseline(gate):
    run=read_pin(gate['run']);result=read_pin(gate['result']);controller=read_pin(gate['controller']);durable=read_pin(gate['hf_receipt'])
    require(run['identity']['source_freeze_sha256']=='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
        and run['identity']['config_sha256']=='9ee86dbaefe04aa7e8cc28765182afb18a6ad66e7b859564d7423c708a22479c'
        and run['identity']['view_sha256']=='7ecbff0d1ceedf26ac76414a5b186eca5d9a8fad1211f5e3ef0519ec829e2d68'
        and run['run_id']==result['run_id'],'original frozen20d base validation identity')
    require(result['status']=='TERMINAL_VAL394_BASE_INFERENCE' and result['completed']==394 and result['selected']==394
        and result['protected_closure']['unchanged'] is True,'all394 terminal base contexts required')
    require(controller['status']=='PASS' and type(controller['returncode']) is int and controller['returncode']==0
        and controller['result_sha256']==gate['result']['sha256'] and controller['unchanged'] is True,'actual base child rc0 required')
    archive=gate['archive'];payload=Path(archive['path'])
    verified_upload=(durable.get('status')=='uploaded_and_download_verified' and durable.get('private') is True
        and durable.get('all_files_redownloaded_and_sha256_verified') is True)
    verified_download=(durable.get('status')=='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE'
        and durable.get('repo_private') is True and durable.get('completed')==394
        and durable.get('selected_denominator')==394 and durable.get('partial_tail_bytes')==0)
    require((verified_upload or verified_download)
        and durable['files'][archive['hf_member']]['sha256']==archive['sha256'] and sha(payload)==archive['sha256'],'same private durable terminal archive')
    expected={archive['members']['run']:gate['run']['sha256'],archive['members']['result']:gate['result']['sha256'],archive['members']['controller']:gate['controller']['sha256'],archive['members']['records']:result['records_sha256']}
    with tarfile.open(payload,'r:*') as tar:
        members=tar.getmembers();names={m.name:m for m in members}
        require(len(members)==len(names)<=1024 and all(m.isfile() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts for m in members),'regular bounded baseline archive')
        require(not verified_download or durable.get('regular_members')==len(members),'same actual force-downloaded member inventory')
        for name,pin in expected.items():
            require(name in names and names[name].size<=512*1024*1024,'baseline archive member')
            with tar.extractfile(names[name]) as stream:require(hashlib.file_digest(stream,'sha256').hexdigest()==pin,'durable terminal member hash')
        with tar.extractfile(names[archive['members']['records']]) as stream:require(sum(1 for _ in stream)==394,'durable394 record journal')
    return dict(completed=394,original_result_sha256=gate['result']['sha256'],controller_sha256=gate['controller']['sha256'],durable_archive_sha256=archive['sha256'],HF_revision=durable['revision'],baseline_records_not_relabelled=True)


def preflight_gate(proof,identity,runtime,uuid,row_ids):
    require(proof.get('status')=='RAW25_GPU_PREFLIGHT_PASS' and proof.get('experiment_id')==identity
        and proof.get('runtime')==runtime and proof.get('gpu_uuid')==uuid and proof.get('optimizer_steps')==0
        and proof.get('tested_teacher_ids')==row_ids and proof.get('frozen_inputs_unchanged') is True,'same completed extreme-row GPU preflight required')
    require(proof.get('finite_loss') is True and proof.get('nonzero_adapter_gradients') is True and proof.get('base_gradients') is False
        and proof.get('peak_allocated_bytes',0)>0 and proof.get('peak_reserved_bytes',0)>0,'measured GPU memory and gradient proof')


def preflight(model,rows,runner,torch):
    model.config.use_cache=False;model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant':False});model.enable_input_require_grads();model.train()
    torch.cuda.reset_peak_memory_stats();checks=[]
    for row in rows:
        model.zero_grad(set_to_none=True);loss=runner.masked_loss(model,row);require(torch.isfinite(loss),'finite extreme-row loss')
        loss.backward();runner.check_gradients(model);torch.cuda.synchronize()
        checks.append(dict(teacher_id=row['teacher_id'],tokens=len(row['input_ids']),target_tokens=row['target_tokens'],finite_loss=True,nonzero_adapter_gradients=True,base_gradients=False))
    model.zero_grad(set_to_none=True)
    return dict(tested_teacher_ids=[r['teacher_id'] for r in rows],extreme_rows=checks,optimizer_steps=0,finite_loss=True,nonzero_adapter_gradients=True,base_gradients=False,peak_allocated_bytes=torch.cuda.max_memory_allocated(),peak_reserved_bytes=torch.cuda.max_memory_reserved())


def cpu_compat(output,old,raw):
    os.environ['CUDA_VISIBLE_DEVICES']=''
    import torch
    current=old.runtime();old.check_runtime(current,current);require(current['python_prefix']==TRAIN_PREFIX,'dedicated training prefix')
    torch.set_num_threads(2);runner=old.primitives();old.seed_all(20261111)
    model=runner.tiny_model();runner.adapter_policy(model,synthetic=True)
    sequence=[2,105,7,100,9,101,8,106]
    row=dict(teacher_id='fictional_cpu',business_id='fictional',split='train',input_ids=sequence,attention_mask=[1]*8,labels=[-100]*3+sequence[3:],loss_positions=list(range(3,8)),prompt_tokens=3,target_tokens=5)
    raw.validate_row(row);loss=runner.masked_loss(model,row);require(torch.isfinite(loss),'finite CPU raw-continuation loss');loss.backward();runner.check_gradients(model)
    output.mkdir(parents=True);report=dict(status='RAW25_TINY_CPU_COMPAT_PASS',worker_sha256=sha(__file__),raw_data_sha256=sha(HERE/'raw_data.py'),legacy_worker_sha256=OLD,runner_sha256=RUNNER,runtime=current,finite_loss=True,nonzero_adapter_gradients=True,base_gradients=False,optimizer_steps=0,pretrained_weights_loaded=False,GPU_used=False,tokenizer_calls=0)
    old.write(output/'CPU_COMPAT.json',report);return report


def run(args):
    require(not args.output.exists() and not args.output.is_symlink() and not any(p.is_symlink() for p in args.output.absolute().parents),'fresh output; no implicit resume')
    prefix=Path(str(args.output)+'.empty-pycache');require(not prefix.exists() and not prefix.is_symlink(),'fresh bytecode namespace')
    sys.pycache_prefix=str(prefix);sys.dont_write_bytecode=True
    old=legacy();raw=load('raw_data',HERE/'raw_data.py',args.raw_data_sha256)
    if args.mode=='cpu':return cpu_compat(args.output,old,raw)
    require(all(getattr(args,k) for k in ('controls','controls_sha256','dataset','model_root','source_root')),'actual runtime controls required')
    controls=read_pin(dict(path=str(args.controls),sha256=args.controls_sha256));runtime=old.runtime();old.check_runtime(runtime,controls['runtime'])
    require(runtime['python_prefix']==TRAIN_PREFIX and controls['hyperparameters']==HYPER and controls['worker_sha256']==sha(__file__)
        and controls['raw_data_sha256']==args.raw_data_sha256 and controls['model_revision']==old.REVISION,'exact dedicated raw25 training policy')
    cpu=read_pin(controls['cpu_compat'])
    require(cpu['status']=='RAW25_TINY_CPU_COMPAT_PASS' and cpu['worker_sha256']==sha(__file__) and cpu['raw_data_sha256']==args.raw_data_sha256
        and cpu['runner_sha256']==RUNNER and cpu['runtime']==runtime and cpu['optimizer_steps']==0 and cpu['finite_loss'] is True
        and cpu['nonzero_adapter_gradients'] is True and cpu['pretrained_weights_loaded'] is False and cpu['GPU_used'] is False,'same actual CPU compatibility required')
    baseline=check_baseline(controls['baseline']);rows,manifest=raw.load_dataset(args.dataset)
    fp=args.source_root/'research/v56-goal/source-freeze.json';require(sha(fp)==raw.SOURCE,'frozen source20d')
    source=json.loads(fp.read_bytes());require(sum(n.startswith('src/') for n in source)==59 and all(sha(args.source_root/n)==pin for n,pin in source.items()),'original frozen source payload')
    require({n:p['sha256'] for n,p in controls['model_files'].items()}==old.MODEL_SHA and controls['model_files']['model.safetensors']['bytes']==23919549408,'restored exact43c unsharded base')
    old.verify_model_files(args.model_root,controls['model_files'])
    protected={args.controls:args.controls_sha256,args.dataset/'manifest.json':raw.MANIFEST,args.dataset/'train.jsonl':raw.TRAIN,fp:raw.SOURCE,HERE/'raw_data.py':args.raw_data_sha256,Path(__file__):sha(__file__),HERE/'legacy/gpu_worker/worker.py':OLD,HERE/'legacy/pilot_runner/runner.py':RUNNER}
    protected.update({args.source_root/n:p for n,p in source.items()});uuid=old.gpu_idle()
    identity=dict(controls_sha256=args.controls_sha256,train_sha256=raw.TRAIN,manifest_sha256=raw.MANIFEST,worker_sha256=sha(__file__),model_revision=old.REVISION,source_freeze_sha256=raw.SOURCE,raw_data_sha256=args.raw_data_sha256)
    experiment=old.digest(identity);extremes=raw.preflight_rows(rows)
    if args.mode=='train':
        require(args.preflight and args.preflight_sha256,'explicit matching GPU preflight receipt required')
        preflight_gate(read_pin(dict(path=str(args.preflight),sha256=args.preflight_sha256)),experiment,runtime,uuid,[r['teacher_id'] for r in extremes])
    import torch
    require(torch.cuda.is_available() and torch.cuda.device_count()==1 and torch.cuda.is_bf16_supported(),'one BF16 GPU required')
    old.seed_all(20261111,cuda=True);args.output.mkdir(parents=True);old.write(args.output/'START.json',dict(mode=args.mode,identity=identity,experiment_id=experiment,runtime=runtime,gpu_uuid=uuid,baseline=baseline,optimizer_steps=0))
    model=old.load_real(args.model_root,None);runner=old.primitives();policy=runner.adapter_policy(model)
    if args.mode=='preflight':report=preflight(model,extremes,runner,torch)|dict(status='RAW25_GPU_PREFLIGHT_PASS')
    else:
        model.config.use_cache=False;model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant':False});model.enable_input_require_grads()
        optimizer=torch.optim.AdamW((p for p in model.parameters() if p.requires_grad),lr=2e-5,weight_decay=0)
        report=old.train_groups(model,optimizer,rows,args.output/'training',identity,accumulation=8,seed=20261111)
        require(report['optimizer_steps_total']==report['optimizer_steps_this_invocation']==4 and len(report['completed_teacher_ids'])==25,'one25-example epoch exactly4 steps')
        report.update(status='RAW25_ONE_EPOCH_COMPLETE_QUALITY_UNMEASURED')
    require(all(sha(p)==pin for p,pin in protected.items()),'source/data/code/control mutation');old.verify_model_files(args.model_root,controls['model_files']);check_baseline(controls['baseline'])
    report.update(experiment_id=experiment,identity=identity,runtime=runtime,gpu_uuid=uuid,policy=policy,cohort_denominator=128,accepted_train=25,quarantined=103,evidence_tiers=manifest['accepted_by_evidence_tier'],labels_used=manifest['labels_used'],frozen_inputs_unchanged=True,pretrained_weights_loaded=True,tokenizer_calls=0,truncation=False,appended_terminal_tokens=0,quality_measured=False,adapter_serving_verified=False)
    old.write(args.output/('GPU_PREFLIGHT.json' if args.mode=='preflight' else 'TRAINING_COMPLETE.json'),report);return report


def parse(argv=None):
    p=argparse.ArgumentParser(description=__doc__);m=p.add_mutually_exclusive_group();m.add_argument('--cpu-compat',dest='mode',action='store_const',const='cpu');m.add_argument('--train',dest='mode',action='store_const',const='train');p.set_defaults(mode='preflight')
    p.add_argument('--output',type=Path,required=True);p.add_argument('--raw-data-sha256',required=True)
    for name in ('controls','dataset','model-root','source-root','preflight'):p.add_argument('--'+name,type=Path)
    for name in ('controls-sha256','preflight-sha256'):p.add_argument('--'+name)
    return p.parse_args(argv)


if __name__=='__main__':
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PYTHONDONTWRITEBYTECODE='1');sys.dont_write_bytecode=True
    run(parse())
