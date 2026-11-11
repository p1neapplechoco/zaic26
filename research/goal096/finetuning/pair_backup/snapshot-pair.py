"""Immutable paired-evaluation backup; standard library only, no model imports."""
from datetime import datetime, timezone
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tarfile
import uuid

MAX_FILE=64*1024**2
MAX_TOTAL=128*1024**2
MAX_ARCHIVE=32*1024**2
PREFIX='paired-validation-v1/'
TOP={'evaluation-inputs.json','serving-controls.json','service-launch.json','paired-launch.json',
     'questions.jsonl','questions.meta.json','model-smokes.json','prepare.log','prepare-launch.json'}
SAFE={'records.run.json','attempt-records.jsonl','records.jsonl','INFERENCE_COMPLETE.json',
      'inference-metrics.json','frozen-inputs.before.json','frozen-inputs.after.json'}
SCORED={'metrics.json','references.jsonl','evaluation.json','submission.jsonl'}
POST={'initial-request-controls.json','paired-evaluation.json','paired-breakdown.json'}
FORBIDDEN={'gold','correct','score','reference','expected_answer'}


def require(value,reason):
    if not value:raise ValueError(reason)


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def sha(data):return hashlib.sha256(data).hexdigest()


def allowed(name):
    return name in TOP or name in {PREFIX+x for x in POST} or name in {
        PREFIX+arm+'/'+f for arm in ('base','adapter') for f in SAFE|SCORED}


def no_links(path):
    require(not any(p.is_symlink() for p in (path,*path.parents)),'symlink_path')


def bounded_read(path,maximum=MAX_FILE,*,prefix=False):
    path=Path(path);no_links(path)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as stream:
        before=os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode) and 0<=before.st_size<=maximum,'bounded_regular_file')
        data=stream.read(before.st_size)
        after=os.fstat(stream.fileno())
    current=path.stat(follow_symlinks=False)
    require(len(data)==before.st_size and (before.st_dev,before.st_ino)==(after.st_dev,after.st_ino)==(current.st_dev,current.st_ino),'file_identity_changed')
    if prefix:
        require(before.st_size<=after.st_size<=maximum and after.st_size<=current.st_size<=maximum,'journal_truncated')
        return data[:data.rfind(b'\n')+1]
    require((before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns)==(current.st_size,current.st_mtime_ns),'file_changed')
    return data


def process_identity(pin):
    folder=Path('/proc')/str(pin['pid'])
    try:fields=(folder/'stat').read_text().rsplit(')',1)[1].split()
    except FileNotFoundError:return {'state':'absent','exited':True}
    require(int(fields[19])==pin['start_ticks'] and int(fields[2])==pin['pgid'],'process_PID_reused')
    if fields[0] not in {'Z','X'}:
        argv=[x.decode() for x in (folder/'cmdline').read_bytes().split(b'\0') if x]
        require(argv==pin['argv'],'process_argv_changed')
    return {'state':fields[0],'exited':fields[0] in {'Z','X'}}


def rows(data):
    require(not data or data.endswith(b'\n'),'incomplete_jsonl_line')
    return [json.loads(line) for line in data.splitlines() if line.strip()]


def retryable(row):
    return bool(row.get('retryable') or row.get('status') in {'prepare_failed','solve_failed','llm_error'}
        or any(s.get('status')=='llm_error' for s in row.get('samples',[])))


def validate_progress(payload,pins):
    require(all(allowed(name) for name in payload),'payload_allowlist')
    for name,pin in pins['files'].items():require(name in payload and sha(payload[name])==pin,'fixed_pin:'+name)
    load=lambda name:json.loads(payload[name])
    require(load('paired-launch.json')==pins['launch'] and load('service-launch.json')==pins['service'],'launch_identity')
    control=load('serving-controls.json');inputs=load('evaluation-inputs.json')
    require(control['engine_process']=={k:pins['service'][k] for k in ('pid','pgid','start_ticks','argv')},'service_control_identity')
    require(inputs['source_freeze_sha256']==pins['source_freeze_sha256'] and inputs['config_sha256']==pins['config_sha256'],'frozen_source_config')
    questions=rows(payload['questions.jsonl']);qmap={q['id']:q for q in questions};ids=[q['id'] for q in questions]
    require(len(questions)==len(qmap)==94 and load('questions.meta.json')['question_ids']==ids,'fixed94_questions')
    state={'completed':{},'run_ids':{},'terminal':{}}
    common_id=None
    for arm in ('base','adapter'):
        prefix=PREFIX+arm+'/'
        if prefix+'records.run.json' not in payload:
            require(not any(n.startswith(prefix) for n in payload),'records_without_manifest')
            state['completed'][arm]=0;state['terminal'][arm]=False;continue
        manifest=load(prefix+'records.run.json');common=manifest['common']
        run_id=sha(canonical({k:v for k,v in manifest.items() if k!='run_id'}))
        require(manifest['run_id']==run_id and manifest['arm']==arm
            and manifest['common_id']==sha(canonical(common)) and manifest['inference_reference_blind'] is True,'arm_manifest_identity')
        require(manifest['model_alias']==pins[arm+'_alias'] and manifest['serving_controls_sha256']==pins['files']['serving-controls.json'],'arm_alias_controls')
        require(common['inputs_sha256']==pins['files']['evaluation-inputs.json']
            and common['source_freeze_sha256']==pins['source_freeze_sha256'] and common['config_sha256']==pins['config_sha256']
            and common['evaluator_sha256']==pins['evaluator_sha256'] and common['questions_sha256']==pins['files']['questions.jsonl']
            and common['question_ids']==ids and common['engine_common']==control['engine_common']
            and common['server_process']==control['engine_process'],'arm_common_pins')
        require(common_id is None or common_id==manifest['common_id'],'paired_common_drift');common_id=manifest['common_id']
        state['run_ids'][arm]=run_id
        current={};counts={}
        for record in rows(payload.get(prefix+'attempt-records.jsonl',b'')):
            qid=record['id'];counts[qid]=counts.get(qid,0)+1
            require(qid in qmap and record['run_id']==run_id and record['data_version']=='8:36'
                and not FORBIDDEN & record.keys() and counts[qid]<=3,'journal_identity')
            question={k:record.get(k) for k in ('id','business_id','question','as_of_date')}
            require(question==qmap[qid] and record['question_hash']==sha(canonical(question)),'journal_question')
            require(qid not in current or retryable(current[qid]),'terminal_retried')
            current[qid]=record
        canonical_records=[current[qid] for qid in ids if qid in current]
        if prefix+'records.jsonl' in payload:require(rows(payload[prefix+'records.jsonl'])==canonical_records,'canonical_journal_drift')
        state['completed'][arm]=sum(not retryable(record) for record in current.values())
        terminal=False
        if prefix+'INFERENCE_COMPLETE.json' in payload:
            stamp=load(prefix+'INFERENCE_COMPLETE.json')
            require(stamp['run_id']==run_id and stamp['n']==94 and stamp['all_terminal_noninfra'] is True
                and stamp['reference_contents_read'] is False and state['completed'][arm]==94
                and stamp['records_sha256']==sha(payload[prefix+'records.jsonl'])
                and stamp['journal_sha256']==sha(payload[prefix+'attempt-records.jsonl']),'terminal_stamp')
            terminal=True
        state['terminal'][arm]=terminal
    state['common_id']=common_id
    state['both_inference_terminal']=all(state['terminal'].values())
    request=load(PREFIX+'initial-request-controls.json') if PREFIX+'initial-request-controls.json' in payload else None
    state['references_allowed']=state['both_inference_terminal'] and isinstance(request,dict) and request.get('matched') is True
    scored={PREFIX+arm+'/'+name for arm in ('base','adapter') for name in SCORED}|{PREFIX+'paired-evaluation.json',PREFIX+'paired-breakdown.json'}
    require(state['references_allowed'] or not scored & payload.keys(),'reference_before_both_terminal')
    state['terminal_complete']=False
    final=PREFIX+'paired-evaluation.json'
    if final in payload:
        pair=load(final)
        require(pair['status']=='both94_arms_independently_source_scored' and pair['pipeline_validation_denominator']==94
            and pair['common_id']==common_id and pair['actual_initial_request_controls']==request,'terminal_pair_identity')
        for arm in ('base','adapter'):
            prefix=PREFIX+arm+'/';metrics=load(prefix+'metrics.json')
            require(metrics['run_id']==pair[arm+'_run_id']==state['run_ids'][arm] and metrics['common_id']==common_id
                and metrics['n']==94 and metrics['question_ids']==ids
                and metrics['manifest_sha256']==sha(payload[prefix+'records.run.json'])
                and metrics['input_manifest_sha256']==pins['files']['evaluation-inputs.json']
                and metrics['all_terminal_noninfra'] is True and metrics['reference_first_opened_after_both_arms_terminal'] is True
                and metrics['shared_context_cache_one_process'] is True and metrics['all']==pair[arm]
                and metrics['initial_request_controls_sha256']==sha(payload[PREFIX+'initial-request-controls.json']),'terminal_arm_metrics')
            for name,pin in metrics['files'].items():
                require(prefix+name in payload and sha(payload[prefix+name])==pin,'terminal_file_pin')
        state['terminal_complete']=True
    return state


def capture(root,pins):
    root=Path(root);payload={};paths={}
    def add(name,path,optional=False,prefix=False):
        if optional and not path.exists():return
        payload[name]=bounded_read(path,prefix=prefix);paths[name]=(path,prefix)
        require(sum(map(len,payload.values()))<=MAX_TOTAL,'snapshot_total_bound')
    for name in TOP:
        path=root/name
        if name in {'questions.jsonl','questions.meta.json'}:
            path=root/'research/goal096/finetuning/validation_eval'/name
            if not path.exists():path=root/name  # Small CPU fixtures; still pinned exactly.
        add(name,path,optional=name not in pins['files'])
    for arm in ('base','adapter'):
        for name in SAFE:
            add(PREFIX+arm+'/'+name,root/PREFIX/arm/name,optional=True,prefix=name=='attempt-records.jsonl')
    initial=PREFIX+'initial-request-controls.json';add(initial,root/initial,optional=True)
    state=validate_progress(payload,pins)
    if state['references_allowed']:
        for arm in ('base','adapter'):
            for name in SCORED:add(PREFIX+arm+'/'+name,root/PREFIX/arm/name,optional=True)
        for name in POST-{'initial-request-controls.json'}:add(PREFIX+name,root/PREFIX/name,optional=True)
        state=validate_progress(payload,pins)
    for name,(path,prefix) in paths.items():
        value=bounded_read(path,prefix=prefix)
        require(value.startswith(payload[name]) if prefix else value==payload[name],'capture_changed:'+name)
    return payload,state


def snapshot(pins):
    process={name:process_identity(pins[name]) for name in ('launch','service')}
    payload,state=capture(Path(pins['root']),pins)
    snapshot_id=uuid.uuid4().hex;directory=Path(pins['snapshot_root'])/snapshot_id;no_links(directory)
    directory.mkdir(parents=True,exist_ok=False,mode=0o700)
    manifest={**state,'snapshot_id':snapshot_id,'pins_sha256':sha(canonical(pins)),'process':process,
        'created_utc':datetime.now(timezone.utc).isoformat(),
        'files':{name:{'bytes':len(data),'sha256':sha(data)} for name,data in sorted(payload.items())}}
    archive=directory/'pair.tar.xz'
    with tarfile.open(archive,'w:xz',preset=1) as tar:
        for name,data in sorted({**payload,'manifest.json':canonical(manifest)+b'\n'}.items()):
            member=tarfile.TarInfo(name);member.size=len(data);member.mode=0o600;member.mtime=0
            tar.addfile(member,BytesIO(data))
    data=bounded_read(archive,MAX_ARCHIVE)
    receipt={k:manifest[k] for k in ('snapshot_id','pins_sha256','completed','run_ids','both_inference_terminal','references_allowed','terminal_complete')}
    receipt.update(bytes=len(data),sha256=sha(data),archive=str(archive))
    (directory/'receipt.json').write_bytes(canonical(receipt)+b'\n')
    return receipt,data


def verify_archive(path,receipt,destination,pins):
    require(re.fullmatch('[0-9a-f]{32}',receipt['snapshot_id']) and receipt['pins_sha256']==sha(canonical(pins)),'snapshot_frame_identity')
    data=bounded_read(path,MAX_ARCHIVE)
    require(len(data)==receipt['bytes'] and sha(data)==receipt['sha256'],'archive_pin')
    payload={};total=0
    with tarfile.open(fileobj=BytesIO(data),mode='r:xz') as tar:
        for member in tar:
            require((allowed(member.name) or member.name=='manifest.json') and member.name not in payload and member.isfile(),'archive_member_allowlist')
            total+=member.size;require(0<=member.size<=MAX_FILE and total<=MAX_TOTAL,'archive_payload_bound')
            value=tar.extractfile(member).read(member.size+1);require(len(value)==member.size,'archive_member_size')
            payload[member.name]=value
    require('manifest.json' in payload,'manifest_missing');manifest=json.loads(payload.pop('manifest.json'))
    require(all(manifest[k]==receipt[k] for k in ('snapshot_id','pins_sha256','completed','run_ids','both_inference_terminal','references_allowed','terminal_complete')),'frame_manifest_identity')
    require(set(manifest['files'])==set(payload),'manifest_inventory')
    for name,value in payload.items():require(manifest['files'][name]=={'bytes':len(value),'sha256':sha(value)},'payload_pin')
    state=validate_progress(payload,pins)
    require(all(state[k]==manifest[k] for k in state),'snapshot_state_identity')
    destination=Path(destination);no_links(destination);require(not destination.exists(),'fresh_extract_required')
    destination.mkdir(parents=True,exist_ok=False,mode=0o700)
    for name,value in {**payload,'manifest.json':canonical(manifest)+b'\n'}.items():
        target=destination/name;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as stream:stream.write(value)
    return {'status':'terminal_backup_verified' if state['terminal_complete'] else 'progress_backup_verified',
        **state,'process':manifest['process'],'GPU_used':False,'model_calls':0}

PINS = {'root': '/marimo/goal096-paired94-v1', 'snapshot_root': '/marimo/goal096-paired94-backups', 'launch': {'pid': 45641, 'pgid': 45641, 'start_ticks': 1490213, 'argv': ['/marimo/zaic26-evaluation-venv/bin/python', '-B', '/marimo/goal096-paired94-v1/research/goal096/finetuning/validation_eval/evaluate.py', 'paired', '--inputs', '/marimo/goal096-paired94-v1/evaluation-inputs.json', '--inputs-sha256', '3631c369d23c8e1b16e1820c11d1c3127c059bb5a4aa7f9d544a441872e58ebd', '--serving-controls', '/marimo/goal096-paired94-v1/serving-controls.json', '--serving-controls-sha256', '5f4d41d13da802546b6c6a259da229d41369e2220198a908f7f2255869cf8ae1', '--model-alias', 'gemma-43c9d014b231-43c9d014b231', '--adapter-alias', 'goal096-v48-sft20', '--workers', '32', '--server-max-num-seqs', '48', '--output', '/marimo/goal096-paired94-v1/paired-validation-v1'], 'serving_controls_sha256': '5f4d41d13da802546b6c6a259da229d41369e2220198a908f7f2255869cf8ae1', 'inputs_sha256': '3631c369d23c8e1b16e1820c11d1c3127c059bb5a4aa7f9d544a441872e58ebd', 'started_utc': '2026-11-11T17:11:58.217132+00:00', 'base_and_adapter_smoke_passed': True, 'pipeline_accuracy_measured': False}, 'service': {'pid': 44644, 'pgid': 44644, 'start_ticks': 1457315, 'argv': ['/marimo/zaic26-evaluation-venv/bin/python', '-m', 'vllm.entrypoints.cli.main', 'serve', 'google/gemma-4-12B-it', '--served-model-name', 'gemma-43c9d014b231-43c9d014b231', '--revision', '43c9d014b231474fa7212dbb48a762566c2b255d', '--tokenizer-revision', '43c9d014b231474fa7212dbb48a762566c2b255d', '--port', '8000', '--max-model-len', '32768', '--gpu-memory-utilization', '0.85', '--max-num-seqs', '48', '--enable-prefix-caching', '--reasoning-parser', 'gemma4', '--dtype', 'bfloat16', '--enable-lora', '--max-loras', '1', '--max-lora-rank', '8', '--lora-dtype', 'bfloat16', '--lora-modules', '{"name":"goal096-v48-sft20","path":"/marimo/goal096-finetuning-code/train-v1/training/group-0020/adapter","base_model_name":"gemma-43c9d014b231-43c9d014b231"}'], 'training_complete_sha256': '1ad5f0c3df05b4017aa3662d750018115a276a240ff3a2d769c13dc039972361', 'adapter_identity_sha256': 'da0824138066d0d467a8628c2c82cf65f6d26f268dc5bbed6d82c101d625fc8d', 'started_utc': '2026-11-11T17:06:29.238988+00:00', 'weights_shared': True, 'effective_dtype_requested': 'bfloat16', 'adapter_serving_verified': False, 'base_quality_unmeasured_under_this_service': True, 'env_overrides': {'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1', 'PYTHONDONTWRITEBYTECODE': '1', 'VLLM_USE_FLASHINFER_SAMPLER': '0'}, 'previous_startup_failure': 'FlashInfer sampler JIT CUDA compiler/toolkit headers incompatible, before any model call', 'previous_launch_sha256': '88e172bc8f12918c1afdd21915184d5bcef6062a01b63a85929e1d6dc92f8150', 'previous_log_sha256': '900ada89e500dfeb3698176ed78cea8ca14f328ece6462f9772eb938f0d6d19f', 'sampling_implementation': 'vLLM supported Torch/Triton fallback, identical engine for both arms'}, 'files': {'evaluation-inputs.json': '3631c369d23c8e1b16e1820c11d1c3127c059bb5a4aa7f9d544a441872e58ebd', 'serving-controls.json': '5f4d41d13da802546b6c6a259da229d41369e2220198a908f7f2255869cf8ae1', 'paired-launch.json': '48dbdef21bd6b3f3b549d0f782a62effdb57aa72ee7d0eed280273145dcc9332', 'service-launch.json': 'd8184d37c1d1eb8c2f1b8e2819b631db6f81afd00d2d6aa0af67842138231cc1', 'questions.jsonl': '86f39ee97541607850039b8c99b60aeed3d5d8b9521db945082bb8b8f44dad90', 'questions.meta.json': 'af861239ee1ec8fc64d4051275b7bc026220c61f040bffedbb56d68248666bd9'}, 'source_freeze_sha256': '5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a', 'config_sha256': '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8', 'evaluator_sha256': '5a262d74f72d09ff06a4d857da956722b12d42238f7b9b316bc1596d0f56bafb', 'base_alias': 'gemma-43c9d014b231-43c9d014b231', 'adapter_alias': 'goal096-v48-sft20'}
_receipt, _archive_bytes = snapshot(PINS)
import marimo._code_mode as cm
async with cm.get_context() as ctx:
    _component = ctx.globals['mo'].download(_archive_bytes,
        filename='paired94_'+_receipt['snapshot_id']+'.tar.xz',
        mimetype='application/x-xz',label='Download paired evaluation backup')
_receipt['component'] = _component.text
print('PAIRED94_BACKUP='+json.dumps(_receipt,sort_keys=True))
