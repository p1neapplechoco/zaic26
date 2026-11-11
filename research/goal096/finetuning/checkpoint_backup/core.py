"""Bounded, immutable completed-checkpoint snapshots; no torch/model/GPU imports."""
from datetime import datetime, timezone
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import random
import re
import stat
import tarfile
import uuid

MAX_FILE=256*1024**2
MAX_TOTAL=400*1024**2
MAX_ARCHIVE=272*1024**2
PAYLOAD={'state.pt','adapter/README.md','adapter/adapter_config.json',
         'adapter/adapter_model.safetensors','adapter/adapter_identity.json'}
REQUIRED={'state.pt','adapter/adapter_config.json','adapter/adapter_model.safetensors','adapter/adapter_identity.json'}


def require(value,reason):
    if not value:raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def allowed_checkpoint_name(name):
    return name in PAYLOAD


def no_links(path):
    require(not any(p.is_symlink() for p in (path,*path.parents)),'symlink_in_checkpoint_path')


def bounded_read(path,maximum=MAX_FILE):
    path=Path(path);no_links(path)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
        a=os.fstat(f.fileno())
        require(stat.S_ISREG(a.st_mode) and 0<=a.st_size<=maximum,'bounded_regular_file_required')
        data=f.read(a.st_size);b=os.fstat(f.fileno())
    c=path.stat(follow_symlinks=False)
    require(len(data)==a.st_size and (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns)
        ==(b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns)==(c.st_dev,c.st_ino,c.st_size,c.st_mtime_ns),'file_changed_during_capture')
    return data


def group_path(training,latest):
    n=latest['next_group'];require(type(n) is int and 1<=n<=20,'completed_group_bound')
    expected=training/('group-%04d'%n)
    require(Path(latest['checkpoint'])==expected,'foreign_group_path')
    no_links(expected)
    return expected


def process_identity(pins):
    path=Path('/proc')/str(pins['launch']['pid'])
    try:
        fields=(path/'stat').read_text().rsplit(')',1)[1].split()
    except FileNotFoundError:
        return {'state':'absent','exited':True}
    require(int(fields[19])==pins['launch']['start_ticks'] and int(fields[2])==pins['launch']['pgid'],'training_PID_reused')
    if fields[0] not in {'Z','X'}:
        argv=[b.decode() for b in (path/'cmdline').read_bytes().split(b'\0') if b]
        require(argv==pins['launch']['argv'],'training_argv_changed')
    return {'state':fields[0],'exited':fields[0] in {'Z','X'}}


def expected_prefix(ids,completed):
    require(len(ids)==len(set(ids))==153,'training_teacher_ids153')
    order=list(ids);random.Random(20261111).shuffle(order)
    return order[:min(completed*8,153)]


def validate_payload(payload,pins):
    """JSON/hash checks shared by remote capture and the local verifier."""
    required={'launch.json','START.json','controls.json','preflight.json','native-summary.json','latest.json',
              'training-prefix.json','checkpoint/checkpoint.json'}|{'checkpoint/'+n for n in REQUIRED}
    require(required<=payload.keys(),'snapshot_required_members')
    def value(name):return json.loads(payload[name])
    require(sha(payload['launch.json'])==pins['launch_sha256'] and value('launch.json')==pins['launch'],'launch_pin')
    for name,key in [('controls.json','controls_sha256'),('preflight.json','preflight_sha256'),('native-summary.json','native_sha256')]:
        require(sha(payload[name])==pins[key],'identity_receipt_pin:'+name)
    start,pre,control,native=value('START.json'),value('preflight.json'),value('controls.json'),value('native-summary.json')
    identity=pins['identity'];experiment=sha(canonical(identity))
    require(start['mode']=='train' and start['identity']==identity and start['experiment_id']==experiment,'training_START_identity')
    require(pre['status']=='gpu_preflight_verified' and pre['optimizer_steps']==0 and pre['identity']==identity
            and pre['experiment_id']==experiment,'preflight_identity')
    require(control['source_freeze_sha256']==identity['source_freeze_sha256']
            and control['dataset_manifest_sha256']==identity['dataset_manifest_sha256']
            and native['status']=='native_context_export_verified'
            and native['dataset_manifest_sha256']==identity['dataset_manifest_sha256'],'source_dataset_identity')
    latest=value('latest.json');n=latest['next_group'];group_path(Path(pins['root'])/'training',latest)
    checkpoint=value('checkpoint/checkpoint.json')
    require(sha(payload['checkpoint/checkpoint.json'])==latest['checkpoint_sha256']
            and checkpoint['identity']==identity and checkpoint['next_group']==n,'checkpoint_identity')
    files=checkpoint['files'];require(REQUIRED<=set(files)<=PAYLOAD,'checkpoint_payload_allowlist')
    actual={k.removeprefix('checkpoint/') for k in payload if k.startswith('checkpoint/')} - {'checkpoint.json'}
    require(actual==set(files),'checkpoint_exact_inventory')
    for name,pin in files.items():
        require(allowed_checkpoint_name(name) and sha(payload['checkpoint/'+name])==pin,'checkpoint_payload_pin')
    adapter=value('checkpoint/adapter/adapter_identity.json')
    require(adapter['identity']==identity and adapter['metrics']['completed_groups']==n,'adapter_group_identity')
    for name,pin in adapter['files'].items():
        require('adapter/'+name in files and sha(payload['checkpoint/adapter/'+name])==pin,'adapter_inner_pin')
    prefix=value('training-prefix.json');expected=expected_prefix(pins['train_teacher_ids'],n)
    require(prefix==dict(completed_groups=n,completed_teacher_ids=expected,completed_teacher_ids_sha256=sha(canonical(expected)),
        dataset_manifest_sha256=identity['dataset_manifest_sha256'],seed=20261111,accumulation=8),'training_prefix_pin')
    complete=False
    if 'TRAINING_COMPLETE.json' in payload:
        terminal=value('TRAINING_COMPLETE.json')
        require(n==20 and terminal['status']=='one_epoch_adapter_saved_pipeline_accuracy_unmeasured'
                and terminal['identity']==identity and terminal['experiment_id']==experiment
                and terminal['optimizer_steps_total']==20 and terminal['completed_teacher_ids']==expected,'terminal_training_identity')
        complete=True
    return n,complete


def snapshot(pins):
    root=Path(pins['root']);training=root/'training'
    process=process_identity(pins)
    paths={'launch.json':Path(pins['launch_path']),'START.json':root/'START.json',
        'controls.json':Path(pins['controls_path']),'preflight.json':Path(pins['preflight_path']),
        'native-summary.json':Path(pins['native_path']),'latest.json':training/'latest.json'}
    payload={name:bounded_read(path,1024**2) for name,path in paths.items()}
    latest=json.loads(payload['latest.json']);directory=group_path(training,latest)
    checkpoint=bounded_read(directory/'checkpoint.json',1024**2)
    require(sha(checkpoint)==latest['checkpoint_sha256'],'latest_checkpoint_pin')
    record=json.loads(checkpoint);require(REQUIRED<=set(record['files'])<=PAYLOAD,'checkpoint_payload_allowlist')
    payload['checkpoint/checkpoint.json']=checkpoint
    actual=set()
    for path in directory.rglob('*'):
        no_links(path);require(path.is_file() or path.is_dir(),'nonregular_checkpoint_entry')
        if path.is_file():actual.add(path.relative_to(directory).as_posix())
    require(actual==set(record['files'])|{'checkpoint.json'},'completed_checkpoint_inventory')
    for name,pin in record['files'].items():
        data=bounded_read(directory/name)
        require(sha(data)==pin,'checkpoint_file_pin')
        payload['checkpoint/'+name]=data
    # Completed directories are immutable. Confirm their exact bytes and captured pointer
    # before compressing the in-memory snapshot while later updates continue normally.
    require(bounded_read(directory/'checkpoint.json',1024**2)==checkpoint,'checkpoint_commit_changed')
    for name,pin in record['files'].items():
        require(sha(bounded_read(directory/name))==pin,'checkpoint_payload_changed')
    for name,path in paths.items():
        require(bounded_read(path,1024**2)==payload[name],'metadata_changed_during_capture:'+name)
    n=latest['next_group'];prefix=expected_prefix(pins['train_teacher_ids'],n)
    payload['training-prefix.json']=canonical(dict(completed_groups=n,completed_teacher_ids=prefix,
        completed_teacher_ids_sha256=sha(canonical(prefix)),dataset_manifest_sha256=pins['identity']['dataset_manifest_sha256'],
        seed=20261111,accumulation=8))+b'\n'
    terminal=root/'TRAINING_COMPLETE.json'
    if terminal.exists():payload['TRAINING_COMPLETE.json']=bounded_read(terminal,1024**2)
    completed,complete=validate_payload(payload,pins)
    require(sum(map(len,payload.values()))<=MAX_TOTAL,'snapshot_total_bound')
    snapshot_id=uuid.uuid4().hex
    destination=Path(pins['snapshot_root'])/snapshot_id;no_links(destination)
    destination.mkdir(parents=True,exist_ok=False,mode=0o700)
    manifest=dict(snapshot_id=snapshot_id,experiment_id=sha(canonical(pins['identity'])),completed_updates=completed,
        total_updates=20,terminal_complete=complete,process=process,created_utc=datetime.now(timezone.utc).isoformat(),
        identity=pins['identity'],pins_sha256=sha(canonical(pins)),
        files={name:{'bytes':len(data),'sha256':sha(data)} for name,data in sorted(payload.items())})
    archive=destination/'checkpoint.tar.xz'
    with tarfile.open(archive,'w:xz',preset=1) as tar:
        for name,data in sorted({**payload,'manifest.json':canonical(manifest)+b'\n'}.items()):
            member=tarfile.TarInfo(name);member.size=len(data);member.mode=0o600;member.mtime=0
            tar.addfile(member,BytesIO(data))
    data=bounded_read(archive,MAX_ARCHIVE)
    receipt=dict(snapshot_id=snapshot_id,experiment_id=manifest['experiment_id'],completed_updates=completed,
        total_updates=20,terminal_complete=complete,bytes=len(data),sha256=sha(data),archive=str(archive),
        process_exited=process['exited'],pins_sha256=manifest['pins_sha256'])
    (destination/'receipt.json').write_bytes(canonical(receipt)+b'\n')
    return receipt,data


def verify_archive(path,receipt,destination,pins,*,verify_state=True):
    """Validate every member before fresh extraction; torch only reads CPU optimizer/RNG data."""
    require(path.stat().st_size==receipt['bytes'] and 0<receipt['bytes']<=MAX_ARCHIVE,'archive_size')
    data=bounded_read(path,MAX_ARCHIVE);require(sha(data)==receipt['sha256'],'archive_sha256')
    require(receipt['experiment_id']==sha(canonical(pins['identity']))
        and receipt['pins_sha256']==sha(canonical(pins)),'foreign_snapshot_identity')
    allowed={'manifest.json','launch.json','START.json','controls.json','preflight.json','native-summary.json',
             'latest.json','training-prefix.json','TRAINING_COMPLETE.json','checkpoint/checkpoint.json'}|{'checkpoint/'+n for n in PAYLOAD}
    payload={};total=0
    with tarfile.open(fileobj=BytesIO(data),mode='r:xz') as tar:
        for member in tar:
            require(member.name in allowed and member.name not in payload and member.isfile(),'archive_member_allowlist')
            total+=member.size
            require(0<=member.size<=MAX_FILE and total<=MAX_TOTAL,'archive_member_bound')
            value=tar.extractfile(member).read(member.size+1)
            require(len(value)==member.size,'archive_member_size')
            payload[member.name]=value
    require('manifest.json' in payload,'snapshot_manifest_missing')
    manifest=json.loads(payload.pop('manifest.json'))
    require(all(manifest[k]==receipt[k] for k in ('snapshot_id','experiment_id','completed_updates','total_updates','terminal_complete','pins_sha256')),'snapshot_frame_manifest_mismatch')
    require(manifest['identity']==pins['identity'] and set(manifest['files'])==set(payload),'snapshot_manifest_inventory')
    for name,pin in manifest['files'].items():
        require(pin=={'bytes':len(payload[name]),'sha256':sha(payload[name])},'snapshot_member_pin')
    completed,complete=validate_payload(payload,pins)
    require(completed==receipt['completed_updates'] and complete==receipt['terminal_complete'],'completed_checkpoint_frame')
    require(not destination.exists() and not destination.is_symlink(),'fresh_extract_destination')
    no_links(destination)
    if verify_state:
        verify_cpu_state(payload['checkpoint/state.pt'],pins,completed)
    destination.mkdir(parents=True,exist_ok=False,mode=0o700)
    for name,value in {**payload,'manifest.json':canonical(manifest)+b'\n'}.items():
        target=destination/name;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as f:f.write(value)
    return dict(status='terminal_backup_verified' if complete else 'checkpoint_backup_verified',
        completed_updates=completed,total_updates=20,terminal_complete=complete,
        experiment_id=receipt['experiment_id'],checkpoint_sha256=sha(payload['checkpoint/checkpoint.json']),
        CPU_state_prefix_verified=verify_state,model_or_pretrained_weights_loaded=False,GPU_used=False)


def verify_cpu_state(data,pins,completed):
    # Do not instantiate any model or load adapter/base weights. Only the bounded optimizer/RNG file.
    os.environ['CUDA_VISIBLE_DEVICES']=''
    import torch
    state=torch.load(BytesIO(data),map_location='cpu',weights_only=True)
    expected=expected_prefix(pins['train_teacher_ids'],completed)
    require(state['next_group']==completed and state['completed_teacher_ids']==expected,'CPU_state_training_prefix')
    history=state['history'];require(len(history)==completed,'CPU_state_history_length')
    for i,row in enumerate(history):
        require(row['group']==i+1 and row['size']==min(8,153-8*i)
                and row['seed']==20261111+i,'CPU_state_group_history')
    require({'optimizer','rng'}<=state.keys() and {'python','torch','numpy','cuda'}<=state['rng'].keys(),'CPU_optimizer_RNG_state_missing')
