"""Fresh paired TRAIN100 using one original owner; no preparation or scoring.

Install as STUDY/train100-v1/worker.py beside the unchanged launcher.py.
INFER_INPUTS.json pins source_audit and comparison ({path,sha256} each), and
names model_assets_root. CODE.json is a STUDY-relative hash inventory including
this worker, launcher, INFER_INPUTS and the three original runtime files.
"""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
ARMS = ('baseline','candidate')
WORKERS = 4
NATIVE_SHA = 'be75f5ee7467b301a25ac90069bd3de995af48230b31efa5a696870abe724d9c'
LAUNCHER_SHA = 'e1f01274643143ecc1207a72e4226d206adad3267ad7ae81e20e236687ad7c7d'
FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
CANDIDATE_FREEZE_SHA = 'c4079899d1007386fd444b3db775cda85722b6df01888261a0d712f4a734bffe'
CANDIDATE_SHA = '987c620fabf8ea54e7b0ffc02b102819c27ea2da216105e3c90a671b7268bd0f'
MODEL_OWNER_SHA = 'bfe65a57a5be7d6c1c097d55b7474625ea8218eec6fc605b2ea1814052ff9aaa'
MODEL_RELEASE_SHA = 'd7bb042d8995bf1e364d03355ff67a11b18c4e7e52321d240b3bfbbf4072d77a'
LOCK_SHA = '04e7114e6a359d19c22dde505f8b6031f7b2fbd25e1ef247d891deeba4bd9a1f'
MODEL_REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
HELPERS = {'protocol.py':'d770450cc1671e805586bc74bcf23aa1621921777ccd4c44edea2cc7d93501c1',
           'run_study.py':'2b064282288c8c7598e8c5f1844aeb0ebe1a6fd9bf0d3c7f32c74e7d71c45466'}


def require(ok,message):
    if not ok: raise ValueError(message)


def sha(path):
    path = Path(path);before = path.stat()
    with path.open('rb') as stream: value = hashlib.file_digest(stream,'sha256').hexdigest()
    after = path.stat()
    require((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)==
            (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns),'file changed while hashing')
    return value


def read(path):
    return json.loads(Path(path).read_text())


def save(root,name,value):
    target = Path(root)/name;temporary = target.with_name(target.name+'.tmp')
    temporary.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    temporary.replace(target)


def module(path,name):
    spec = importlib.util.spec_from_file_location(name,path)
    result = importlib.util.module_from_spec(spec)
    exec(compile(Path(path).read_bytes(),str(path),'exec'),result.__dict__)
    return result


def validate_namespace():
    sensitive = {'HF_TOKEN','GH_TOKEN','GITHUB_TOKEN','HUGGING_FACE_HUB_TOKEN','OPENAI_API_KEY',
                 'AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN'}
    require(not any(os.environ.get(name) for name in sensitive),'credential environment must be empty')
    require([name for _,name in socket.if_nameindex()]==['lo'],'private loopback-only namespace required')
    for name in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','FLASHINFER_NO_DOWNLOAD'):
        require(os.environ.get(name)=='1','offline launcher environment differs: '+name)
    require(os.environ.get('TENSOR_PARALLEL_SIZE')=='1','original TP1 owner required')
    for name in ('MODEL_REVISION','TOKENIZER_REVISION'):
        require(os.environ.get(name)==MODEL_REVISION,'original pinned revision required: '+name)


def coverage_gate(root,gate):
    study = Path(root).parent
    bound = {}
    for name in ('source_audit','comparison'):
        entry = gate[name];path = Path(entry['path']).resolve()
        require(sha(path)==entry['sha256'],'pinned source gate differs: '+name)
        bound[name] = read(path)
    archive,comparison = bound['source_audit'],bound['comparison']
    require(archive.get('status')=='VERIFIED_TERMINAL_SOURCE_ARCHIVE' and
            archive.get('actual_worker_exit_recorded') is True and archive.get('phase')=='COMPLETE' and
            archive.get('model_calls')==0 and archive.get('code_pins_unchanged') is True and
            archive.get('repo_private_independently_checked') is True,'independent terminal source archive required')
    require(sha(study/'CODE.json')==archive['code_receipt_sha256'],'archived source CODE differs')
    require(sha(study/'INPUTS.json')==archive['files_sha256']['INPUTS.json'],'archived INPUTS differs')
    require(archive['source_file_counts']=={'baseline':58,'candidate':60} and
            archive['baseline_freeze_sha256']==FREEZE_SHA and archive['candidate_freeze_sha256']==CANDIDATE_FREEZE_SHA and
            archive['candidate_manifest_sha256']==CANDIDATE_SHA and archive['configuration_sha256']==CONFIG_SHA,
            'archived source lineage differs')
    require(comparison.get('status')=='PASS_SOURCE_ONLY_PAIRED_COVERAGE' and
            comparison.get('model_calls')==comparison.get('network_calls')==0 and
            comparison.get('coverage_code_pins_sha256')==archive['code_receipt_sha256'],
            'passing paired source-only comparison required')
    require(comparison.get('input_files_sha256') and all(
        archive['files_sha256'].get('coverage-v1/'+name)==pin
        for name,pin in comparison['input_files_sha256'].items()),'archived coverage/comparison binding differs')
    train = comparison['cohorts']['train100']
    require(train.get('question_count')==100 and type(train.get('consumed_exposure_count')) is int and
            train['consumed_exposure_count']>0,'TRAIN100 consumed exposure must be positive')
    expected = {'native_arm_sha256':NATIVE_SHA,'baseline_freeze_sha256':FREEZE_SHA,
        'candidate_source_freeze_sha256':CANDIDATE_FREEZE_SHA,'candidate_manifest_sha256':CANDIDATE_SHA,
        'configuration_sha256':CONFIG_SHA}
    require(all(comparison.get('resumed_audit',{}).get(k)==v for k,v in expected.items()),
            'source comparison lineage pins differ')
    return {'archive':archive,'comparison':comparison,'receipts':gate}


def validate_code(root):
    root = Path(root);study = root.parent;pins = read(root/'CODE.json')
    required = {root.name+'/worker.py',root.name+'/launcher.py',root.name+'/INFER_INPUTS.json',
                'runtime/native_arm.py',*('runtime/support/'+name for name in HELPERS)}
    require(isinstance(pins,dict) and required<=set(pins),'paired worker code inventory incomplete')
    for name,pin in pins.items():
        require(isinstance(name,str) and not Path(name).is_absolute() and '..' not in Path(name).parts,
                'unsafe code inventory path')
        require(sha(study/name)==pin,'paired worker code pin differs: '+name)
    require(pins['runtime/native_arm.py']==NATIVE_SHA and pins[root.name+'/launcher.py']==LAUNCHER_SHA,
            'native arm or original namespace launcher differs')
    require(all(pins['runtime/support/'+name]==pin for name,pin in HELPERS.items()),'runtime helpers differ')
    return pins


def validate_assets(root,assets,source):
    owner = source/'docker/predict.py';release_path = owner.with_name('release.json')
    require(sha(owner)==MODEL_OWNER_SHA and sha(release_path)==MODEL_RELEASE_SHA,'original owner/release differs')
    require(sha(assets/'requirements.lock')==LOCK_SHA,'original bootstrap lock differs')
    require(read(assets/'bootstrap-exit.json').get('returncode')==0,'original asset bootstrap failed')
    release,ready = read(release_path),read(assets/'assets-ready.json')
    require(len(release['model_files'])==7 and ready.get('files')==release['model_files'] and
            ready.get('model_revision')==release['model_revision']==MODEL_REVISION and
            ready.get('release_archive_sha256')==release['archive_sha256'],'seven original ready assets required')
    require((root/'env').resolve()==(assets/'env').resolve() and
            (root/'models/gemma').resolve()==(assets/'models/gemma').resolve(),'original environment/models binding differs')
    require(Path(os.environ.get('MODEL_PATH','')).resolve()==(root/'models/gemma').resolve(),
            'launcher model root differs')
    for name,entry in release['model_files'].items():
        require((assets/'models/gemma'/name).is_file() and (assets/'models/gemma'/name).stat().st_size==entry['bytes'],
                'original model asset missing or wrong size: '+name)
    return {'model_id':release['served_model_name'],'assets_ready_sha256':sha(assets/'assets-ready.json'),
        'model_owner_sha256':MODEL_OWNER_SHA,'model_release_sha256':MODEL_RELEASE_SHA,
        'requirements_sha256':LOCK_SHA,'model_revision':MODEL_REVISION,
        'bootstrap_exit_sha256':sha(assets/'bootstrap-exit.json')}


def validate(root):
    root = Path(root).resolve();study = root.parent
    validate_namespace();pins = validate_code(root);gate_input = read(root/'INFER_INPUTS.json')
    gate = coverage_gate(root,gate_input)
    inputs = read(study/'INPUTS.json');train = inputs['datasets']['train100']
    sources = {'baseline':Path(inputs['baseline_source']).resolve(),'candidate':(study/'source').resolve()}
    runtime = study/'runtime';native = module(runtime/'native_arm.py','paired_request_pinned_native')
    sources_checked = {arm:native.validate_source(source) for arm,source in sources.items()}
    require(all(row['kind']==arm for arm,row in sources_checked.items()),'selected source arm identity differs')
    require(sha(sources['candidate']/'source-freeze.json')==CANDIDATE_FREEZE_SHA and
            sha(sources['candidate']/'candidate.json')==CANDIDATE_SHA,'candidate source60 pins differ')
    archive = gate['archive'];receipt_path = Path(train['receipt'])
    require(sha(receipt_path)==train['receipt_sha256']==archive['files_sha256']['receipts/train100.json'],
            'TRAIN restoration receipt differs')
    receipt = read(receipt_path)
    require(receipt.get('returncode')==0 and receipt.get('reference_content_copied') is False and
            receipt.get('prior_predictions_copied') is False,'reference-blind restoration required')
    split,prepared = Path(train['split']).resolve(),Path(train['prepared']).resolve()
    require(native.input_tree(split)==receipt['split_sha256']==archive['raw_sha256']['train100'] and
            len(receipt['split_sha256'])==train['raw_files']==70,'exact TRAIN70 raw inputs differ')
    require(native.input_tree(prepared,exclude_locks=True)==receipt['baseline_prepared_sha256']==
            archive['prepared_sha256']['train100'] and len(receipt['baseline_prepared_sha256'])==train['prepared_files']==40,
            'exact original TRAIN40 prepared inputs differ')
    questions = [json.loads(line) for line in (split/'questions.jsonl').read_text().splitlines() if line.strip()]
    require(len(questions)==len({q['id'] for q in questions})==train['questions']==100 and
            all(set(q)=={'id','business_id','question','as_of_date'} and
                all(isinstance(v,str) and v.strip() for v in q.values()) for q in questions),'complete TRAIN100 inputs required')
    businesses = sorted({q['business_id'] for q in questions})
    require(len(businesses)==train['businesses']==10,'TRAIN10 business closure differs')
    require(not set(businesses)&{r['business_id'] for r in sources_checked['baseline']['pool_rows']},'TRAIN overlaps R0')
    native.prepared_inputs(prepared,businesses)
    coverage = {}
    for arm in ARMS:
        relative = f'coverage-v1/runs/train100-{arm}/study.json';path = study/relative
        require(sha(path)==archive['files_sha256'][relative],'archived TRAIN coverage study differs: '+arm)
        row = read(path);before = row['protected_before']
        require(row['status']=='COMPLETE' and row['mode']=='coverage' and row['inputs_unchanged'] is True and
                before==row['protected_after'] and before['source']==sources_checked[arm]['source_files'] and
                before['split']==receipt['split_sha256'] and before['prepared']==receipt['baseline_prepared_sha256'] and
                row['question_ids']==[q['id'] for q in questions], 'coverage/inference source and TRAIN input identity differs')
        coverage[arm] = row
    assets = Path(gate_input['model_assets_root']).resolve()
    model = validate_assets(root,assets,sources['baseline'])
    checked = {'sources':sources,'split':split,'prepared':prepared,'runtime':runtime,'native':native,
        'weights':root/'models/gemma','owner':sources['baseline']/'docker/predict.py','model_id':model['model_id'],
        'assets_root':assets,'assets':model,'gate':gate,'code_pins':pins,'coverage':coverage,
        'question_ids':[q['id'] for q in questions]}
    checked['snapshot'] = snapshot(root,checked)
    return checked


def snapshot(root,checked):
    root = Path(root);study = root.parent
    fixed = [root/'CODE.json',root/'INFER_INPUTS.json',study/'CODE.json',study/'INPUTS.json',
             checked['owner'],checked['owner'].with_name('release.json'),Path(read(study/'INPUTS.json')['datasets']['train100']['receipt'])]
    fixed += [checked['assets_root']/name for name in ('assets-ready.json','bootstrap-exit.json','requirements.lock')]
    fixed += [Path(checked['gate']['receipts'][name]['path']) for name in ('source_audit','comparison')]
    return {'arms':{arm:checked['native'].snapshot(source,checked['split'],checked['prepared'],checked['runtime']/'support')
                    for arm,source in checked['sources'].items()},
            'fixed':{str(path):sha(path) for path in fixed},'code':validate_code(root)}


def readonly_directories(paths):
    resolved = sorted({Path(path).resolve(strict=True) for path in paths})
    require(all(path.is_dir() for path in resolved),'read-only bind requires directory inputs')
    for path in resolved:
        subprocess.run(['mount','--bind',str(path),str(path)],check=True)
        subprocess.run(['mount','-o','remount,bind,ro',str(path)],check=True)
    return list(map(str,resolved))


def protect_inputs(root,checked):
    paths = readonly_directories([*checked['sources'].values(),checked['split'],checked['prepared'],
                                  checked['runtime'],checked['weights']])
    save(root,'read-only-inputs.json',{'paths':paths,'mountinfo':Path('/proc/self/mountinfo').read_text(),
         'network_interfaces':[name for _,name in socket.if_nameindex()],'file_binds':0})


def enable_loopback(root):
    # A fresh network namespace contains lo but starts with it DOWN.
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as control:
        request = struct.pack('16sH22x',b'lo',0)
        before = struct.unpack_from('H',fcntl.ioctl(control.fileno(),0x8913,request),16)[0]
        if not before & 1:
            fcntl.ioctl(control.fileno(),0x8914,struct.pack('16sH22x',b'lo',before|1))
        after = struct.unpack_from('H',fcntl.ioctl(control.fileno(),0x8913,request),16)[0]
    require(after & 1,'private loopback activation failed')
    save(root,'offline-network.json',{'interface':'lo','flags_before':before,'flags_after':after,'loopback_up':True})


def initialize_gpu(root):
    import importlib.metadata
    import torch
    require(torch.cuda.is_available() and torch.cuda.device_count()==1,'one visible GPU required')
    save(root,'gpu-info.json',{'name':torch.cuda.get_device_name(0),
        'memory_bytes':torch.cuda.get_device_properties(0).total_memory,
        'versions':{name:importlib.metadata.version(name) for name in ('torch','vllm','transformers','duckdb')},
        'network_interfaces':[name for _,name in socket.if_nameindex()]})


def load_owner(path):
    return module(path,'original_request_train_model_owner')


def process_identity(pid):
    directory = Path('/proc')/str(pid)
    try:
        # The comm field may contain spaces; fields after its closing parenthesis are unambiguous.
        ticks = (directory/'stat').read_text().rsplit(')',1)[1].split()[19]
        argv = (directory/'cmdline').read_bytes().decode().strip('\0').split('\0')
        parent = next(row.split()[1] for row in (directory/'status').read_text().splitlines() if row.startswith('PPid:'))
        return {'pid':pid,'start_ticks':ticks,'argv':argv,'parent':int(parent)}
    except (FileNotFoundError,ProcessLookupError):
        return None


def owned_model(weights):
    owned = []
    for directory in Path('/proc').iterdir():
        if not directory.name.isdigit(): continue
        row = process_identity(int(directory.name))
        if row and row['parent']==os.getpid() and 'vllm.entrypoints.cli.main' in row['argv']:
            owned.append(row)
    require(len(owned)==1,'expected exactly one owned original vLLM service')
    row = owned[0];argv = row['argv']
    expected = {'--host':'127.0.0.1','--port':'8000','--tensor-parallel-size':'1',
                '--max-model-len':'32768','--max-num-seqs':'48'}
    require(str(weights) in argv and all(flag in argv and argv[argv.index(flag)+1]==value for flag,value in expected.items()),
            'owned server root/capacity differs')
    return row


def model_stopped(process):
    current = process_identity(process['pid'])
    return current is None or current['start_ticks']!=process['start_ticks']


def execute(root,checked):
    children,logs,exits = {},[],{}
    try:
        for arm in ARMS:
            log = (root/(arm+'-inference.log')).open('x');logs.append(log)
            argv = [str(root/'env/bin/python'),'-I','-B','-u',str(checked['runtime']/'native_arm.py'),
                '--source',str(checked['sources'][arm]),'--split',str(checked['split']),
                '--prepared',str(checked['prepared']),'--helper-dir',str(checked['runtime']/'support'),
                '--out',str(root/'runs'/arm),'--workers',str(WORKERS),
                '--model-root',str(checked['weights']),'--model-id',checked['model_id'],'--infer']
            children[arm] = subprocess.Popen(argv,stdout=log,stderr=subprocess.STDOUT,cwd=root)
        for arm,child in children.items():exits[arm] = {'pid':child.pid,'returncode':child.wait()}
        require(all(row['returncode']==0 for row in exits.values()),'one or more TRAIN100 arm exits failed')
    finally:
        for arm,child in children.items():
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=30)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)
            exits[arm] = {'pid':child.pid,'returncode':child.poll()}
        save(root,'arm-exits.json',exits)
        for log in logs:log.close()
    results = {}
    for arm in ARMS:
        out = root/'runs'/arm;row = read(out/'study.json')
        require(row.get('status')=='COMPLETE' and row.get('mode')=='infer' and row.get('question_count')==100 and
                row.get('cohort_complete') is True and row.get('inputs_unchanged') is True and
                row.get('workers')==WORKERS and not row.get('infrastructure_ids') and not row.get('error') and
                row['protected_before']==row['protected_after'],'actual TRAIN100 inference arm incomplete: '+arm)
        require(row['source_kind']==arm and row['source_file_count']==(58 if arm=='baseline' else 60),
                'inference source identity differs')
        if 'question_ids' in checked:
            require(row['question_ids']==checked['question_ids'] and
                    all(row['protected_before'][key]==checked['coverage'][arm]['protected_before'][key]
                        for key in ('source','split','prepared')),'inference arm source/input closure differs')
        require(set(row['files_sha256'])=={'records.jsonl','calls.jsonl','submission.jsonl'} and
                all(sha(out/name)==pin for name,pin in row['files_sha256'].items()),'inference output hash differs')
        records = [json.loads(line) for line in (out/'records.jsonl').read_text().splitlines() if line.strip()]
        submission = [json.loads(line) for line in (out/'submission.jsonl').read_text().splitlines() if line.strip()]
        identifiers = row['question_ids']
        require(len(records)==len(identifiers)==len(set(identifiers))==100 and
                len({record['id'] for record in records})==100 and
                {record['id'] for record in records}==set(identifiers) and
                all(record['status'] in {'agree','all_failed','no_agreement','source_verified','source_plan'} for record in records) and
                [record['id'] for record in submission]==identifiers,'native records/submission must close all100 questions')
        results[arm] = {key:row[key] for key in ('status','question_count','inputs_unchanged')}
    return results


def run(root=ROOT,preflight_only=False):
    root = Path(root).resolve();began = time.monotonic();owned = None;cleaned = False
    try:
        require(not any((root/name).exists() for name in ('state.json','model-launch.json','arm-exits.json','runs')),
                'paired inference output must be fresh')
        sys.dont_write_bytecode = True
        checked = validate(root)
        save(root,'preflight.json',{'status':'VERIFIED','questions':100,'workers_per_arm':WORKERS,
            'protected':checked['snapshot'],'model_calls':0,'source_audit_revision':checked['gate']['archive']['revision']})
        if preflight_only:return
        protect_inputs(root,checked);enable_loopback(root);initialize_gpu(root)
        save(root,'state.json',{'phase':'loading_model','questions_per_arm':100,'workers_per_arm':WORKERS})
        owner = load_owner(checked['owner'])
        with owner.model_resources(root/'model-logs') as (client,seconds):
            owned = owned_model(checked['weights'])
            save(root,'model-launch.json',{**owned,'expected_model_root':str(checked['weights']),
                'resolved_model_root':str(checked['weights'].resolve()),'served':client.check_model(str(checked['weights'])),
                'load_seconds':seconds,**checked['assets'],'code_pins':checked['code_pins'],
                'tensor_parallel_size':1,'workers_per_arm':WORKERS})
            save(root,'state.json',{'phase':'paired_inference','questions_per_arm':100,'workers_per_arm':WORKERS})
            results = execute(root,checked)
            client.check_model(str(checked['weights']))
        cleaned = model_stopped(owned)
        require(cleaned,'owned model service remains after owner context cleanup')
        require(snapshot(root,checked)==checked['snapshot'],'protected inputs or runtime code changed')
        save(root,'state.json',{'phase':'COMPLETE','questions_per_arm':100,'workers_per_arm':WORKERS,
            'model_service_cleaned_up':True,'inputs_unchanged':True,'code_pins_unchanged':True,'results':results})
    except BaseException as error:
        if owned is not None:cleaned = model_stopped(owned)
        save(root,'state.json',{'phase':'FAILED','error_type':type(error).__name__,'error':str(error),
            'model_service_cleaned_up':cleaned})
        raise
    finally:
        if not preflight_only:save(root,'worker-finish.json',{'wall_s':time.monotonic()-began})


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--preflight-only',action='store_true')
    args = parser.parse_args();run(args.root,args.preflight_only)
