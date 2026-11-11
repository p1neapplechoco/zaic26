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

PINS={'root': '/marimo/goal096-finetuning-code/train-v1', 'snapshot_root': '/marimo/goal096-finetuning-code/training-backups', 'launch_path': '/marimo/goal096-finetuning-code/training-launch.json', 'controls_path': '/marimo/goal096-finetuning-code/controls-v1.json', 'preflight_path': '/marimo/goal096-finetuning-code/preflight-v1/GPU_PREFLIGHT.json', 'native_path': '/marimo/goal096-native-parity-v48/replay-v1/summary.json', 'launch': {'pid': 41088, 'pgid': 41088, 'start_ticks': 1169295, 'argv': ['/marimo/zaic26-training-venv/bin/python', '-B', '/marimo/goal096-finetuning-code/gpu_worker/worker.py', '--train', '--output', '/marimo/goal096-finetuning-code/train-v1', '--controls', '/marimo/goal096-finetuning-code/controls-v1.json', '--controls-sha256', '170ca223ef5c2829ee173872478eb3d48d86e7f5682139360c6bbe4cfb323db2', '--source-root', '/marimo/zaic26-v48', '--model-root', '/home/marimo/.cache/huggingface/hub/models--google--gemma-4-12B-it/snapshots/43c9d014b231474fa7212dbb48a762566c2b255d', '--dataset', '/marimo/goal096-native-parity-v48/dataset-native-v1', '--native-receipt', '/marimo/goal096-native-parity-v48/replay-v1/summary.json', '--native-receipt-sha256', 'a883795aa3d6c7ab65d16c836e0c84f99c69c16644c357c85fdf9f9ca371677d', '--cpu-compat-receipt', '/marimo/goal096-finetuning-code/cpu-compat-v1/CPU_COMPAT.json', '--cpu-compat-sha256', 'd3b64bcbfae895b3956728689b8bad0990bf191472317f8f7c825371af88a08f', '--benchmark-run', '/marimo/zaic26-v6/outputs/v48-goal/full-public-v48', '--benchmark-launch', '/marimo/zaic26-v6/outputs/v48-goal/full-public-v48-start.json', '--preflight', '/marimo/goal096-finetuning-code/preflight-v1/GPU_PREFLIGHT.json', '--preflight-sha256', '955bf4e1f7b1fe86eeeee30de472851e54149f1b3aa6684e7648ec7e28ccb6e3'], 'scope': 'pretrained_BF16_LoRA_one_epoch_153train_20updates', 'output': '/marimo/goal096-finetuning-code/train-v1'}, 'launch_sha256': 'cb82e5fd86442b2776289ed586b78ea62868a2ec51e8b70a6fb07ce2a3ffd349', 'controls_sha256': '170ca223ef5c2829ee173872478eb3d48d86e7f5682139360c6bbe4cfb323db2', 'preflight_sha256': '955bf4e1f7b1fe86eeeee30de472851e54149f1b3aa6684e7648ec7e28ccb6e3', 'native_sha256': 'a883795aa3d6c7ab65d16c836e0c84f99c69c16644c357c85fdf9f9ca371677d', 'identity': {'controls_sha256': '170ca223ef5c2829ee173872478eb3d48d86e7f5682139360c6bbe4cfb323db2', 'native_receipt_sha256': 'a883795aa3d6c7ab65d16c836e0c84f99c69c16644c357c85fdf9f9ca371677d', 'CPU_compat_sha256': 'd3b64bcbfae895b3956728689b8bad0990bf191472317f8f7c825371af88a08f', 'worker_sha256': 'cb041dee9687be74e3edc4cdf0acad804c5e5ed4123fc001b22413c10e483d2e', 'runner_sha256': 'c3a8673e18f80c6fdd670c800d2095134c23ba9cbf9d2f57064642b8c75f5d3d', 'model_revision': '43c9d014b231474fa7212dbb48a762566c2b255d', 'source_freeze_sha256': '5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a', 'dataset_manifest_sha256': '4801dd9eda4bfdf3744eaa2dfd83f199a897b49280296f9a22ffbba66268af32'}, 'train_teacher_ids': ['q_9b52148d7940', 'q_c994dc6126df', 'q_13db1a0a7ea9', 'q_6af819abfb1d', 'q_486e80882b47', 'q_286954dbbcb9', 'q_b4f6cbc04f48', 'q_71e73ebae4c8', 'q_def63a60c035', 'q_700aa46c2c6d', 'q_845f5b9b9c82', 'q_5560e3426394', 'q_848330889af7', 'q_524271ac2881', 'q_c00dc4e2a578', 'q_6e4042769558', 'q_2b96cf7eb6b3', 'q_486e3139b1e7', 'q_bab2bec0be28', 'q_da1e65bdc743', 'q_b00ae87945f5', 'q_921850fde380', 'q_aa246e13cdb9', 'q_5b5c9f36b825', 'q_02ed16421456', 'q_7095290807ca', 'q_f7ddc2a17849', 'q_cadff21c3eac', 'q_0fbd522a4f2f', 'q_a0b2d8694b3d', 'q_f76e9f531b6c', 'q_4192ef63e140', 'q_f30ba7c5b587', 'q_969efac2de59', 'q_894f7a3e6389', 'q_e61ebdabf51c', 'q_e95de19f41e5', 'q_d4fed702bcdd', 'q_c042a9c68717', 'q_9f6345476069', 'q_e3c385351d76', 'q_8f4a89a3b3fe', 'q_f519b57113e1', 'q_873ed1cebdd9', 'q_ae62e96933e5', 'q_61c8691e0eae', 'q_6fe9f968ba88', 'q_a8efcf429886', 'q_70bb43f64fb5', 'q_076499936842', 'q_fb2984e65ce3', 'q_d96f45ce61be', 'q_72c84fa63b2a', 'q_078fecc248e5', 'q_b3a4f8dd6cb4', 'q_2673cb45d798', 'q_f19c4e273491', 'q_e4af6840f35a', 'q_d41265f537b7', 'q_65695d2cb626', 'q_b99a2910839c', 'q_ebf569095b9f', 'q_adef8c6a2761', 'q_1a79715010d5', 'q_ca4df5a1d579', 'q_1c41ad190bbd', 'q_e24f4eb5442a', 'q_db2e7a620398', 'q_adcc2d9582ae', 'q_9984c1acf035', 'q_7f3deaf5a67d', 'q_314dc2209db0', 'q_5c0df60d8781', 'q_7bc4d0438365', 'q_20c6e10447cf', 'q_ebdf2a0cd67e', 'q_81d119a55e5c', 'q_93e78b3a3a98', 'q_7134a3112fb4', 'q_f7b5101e0899', 'q_f9d7b9c41145', 'q_083211e2c80c', 'q_3848d4161b32', 'q_16a738e45720', 'q_42acce5c4753', 'q_1ab03eb1b95b', 'q_a1cef213d069', 'q_48e1142db79b', 'q_1f08e59ff2d0', 'q_2225d390b8bb', 'q_a50a68e0fcf0', 'q_a05aeaae5493', 'q_e35d8fac5233', 'q_4b77ed39a2ff', 'q_a8c6117d3679', 'q_8faae2f5f17e', 'q_3919f65b83aa', 'q_93df63dc4a7b', 'q_8de2cbc8727d', 'q_8f42ec85b989', 'q_afbb2701fb2e', 'q_81cf7ce7dabc', 'q_0983ff49fa23', 'q_aadffbaec4f0', 'q_a9305e207d35', 'q_c282d9a0161c', 'q_1dbb93afc51e', 'q_8f42e0c8d88a', 'q_d69e9bae8064', 'q_e574c1cf01bd', 'q_e04060a8515a', 'q_e4bb495a8c6b', 'q_a7563e07926b', 'q_1119bd3e8ffb', 'q_1c09918a7b72', 'q_fa7a082fc6b6', 'q_706fd1892b0b', 'q_90ab41628eb0', 'q_beb4b5d17be0', 'q_6257a245a516', 'q_2b95dbd2615b', 'q_f600b251dc02', 'q_b0687f344c46', 'q_bd2d824bb0a9', 'q_7fdf3b666412', 'q_2b7ef521bb48', 'q_a91735cf4993', 'q_5d2832a3d41e', 'q_e88a5c5df7f1', 'q_3788e66295f3', 'q_5404545838f9', 'q_d0e5ff5e3a43', 'q_f1d3c9b81e5f', 'q_552e6967dbc6', 'q_a7b6ac2570af', 'fictional_phone_train:phone_train__customer_pays', 'fictional_phone_train:phone_train__tradein_total', 'fictional_phone_train:phone_train__tradein_order_share', 'fictional_phone_train:phone_train__device_brand_share', 'fictional_phone_train:phone_train__avg_unit_revenue', 'fictional_phone_train:phone_train__instalments_left', 'fictional_phone_train:phone_train__instalment_boundary', 'synth_repair_train:repair_job_money', 'synth_repair_train:repair_commission', 'synth_repair_train:repair_workdays', 'synth_repair_train:repair_warranty_ratio', 'synth_repair_train:repair_vehicle_pair', 'synth_dispensary_train:pharmacy_rx', 'synth_dispensary_train:pharmacy_nonrx', 'synth_dispensary_train:pharmacy_share', 'synth_dispensary_train:pharmacy_ingredient', 'synth_dispensary_train:ordered_payments', 'synth_dispensary_train:ordered_months']}
_receipt,_data=snapshot(PINS)
import marimo._code_mode as cm
async with cm.get_context() as ctx:
    _download=ctx.globals['mo'].download(_data,filename='training_checkpoint_'+_receipt['snapshot_id']+'.tar.xz',mimetype='application/x-xz',label='Download verified training checkpoint')
_receipt['component']=_download.text
print('TRAINING_CHECKPOINT='+json.dumps(_receipt,sort_keys=True))
