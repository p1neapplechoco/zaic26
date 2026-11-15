"""Research worker admission and cleanup, using no GPU or model transport."""
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent


def load():
    path = HERE/'infer_worker.py'
    assert path.is_file(), 'paired inference worker is not implemented'
    spec = importlib.util.spec_from_file_location('request_infer_worker_test',path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value))


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_coverage_gate_requires_exercised_train_and_binds_the_independent_archive(tmp_path):
    worker = load()
    study = tmp_path/'study';root = study/'train100-v1';root.mkdir(parents=True)
    write(study/'CODE.json',{'runtime/native_arm.py':worker.NATIVE_SHA})
    write(study/'INPUTS.json',{'datasets':{}})
    audit = {'status':'VERIFIED_TERMINAL_SOURCE_ARCHIVE','actual_worker_exit_recorded':True,
        'phase':'COMPLETE','model_calls':0,'code_pins_unchanged':True,
        'repo_private_independently_checked':True,'code_receipt_sha256':file_sha(study/'CODE.json'),
        'files_sha256':{'INPUTS.json':file_sha(study/'INPUTS.json'),
            'coverage-v1/runs/train100-candidate/study.json':'3'*64},
        'source_file_counts':{'baseline':58,'candidate':60},
        'baseline_freeze_sha256':worker.FREEZE_SHA,'candidate_freeze_sha256':worker.CANDIDATE_FREEZE_SHA,
        'candidate_manifest_sha256':worker.CANDIDATE_SHA,'configuration_sha256':worker.CONFIG_SHA,
        'raw_sha256':{'train100':{'questions.jsonl':'1'*64}},
        'prepared_sha256':{'train100':{'db/fictional.duckdb':'2'*64}}}
    comparison = {'status':'PASS_SOURCE_ONLY_PAIRED_COVERAGE','model_calls':0,'network_calls':0,
        'coverage_code_pins_sha256':file_sha(study/'CODE.json'),
        'cohorts':{'train100':{'question_count':100,'consumed_exposure_count':1}},
        'input_files_sha256':{'runs/train100-candidate/study.json':'3'*64},
        'resumed_audit':{'native_arm_sha256':worker.NATIVE_SHA,
            'baseline_freeze_sha256':worker.FREEZE_SHA,'candidate_source_freeze_sha256':worker.CANDIDATE_FREEZE_SHA,
            'candidate_manifest_sha256':worker.CANDIDATE_SHA,'configuration_sha256':worker.CONFIG_SHA}}
    write(study/'audit.json',audit);write(study/'comparison.json',comparison)
    gate = {kind:{'path':str(study/name),'sha256':file_sha(study/name)}
            for kind,name in [('source_audit','audit.json'),('comparison','comparison.json')]}
    checked = worker.coverage_gate(root,gate)
    assert checked['archive']['raw_sha256']['train100']=={'questions.jsonl':'1'*64}
    comparison['cohorts']['train100']['consumed_exposure_count']=0
    write(study/'comparison.json',comparison);gate['comparison']['sha256']=file_sha(study/'comparison.json')
    with pytest.raises(ValueError,match='exposure'):
        worker.coverage_gate(root,gate)
    comparison['cohorts']['train100']['consumed_exposure_count']=1
    write(study/'comparison.json',comparison);gate['comparison']['sha256']=file_sha(study/'comparison.json')
    comparison['input_files_sha256']['runs/train100-candidate/study.json']='4'*64
    write(study/'comparison.json',comparison);gate['comparison']['sha256']=file_sha(study/'comparison.json')
    with pytest.raises(ValueError,match='archived.*comparison'):
        worker.coverage_gate(root,gate)
    comparison['input_files_sha256']['runs/train100-candidate/study.json']='3'*64
    write(study/'comparison.json',comparison);gate['comparison']['sha256']=file_sha(study/'comparison.json')
    (study/'INPUTS.json').write_text('{}')
    with pytest.raises(ValueError,match='INPUTS'):
        worker.coverage_gate(root,gate)


def test_readonly_mounts_resolve_links_and_bind_directories_only(tmp_path,monkeypatch):
    worker = load();directory = tmp_path/'directory';directory.mkdir()
    linked = tmp_path/'linked';linked.symlink_to(directory,target_is_directory=True)
    calls=[]
    monkeypatch.setattr(worker.subprocess,'run',lambda argv,**kwargs:calls.append((argv,kwargs)))
    result=worker.readonly_directories([linked,directory])
    assert result==[str(directory.resolve())]
    assert calls==[(['mount','--bind',str(directory),str(directory)],{'check':True}),
        (['mount','-o','remount,bind,ro',str(directory)],{'check':True})]
    file=tmp_path/'file';file.write_text('x')
    with pytest.raises(ValueError,match='directory'):
        worker.readonly_directories([file])


def test_namespace_gate_rejects_credentials_and_nonloopback_before_any_load(monkeypatch):
    worker=load()
    monkeypatch.setattr(worker.socket,'if_nameindex',lambda:[(1,'lo')])
    for name in ('HF_TOKEN','GH_TOKEN','OPENAI_API_KEY','HUGGING_FACE_HUB_TOKEN','AWS_SECRET_ACCESS_KEY'):
        monkeypatch.setenv(name,'fictional-secret')
        with pytest.raises(ValueError,match='credential'):
            worker.validate_namespace()
        monkeypatch.delenv(name)
    monkeypatch.setattr(worker.socket,'if_nameindex',lambda:[(1,'lo'),(2,'eth0')])
    with pytest.raises(ValueError,match='loopback'):
        worker.validate_namespace()


def fake_checked(tmp_path):
    study=tmp_path/'study';root=study/'train100-v1';root.mkdir(parents=True)
    return root,{'sources':{'baseline':study/'baseline','candidate':study/'candidate'},
        'split':study/'split','prepared':study/'prepared','runtime':study/'runtime',
        'weights':root/'models/gemma','owner':study/'baseline/docker/predict.py',
        'model_id':'fictional-model','snapshot':{'source':'unchanged'},'code_pins':{'worker.py':'pin'},
        'assets':{'assets_ready_sha256':'assets','model_owner_sha256':'owner','model_release_sha256':'release'},
        'gate':{'archive':{'revision':'verified-revision'}}}


def child_factory(root,checked,*,fail=None,launch_error=False,wrong_status=False):
    processes=[]
    class Child:
        def __init__(self,argv,**kwargs):
            self.argv=argv;self.pid=100+len(processes);self.code=None;self.terminated=False
            arm=Path(argv[argv.index('--out')+1]).name
            if launch_error and arm=='candidate':
                raise OSError('fictional second child launch failure')
            self.arm=arm;processes.append(self)
            assert argv[argv.index('--workers')+1]=='4'
            assert argv[argv.index('--prepared')+1]==str(checked['prepared'])
            assert argv[argv.index('--split')+1]==str(checked['split'])
            assert '--infer' in argv and '--coverage-only' not in argv
            qids=[f'q{i}' for i in range(100)]
            output=Path(argv[argv.index('--out')+1])
            output.mkdir(parents=True,exist_ok=True)
            (output/'records.jsonl').write_text(''.join(json.dumps({'id':qid,'status':'source_verified','prediction':{'type':'number','value':17}})+'\n' for qid in qids))
            (output/'submission.jsonl').write_text(''.join(json.dumps({'id':qid,'type':'number','value':17})+'\n' for qid in qids))
            (output/'calls.jsonl').write_text('')
            write(output/'study.json',{'status':'FAILED' if wrong_status else 'COMPLETE','mode':'infer',
                'question_count':100,'question_ids':qids,'cohort_complete':True,'inputs_unchanged':True,
                'source_kind':arm,'source_file_count':58 if arm=='baseline' else 60,
                'workers':4,'infrastructure_ids':[], 'protected_before':{'source':{},'split':{},'prepared':{}},
                'protected_after':{'source':{},'split':{},'prepared':{}},
                'files_sha256':{name:file_sha(output/name) for name in ('records.jsonl','calls.jsonl','submission.jsonl')}})
        def wait(self,timeout=None):
            self.code=7 if self.arm==fail else 0
            return self.code
        def poll(self): return self.code
        def terminate(self): self.terminated=True;self.code=-15
        def kill(self): self.code=-9
    return Child,processes


@pytest.mark.parametrize('failure',['arm_exit','arm_status','launch','input_drift','owner_cleanup'])
def test_failure_cleans_owned_service_and_never_claims_complete(tmp_path,monkeypatch,failure):
    worker=load();root,checked=fake_checked(tmp_path);events=[]
    Child,processes=child_factory(root,checked,fail='candidate' if failure=='arm_exit' else None,
        launch_error=failure=='launch',wrong_status=failure=='arm_status')
    monkeypatch.setattr(worker.subprocess,'Popen',Child)
    @contextmanager
    def resources(logs):
        events.append('opened')
        try:
            yield SimpleNamespace(check_model=lambda expected:{'id':'fictional-model','root':str(expected)}),1.25
        finally:
            events.append('cleaned')
            assert json.loads((root/'state.json').read_text())['phase']!='COMPLETE'
            if failure=='owner_cleanup':raise OSError('fictional cleanup failure')
    monkeypatch.setattr(worker,'validate',lambda root:checked)
    monkeypatch.setattr(worker,'protect_inputs',lambda root,checked:None)
    monkeypatch.setattr(worker,'initialize_gpu',lambda root:None)
    monkeypatch.setattr(worker,'enable_loopback',lambda root:None)
    monkeypatch.setattr(worker,'load_owner',lambda path:SimpleNamespace(model_resources=resources))
    monkeypatch.setattr(worker,'owned_model',lambda expected:{'pid':77,'start_ticks':'123','argv':['vllm']})
    monkeypatch.setattr(worker,'model_stopped',lambda process:True)
    monkeypatch.setattr(worker,'snapshot',lambda root,checked:{'changed':True} if failure=='input_drift' else checked['snapshot'])
    with pytest.raises((ValueError,OSError)):
        worker.run(root)
    assert events==['opened','cleaned']
    assert json.loads((root/'state.json').read_text())['phase']=='FAILED'
    assert all(process.poll() is not None for process in processes)
    assert not (root/'worker-exit.json').exists()


def test_complete_is_written_after_owner_cleanup_and_requires_actual_arm_exits(tmp_path,monkeypatch):
    worker=load();root,checked=fake_checked(tmp_path);events=[]
    Child,processes=child_factory(root,checked)
    monkeypatch.setattr(worker.subprocess,'Popen',Child)
    @contextmanager
    def resources(logs):
        try:yield SimpleNamespace(check_model=lambda expected:{'id':'fictional-model','root':str(expected)}),2.5
        finally:
            assert json.loads((root/'state.json').read_text())['phase']=='paired_inference'
            events.append('cleaned')
    monkeypatch.setattr(worker,'validate',lambda root:checked)
    monkeypatch.setattr(worker,'protect_inputs',lambda root,checked:None)
    monkeypatch.setattr(worker,'initialize_gpu',lambda root:None)
    monkeypatch.setattr(worker,'enable_loopback',lambda root:None)
    monkeypatch.setattr(worker,'load_owner',lambda path:SimpleNamespace(model_resources=resources))
    monkeypatch.setattr(worker,'owned_model',lambda expected:{'pid':77,'start_ticks':'123','argv':['vllm']})
    monkeypatch.setattr(worker,'model_stopped',lambda process:bool(events))
    monkeypatch.setattr(worker,'snapshot',lambda root,checked:checked['snapshot'])
    worker.run(root)
    state=json.loads((root/'state.json').read_text())
    assert state['phase']=='COMPLETE' and state['model_service_cleaned_up'] is True
    assert events==['cleaned']
    assert json.loads((root/'arm-exits.json').read_text())=={
        'baseline':{'pid':100,'returncode':0},'candidate':{'pid':101,'returncode':0}}
    launch=json.loads((root/'model-launch.json').read_text())
    assert launch['pid']==77 and launch['start_ticks']=='123' and launch['code_pins']=={'worker.py':'pin'}
    assert not (root/'worker-exit.json').exists()


@pytest.fixture
def preflight_fixture(tmp_path,monkeypatch):
    """Real pinned native validation over invented data; model files are sparse size fixtures."""
    import shutil
    worker=load();study=tmp_path/'study';root=study/'train100-v1';root.mkdir(parents=True)
    repo=next(p for p in HERE.parents if (p/'docker/predict.py').is_file())
    base=next(p/'research/goal096/frozen-v45' for p in HERE.parents if (p/'research/goal096/frozen-v45').is_dir())
    baseline=study/'baseline';freeze=json.loads((base/'research/v45-goal/source-freeze.json').read_text())
    for name in [n for n in freeze if n.startswith('src/')]+['research/v45-goal/source-freeze.json','research/v45-goal/candidate-config.json']:
        target=baseline/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(base/name,target)
    for name in ('predict.py','release.json'):
        target=baseline/'docker'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(repo/'docker'/name,target)
    builder_spec=importlib.util.spec_from_file_location('infer_worker_fixture_builder',HERE/'build_candidate.py')
    builder=importlib.util.module_from_spec(builder_spec);builder_spec.loader.exec_module(builder)
    builder.build(study/'source',baseline)
    for name,origin in [('runtime/native_arm.py',HERE/'native_arm.py'),
                        ('runtime/support/protocol.py',HERE/'support/protocol.py'),
                        ('runtime/support/run_study.py',HERE/'support/run_study.py'),
                        ('train100-v1/worker.py',HERE/'infer_worker.py'),
                        ('train100-v1/launcher.py',HERE/'launcher.py')]:
        target=study/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(origin,target)
    native=worker.module(study/'runtime/native_arm.py','inference_fixture_native')
    split,prepared=study/'split',study/'prepared';split.mkdir()
    questions=[dict(id=f'fictional_{i}',business_id=f'fictional_b{i%10}',question='Invented revenue total?',as_of_date='2038-02-04') for i in range(100)]
    (split/'questions.jsonl').write_text(''.join(json.dumps(q)+'\n' for q in questions))
    for i in range(69):(split/f'invented_{i}.csv').write_text('fictional\n17\n')
    for business in sorted({q['business_id'] for q in questions}):
        for name,value in [('db/'+business+'.duckdb','not a real DB'),('sem/'+business+'.sem.duckdb','not a real DB'),
                           ('db/'+business+'.meta.json',{'fingerprint':[8]}),
                           ('sem/'+business+'.semantic.json',{'version':36,'status':'ok'})]:
            target=prepared/name;target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(value if isinstance(value,str) else json.dumps(value))
    receipt={'returncode':0,'reference_content_copied':False,'prior_predictions_copied':False,
        'split_sha256':native.input_tree(split),'baseline_prepared_sha256':native.input_tree(prepared)}
    write(study/'receipt.json',receipt)
    inputs={'baseline_source':str(baseline),'candidate_freeze_sha256':worker.CANDIDATE_FREEZE_SHA,
        'datasets':{'train100':{'split':str(split),'prepared':str(prepared),'receipt':str(study/'receipt.json'),
            'receipt_sha256':file_sha(study/'receipt.json'),'questions':100,'businesses':10,'raw_files':70,'prepared_files':40}}}
    write(study/'INPUTS.json',inputs);write(study/'CODE.json',{'runtime/native_arm.py':worker.NATIVE_SHA})
    archive={'status':'VERIFIED_TERMINAL_SOURCE_ARCHIVE','revision':'fictional-independent-readback',
        'actual_worker_exit_recorded':True,'phase':'COMPLETE','model_calls':0,'code_pins_unchanged':True,
        'repo_private_independently_checked':True,'code_receipt_sha256':file_sha(study/'CODE.json'),
        'files_sha256':{'INPUTS.json':file_sha(study/'INPUTS.json'),'receipts/train100.json':file_sha(study/'receipt.json')},
        'source_file_counts':{'baseline':58,'candidate':60},'baseline_freeze_sha256':worker.FREEZE_SHA,
        'candidate_freeze_sha256':worker.CANDIDATE_FREEZE_SHA,'candidate_manifest_sha256':worker.CANDIDATE_SHA,
        'configuration_sha256':worker.CONFIG_SHA,'raw_sha256':{'train100':receipt['split_sha256']},
        'prepared_sha256':{'train100':receipt['baseline_prepared_sha256']}}
    compared={}
    for arm,source in [('baseline',baseline),('candidate',study/'source')]:
        snap=native.snapshot(source,split,prepared,study/'runtime/support')
        row={'status':'COMPLETE','mode':'coverage','inputs_unchanged':True,'protected_before':snap,
            'protected_after':snap,'question_ids':[q['id'] for q in questions]}
        name=f'coverage-v1/runs/train100-{arm}/study.json';write(study/name,row)
        archive['files_sha256'][name]=file_sha(study/name)
        compared[f'runs/train100-{arm}/study.json']=file_sha(study/name)
    write(study/'HF_RESUME_SOURCE_AUDIT.json',archive)
    comparison={'status':'PASS_SOURCE_ONLY_PAIRED_COVERAGE','model_calls':0,'network_calls':0,
        'coverage_code_pins_sha256':file_sha(study/'CODE.json'),'input_files_sha256':compared,
        'cohorts':{'train100':{'question_count':100,'consumed_exposure_count':1}},
        'resumed_audit':{'native_arm_sha256':worker.NATIVE_SHA,'baseline_freeze_sha256':worker.FREEZE_SHA,
            'candidate_source_freeze_sha256':worker.CANDIDATE_FREEZE_SHA,'candidate_manifest_sha256':worker.CANDIDATE_SHA,
            'configuration_sha256':worker.CONFIG_SHA}}
    write(study/'COVERAGE_COMPARISON.json',comparison)
    assets=tmp_path/'assets';assets.mkdir();(assets/'env').mkdir();(assets/'models/gemma').mkdir(parents=True)
    shutil.copyfile(repo/'docker/requirements.lock',assets/'requirements.lock')
    release=json.loads((repo/'docker/release.json').read_text())
    for name,entry in release['model_files'].items():
        with (assets/'models/gemma'/name).open('wb') as stream:stream.truncate(entry['bytes'])
    write(assets/'bootstrap-exit.json',{'returncode':0})
    write(assets/'assets-ready.json',{'model_revision':release['model_revision'],'files':release['model_files'],
        'release_archive_sha256':release['archive_sha256']})
    (root/'env').symlink_to(assets/'env',target_is_directory=True)
    (root/'models').symlink_to(assets/'models',target_is_directory=True)
    gate={kind:{'path':str(study/name),'sha256':file_sha(study/name)}
          for kind,name in [('source_audit','HF_RESUME_SOURCE_AUDIT.json'),('comparison','COVERAGE_COMPARISON.json')]}
    gate['model_assets_root']=str(assets);write(root/'INFER_INPUTS.json',gate)
    names=['train100-v1/worker.py','train100-v1/launcher.py','train100-v1/INFER_INPUTS.json',
           'runtime/native_arm.py','runtime/support/protocol.py','runtime/support/run_study.py']
    write(root/'CODE.json',{name:file_sha(study/name) for name in names})
    for name in ('HF_TOKEN','GH_TOKEN','GITHUB_TOKEN','HUGGING_FACE_HUB_TOKEN','OPENAI_API_KEY',
                 'AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN'):
        monkeypatch.delenv(name,raising=False)
    for name in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','FLASHINFER_NO_DOWNLOAD'):monkeypatch.setenv(name,'1')
    monkeypatch.setenv('TENSOR_PARALLEL_SIZE','1');monkeypatch.setenv('MODEL_REVISION',worker.MODEL_REVISION)
    monkeypatch.setenv('TOKENIZER_REVISION',worker.MODEL_REVISION);monkeypatch.setenv('MODEL_PATH',str(root/'models/gemma'))
    monkeypatch.setattr(worker.socket,'if_nameindex',lambda:[(1,'lo')])
    return worker,root


def test_real_preflight_admits_only_pinned_source60_and_original_shared_inputs(preflight_fixture,monkeypatch):
    worker,root=preflight_fixture
    def forbidden(*args,**kwargs):raise AssertionError('preflight must not mount, import GPU, load owner or launch children')
    for name in ('protect_inputs','enable_loopback','initialize_gpu','load_owner'):monkeypatch.setattr(worker,name,forbidden)
    monkeypatch.setattr(worker.subprocess,'Popen',forbidden)
    worker.run(root,preflight_only=True)
    receipt=json.loads((root/'preflight.json').read_text())
    assert receipt['status']=='VERIFIED' and receipt['questions']==100 and receipt['workers_per_arm']==4
    assert not (root/'state.json').exists() and not (root/'worker-finish.json').exists()
    (root.parent/'prepared/sem/fictional_b0.semantic.json').write_text('{"version":37,"status":"ok"}')
    with pytest.raises(ValueError,match='prepared'):
        worker.run(root,preflight_only=True)


def test_real_preflight_rejects_unpinned_runtime_before_import(preflight_fixture):
    worker,root=preflight_fixture
    (root.parent/'runtime/native_arm.py').write_text("raise AssertionError('untrusted code executed')\n")
    with pytest.raises(ValueError,match='code pin'):
        worker.run(root,preflight_only=True)


def test_complete_manifest_cannot_hide_a_missing_native_record(tmp_path,monkeypatch):
    worker=load();root,checked=fake_checked(tmp_path)
    Child,_=child_factory(root,checked)
    class MissingRecord(Child):
        def __init__(self,argv,**kwargs):
            super().__init__(argv,**kwargs)
            output=Path(argv[argv.index('--out')+1]);path=output/'records.jsonl'
            path.write_text('\n'.join(path.read_text().splitlines()[:-1])+'\n')
            manifest=json.loads((output/'study.json').read_text())
            manifest['files_sha256']['records.jsonl']=file_sha(path)
            write(output/'study.json',manifest)
    monkeypatch.setattr(worker.subprocess,'Popen',MissingRecord)
    with pytest.raises(ValueError,match='record.*100|100.*record'):
        worker.execute(root,checked)


def test_private_loopback_is_brought_up_and_verified_before_model_transport(tmp_path,monkeypatch):
    import struct
    worker=load();flags=8;operations=[]
    assert hasattr(worker,'enable_loopback'),'private loopback activation is not implemented'
    class ControlSocket:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def fileno(self):return 9
    def ioctl(fd,request,value):
        nonlocal flags
        assert fd==9 and value[:16]==b'lo'+b'\0'*14
        if request==0x8914:
            flags=struct.unpack_from('H',value,16)[0];operations.append('set')
        else:
            assert request==0x8913;operations.append('get')
        return struct.pack('16sH22x',b'lo',flags)
    monkeypatch.setattr(worker.socket,'socket',lambda family,kind:ControlSocket())
    monkeypatch.setattr(worker.fcntl,'ioctl',ioctl)
    worker.enable_loopback(tmp_path)
    assert flags==9 and operations==['get','set','get']
    assert json.loads((tmp_path/'offline-network.json').read_text())['loopback_up'] is True


def test_loopback_activation_failure_stops_before_owner_load(tmp_path,monkeypatch):
    worker=load();root,checked=fake_checked(tmp_path);events=[]
    assert hasattr(worker,'enable_loopback'),'private loopback activation is not implemented'
    monkeypatch.setattr(worker,'validate',lambda root:checked)
    monkeypatch.setattr(worker,'protect_inputs',lambda root,checked:None)
    def failed(root):raise OSError('fictional denied loopback activation')
    monkeypatch.setattr(worker,'enable_loopback',failed)
    monkeypatch.setattr(worker,'load_owner',lambda path:events.append('owner'))
    with pytest.raises(OSError,match='loopback'):
        worker.run(root)
    assert events==[] and json.loads((root/'state.json').read_text())['phase']=='FAILED'


def test_dynamic_module_execution_uses_verified_source_bytes_instead_of_cached_bytecode(tmp_path):
    import os
    import py_compile
    worker=load();source=tmp_path/'fictional.py';source.write_text('VALUE = 7\n')
    stamp=source.stat();py_compile.compile(str(source),doraise=True)
    source.write_text('VALUE = 9\n');os.utime(source,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
    assert worker.module(source,'fictional_verified_source').VALUE==9
