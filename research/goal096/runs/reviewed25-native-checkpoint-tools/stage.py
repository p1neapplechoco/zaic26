"""Stage the actual terminal four-update checkpoint; uploader is a separate root action."""
import argparse
import hashlib
import json
from pathlib import Path
import types

SUPPORT='ac09469c0354db3833811ed0762af61063974fab52b431a5f780a3d63604b21c'
UPLOADER='845caa157484c5c7ec27476fd4de3776625b293a17121c4e591dcf5567e2d83c'

def load(path,pin):
    b=Path(path).read_bytes()
    if hashlib.sha256(b).hexdigest()!=pin:raise ValueError('held archive support')
    m=types.ModuleType('held_archive');m.__file__=str(path);exec(compile(b,str(path),'exec'),m.__dict__);return m

support=load(Path(__file__).with_name('archive_support.py'),SUPPORT)
sha,pin=support.sha,support.pin

def require(value,message):
    if not value:raise ValueError(message)

def read(path):return json.loads(Path(path).read_bytes())

def checkpoints(train,expected_ids,identity):
    train=Path(train);report=read(train/'TRAINING_COMPLETE.json');tiers={'independent_raw_recalculation':5,'semantic_source_binding_plus_TRAIN_reference':20}
    require(report['status']=='RAW25_ONE_EPOCH_COMPLETE_QUALITY_UNMEASURED' and report['identity']==identity
        and type(report['optimizer_steps_total']) is int and report['optimizer_steps_total']==report['optimizer_steps_this_invocation']==4
        and report['frozen_inputs_unchanged'] is True and report['quality_measured'] is False,'actual complete four-update terminal')
    ids=report['completed_teacher_ids'];require(len(ids)==len(set(ids))==len(expected_ids)==25 and set(ids)==set(expected_ids),'exact25 approved teacher identities')
    require([(x['group'],x['size'],x['seed']) for x in report['history']]==[(i+1,n,20261111+i) for i,n in enumerate([8,8,8,1])],'four complete accumulation groups')
    require(report['evidence_tiers']==tiers and report['labels_used'] is True and (report['accepted_train'],report['quarantined'],report['cohort_denominator'])==(25,103,128),'honest5 raw/20 TRAIN-reference evidence tiers')
    root=train/'training';expected={f'group-{i:04d}' for i in range(1,5)}|{'latest.json'}
    require({p.name for p in root.iterdir()}==expected,'all and only four complete checkpoint groups plus latest')
    inputs={};groups=[]
    for i in range(1,5):
        g=root/f'group-{i:04d}';receipt=read(g/'checkpoint.json');files=receipt['files']
        require(receipt['identity']==identity and receipt['next_group']==i and 'state.pt' in files,'atomic checkpoint identity/state')
        support.inventory(g,set(files)|{'checkpoint.json'})
        for name,digest in files.items():
            support.safe(name)
            require(name=='state.pt' or name.startswith('adapter/') and Path(name).name in {'README.md','adapter_config.json','adapter_model.safetensors','adapter_identity.json'},'adapter/optimizer/RNG payload only; no baseweights')
            require(pin(g/name)['sha256']==digest,'checkpoint payload hash')
        adapter=read(g/'adapter/adapter_identity.json');actual={str(p.relative_to(g/'adapter')) for p in (g/'adapter').iterdir() if p.is_file()}-{'adapter_identity.json'}
        require(adapter['identity']==identity and adapter['metrics']['completed_groups']==i and actual==set(adapter['files']) and 'adapter_model.safetensors' in actual,'nested adapter identity/inventory')
        require(all(Path(n).name==n and pin(g/'adapter'/n)['sha256']==d for n,d in adapter['files'].items()),'nested adapter pins')
        for name in set(files)|{'checkpoint.json'}:inputs['train-v1/training/'+g.name+'/'+name]={'path':str(g/name),'sha256':sha(g/name)}
        groups.append(dict(group=i,path=str(g),checkpoint_sha256=sha(g/'checkpoint.json'),files=files))
    latest=read(root/'latest.json');last=root/'group-0004'
    require(latest==dict(checkpoint=str(last),checkpoint_sha256=sha(last/'checkpoint.json'),next_group=4) and report['last_checkpoint']==str(last),'latest/final group4 actual commitment')
    inputs['train-v1/training/latest.json']={'path':str(root/'latest.json'),'sha256':sha(root/'latest.json')}
    return dict(report=report,groups=groups,inputs=inputs,latest=latest)


def main(args):
    require(sha(args.config)==args.config_sha256,'external staging config pin');cfg=read(args.config);base=Path(cfg['base']);train=base/'train-v1';output=base/'training-backup-v1';stage=output/'upload-stage'
    require(base==Path('/marimo/goal096-resumed-20261112-v1') and not output.exists() and not output.is_symlink(),'fixed fresh backup output')
    require(not any(p.is_symlink() for p in (output,*output.parents)),'symlink output')
    launch=read(base/'training-worker-launch.json');terminal=read(base/'training-worker-terminal.json')
    require(type(terminal['returncode']) is int and terminal['returncode']==0 and terminal['actual_child_pid']==launch['pid'] and type(launch['start_ticks']) is int and launch['start_ticks']>0,'actual training child identity/rc0')
    argv=launch['args'];require('--train' in argv and '--output' in argv and argv[argv.index('--output')+1]==str(train),'actual one-epoch training command')
    controls=read(base/'CONTROLS.json');identity={**cfg['fixed_identity'],'controls_sha256':sha(base/'CONTROLS.json')}
    result=checkpoints(train,cfg['expected_teacher_ids'],identity);report=result['report'];start=read(train/'START.json');gpu=read(base/'gpu-preflight-v1/GPU_PREFLIGHT.json');cpu=read(base/'cpu-v1/CPU_COMPAT.json')
    require(start['identity']==identity and start['experiment_id']==report['experiment_id']==gpu['experiment_id'] and start['mode']=='train','same actual training/preflight identity')
    require(cpu['status']=='RAW25_TINY_CPU_COMPAT_PASS' and gpu['status']=='RAW25_GPU_PREFLIGHT_PASS' and gpu['optimizer_steps']==cpu['optimizer_steps']==0
        and gpu['frozen_inputs_unchanged'] is True and gpu['gpu_uuid']==report['gpu_uuid'] and cpu['runtime']==gpu['runtime']==report['runtime']==controls['runtime'],'actual same-runtime CPU/GPU prerequisites')
    require(controls['cpu_compat']['sha256']==sha(base/'cpu-v1/CPU_COMPAT.json') and controls['worker_sha256']==identity['worker_sha256'],'actual controls bind this worker/CPU proof')
    model=read(base/'MODEL_RESTORE.json');require(model['status']=='EXACT_PINNED_43C_MODEL_RESTORED' and model['files']==cfg['model_files'],'exact7 model restore receipt; weights excluded')
    glaunch=read(base/'gpu-preflight-worker-launch.json');gterminal=read(base/'gpu-preflight-worker-terminal.json')
    require(type(gterminal['returncode']) is int and gterminal['returncode']==0 and gterminal['actual_child_pid']==glaunch['pid'],'actual GPU preflight child rc0')
    proof={}
    for name in cfg['receipt_names']:
        support.safe(name);p=base/name;proof['receipts/'+name]={'path':str(p),'sha256':pin(p)['sha256']}
    for name,path in cfg['restoration_receipts'].items():proof['restoration/'+name]={'path':path,'sha256':pin(path)['sha256']}
    for name,digest in cfg['tool_files'].items():
        p=Path(cfg['tools'])/name;require(pin(p)['sha256']==digest,'held training tool source');proof['tools/'+name]={'path':str(p),'sha256':digest}
    for name in ['stage.py','archive_support.py']:
        p=Path(__file__).with_name(name);proof['backup-tools/'+name]={'path':str(p),'sha256':pin(p)['sha256']}
    require(pin(args.uploader)['sha256']==UPLOADER,'reuse exact held uploader');proof['backup-tools/hf_upload_essentials.py']={'path':str(args.uploader),'sha256':UPLOADER}
    proof['backup-tools/STAGING_INPUTS.json']={'path':str(args.config),'sha256':args.config_sha256}
    output.mkdir();stage.mkdir();payload=result['inputs']
    for name in ['START.json','TRAINING_COMPLETE.json']:payload['train-v1/'+name]={'path':str(train/name),'sha256':sha(train/name)}
    packed=support.archive(stage/'reviewed25-four-update-checkpoints.tar.gz',payload);support.write(stage/'CHECKPOINT_ARCHIVE_RECEIPT.json',packed)
    packed_proof=support.archive(stage/'runtime-and-restoration-proofs.tar.gz',proof)
    summary=dict(status='FOUR_UPDATES_TERMINAL_ARCHIVED_QUALITY_UNMEASURED',actual_child=dict(pid=launch['pid'],pgid=launch['pgid'],start_ticks=launch['start_ticks'],returncode=0),optimizer_steps=4,approved_teacher_ids=report['completed_teacher_ids'],accumulation_groups=[8,8,8,1],evidence_tiers=report['evidence_tiers'],labels_used=True,identity=identity,experiment_id=report['experiment_id'],latest=result['latest'],groups=result['groups'],checkpoint_archive_sha256=packed['sha256'],checkpoint_archive_members=packed['member_count'],proof_archive=packed_proof,quality_measured=False,adapter_serving_verified=False,baseweights_raw_QA_targets_cache_archives_included=False,state_pt_loaded=False)
    support.write(stage/'TRAINING_BACKUP_SUMMARY.json',summary)
    files={p.name:pin(p) for p in stage.iterdir() if p.is_file()};support.write(stage/'ARTIFACT_MANIFEST.json',dict(files=files,scope='all4 adapter/optimizer/RNG checkpoints plus actual runtime/restoration proofs; no baseweights/QA/targets'))
    require(checkpoints(train,cfg['expected_teacher_ids'],identity)['latest']==result['latest'] and sha(args.config)==args.config_sha256,'terminal/config stable before upload config')
    require(all(pin(v['path'])['sha256']==v['sha256'] for v in list(payload.values())+list(proof.values())),'all source bytes stable')
    prefix='experiments/goal096/2026-11-12/reviewed25-four-update-training-'+sha(train/'TRAINING_COMPLETE.json')[:12]
    upload=dict(stage=str(stage),repo_id='pineapplechoco/zaic26-molab-outputs',prefix=prefix,manifest_sha256=sha(stage/'ARTIFACT_MANIFEST.json'),commit_message='Preserve actual reviewed25 four-update adapter and complete runtime proof',candidate_fresh_accuracy_measured=False,evaluation_checkpoint_status='TRAINED_4_STEPS_QUALITY_UNMEASURED_PAIRED394_PENDING',verified_results=dict(optimizer_steps=4,teacher_contexts=25,raw_evidence=5,TRAIN_reference_evidence=20,adapter_serving_verified=False))
    support.write(output/'hf-upload-config.json',upload)
    print(json.dumps(dict(status='READY_FOR_SEPARATE_ROOT_UPLOAD',stage=str(stage),upload_config=str(output/'hf-upload-config.json'),checkpoint_archive_sha256=packed['sha256'],checkpoint_members=packed['member_count'],latest_checkpoint_sha256=result['latest']['checkpoint_sha256'])))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True);p.add_argument('--config-sha256',required=True);p.add_argument('--uploader',type=Path,required=True)
    main(p.parse_args())
