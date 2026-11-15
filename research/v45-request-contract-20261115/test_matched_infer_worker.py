"""Matched-hint GPU admission and child contracts without model/GPU calls."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

HERE = Path(__file__).resolve().parent


def load(name,path):
    assert path.is_file(),'matched inference worker is not implemented'
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value)
    return value


def worker():
    return load('matched_inference_test',HERE/'matched_infer_worker.py')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False)+'\n')


original_tests=load('immutable_inference_fixtures',HERE/'test_infer_worker.py')


@pytest.fixture
def matched(tmp_path,monkeypatch):
    wrapper=worker()
    base,root=original_tests.preflight_fixture.__wrapped__(tmp_path,monkeypatch)
    study=root.parent
    shutil.copyfile(HERE/'infer_worker.py',root/'infer_worker.py')
    shutil.copyfile(HERE/'matched_infer_worker.py',root/'worker.py')
    for name in ('matched_arm.py','matched_hints.py'):
        shutil.copyfile(HERE/name,study/'runtime'/name)
    for name in ('matched_compare.py','trace_compare.py'):
        shutil.copyfile(HERE/name,study/name)
    audit=json.loads((study/'HF_RESUME_SOURCE_AUDIT.json').read_text())
    parent=deepcopy(audit)
    parent.update(repo_id='pineapplechoco/zaic26-molab-outputs',revision='a'*40,
        path_in_repo='experiments/v45-request-contract/2026-11-15/resume-coverage-v1/checkpoints/fictional.tar.gz',
        archive_sha256='b'*64,checkpoint_sha256='c'*64,
        questions_completed={f'{c}-{a}':n for c,n in [('train100',100),('public1000',1000)] for a in ('baseline','candidate')})
    native=base.module(study/'runtime/native_arm.py','matched_inference_fixture_native')
    hints=base.module(study/'runtime/matched_hints.py','matched_inference_fixture_hints')
    inputs=json.loads((study/'INPUTS.json').read_text());dataset=inputs['datasets']['train100']
    snapshots={arm:native.snapshot(study/('baseline' if arm=='baseline' else 'source'),
        Path(dataset['split']),Path(dataset['prepared']),study/'runtime/support') for arm in ('baseline','candidate')}
    artifact={'format':1,'parent':{k:parent[k] for k in ('repo_id','revision','path_in_repo','archive_sha256','checkpoint_sha256')},
        'verified_audit_sha256':'pending','sources':{arm:snap['source'] for arm,snap in snapshots.items()},'cohorts':{}}
    train_questions=[json.loads(line) for line in (Path(dataset['split'])/'questions.jsonl').read_text().splitlines()]
    for cohort,count in [('train100',100),('public1000',1000)]:
        questions=train_questions if cohort=='train100' else [dict(id=f'fictional_public_{i}',business_id='fictional_public',
            question='Invented ordinary source request?',as_of_date='2038-02-04') for i in range(count)]
        bound=snapshots['baseline']
        artifact['cohorts'][cohort]={'fixed':{arm:hints.fixed(snap['fixed'],arm) for arm,snap in snapshots.items()},
            'split':bound['split'],'prepared':bound['prepared'],'questions_sha256':bound['split']['questions.jsonl'],
            'question_ids':[q['id'] for q in questions],'business_ids':sorted({q['business_id'] for q in questions}),
            'parent_files_sha256':{arm:{name:'d'*64 for name in ('study.json','coverage.jsonl')} for arm in ('baseline','candidate')},
            'rows':[{'question_metadata':q,'candidate_hints':[]} for q in questions]}
        for arm in ('baseline','candidate'):
            for name,pin in artifact['cohorts'][cohort]['parent_files_sha256'][arm].items():
                parent['files_sha256'][f'coverage-v1/runs/{cohort}-{arm}/{name}']=pin
    write(study/'context/VERIFIED_PARENT_AUDIT.json',parent)
    artifact['verified_audit_sha256']=sha(study/'context/VERIFIED_PARENT_AUDIT.json')
    write(study/'context/MATCHED_HINTS.json',artifact)
    source_names=['runtime/native_arm.py','runtime/support/protocol.py','runtime/support/run_study.py',
        'runtime/matched_arm.py','runtime/matched_hints.py','context/MATCHED_HINTS.json',
        'context/VERIFIED_PARENT_AUDIT.json','matched_compare.py','trace_compare.py']
    source_pins={name:sha(study/name) for name in source_names}
    write(study/'CODE.json',source_pins)
    comparison=json.loads((study/'COVERAGE_COMPARISON.json').read_text())
    comparison['coverage_code_pins_sha256']=sha(study/'CODE.json')
    audit['code_receipt_sha256']=sha(study/'CODE.json')
    audit['path_in_repo']='experiments/v45-request-contract/2026-11-15/matched-coverage-v1/checkpoints/fictional.tar.gz'
    audit['matched_context']={'hint_sha256':source_pins['context/MATCHED_HINTS.json'],
        'parent_audit_sha256':source_pins['context/VERIFIED_PARENT_AUDIT.json'],
        'parent_archive_sha256':parent['archive_sha256'],'matched_hints_sha256':source_pins['runtime/matched_hints.py'],
        'original_verifier_sha256':'041b125f8c0d939ac53edd3310fdacb1f20eeddd3d3422aa8e4e996d5a3c498c'}
    audit['files_sha256'].update(source_pins)
    for arm in ('baseline','candidate'):
        name=f'coverage-v1/runs/train100-{arm}/study.json'
        row=json.loads((study/name).read_text())
        for snapshot in ('protected_before','protected_after'):
            row[snapshot]['fixed'].update({str(study/n):source_pins[n] for n in
                ('runtime/matched_arm.py','runtime/matched_hints.py','context/MATCHED_HINTS.json')})
        write(study/name,row)
        audit['files_sha256'][name]=sha(study/name)
        comparison['input_files_sha256'][f'runs/train100-{arm}/study.json']=sha(study/name)
    comparison['matched_input_control']={'matched_hints_sha256':source_pins['context/MATCHED_HINTS.json'],
        'verified_parent_audit_sha256':source_pins['context/VERIFIED_PARENT_AUDIT.json'],
        'parent_baseline_reproduction_counts':{'train100':100,'public1000':1000},
        'matched_arm_sha256':source_pins['runtime/matched_arm.py'],
        'matched_hints_code_sha256':source_pins['runtime/matched_hints.py'],
        'trace_helper_sha256':source_pins['trace_compare.py'],'code_receipt_sha256':sha(study/'CODE.json'),
        'matched_comparator_sha256':source_pins['matched_compare.py']}
    write(study/'HF_RESUME_SOURCE_AUDIT.json',audit);write(study/'COVERAGE_COMPARISON.json',comparison)
    gate=json.loads((root/'INFER_INPUTS.json').read_text())
    for name in ('source_audit','comparison'):gate[name]['sha256']=sha(Path(gate[name]['path']))
    write(root/'INFER_INPUTS.json',gate)
    infer_pins={name:sha(study/name) for name in [*source_names,'train100-v1/worker.py','train100-v1/infer_worker.py',
        'train100-v1/launcher.py','train100-v1/INFER_INPUTS.json']}
    write(root/'CODE.json',infer_pins)
    return wrapper,root


def test_matched_preflight_binds_real_hints_and_all_prior_source_and_model_gates(matched):
    wrapper,root=matched;engine=wrapper.configured(root)
    checked=engine.validate(root)
    assert checked['matched_control']['parent_baseline_reproduction_counts']=={'train100':100,'public1000':1000}
    assert len(checked['question_ids'])==100 and checked['assets']['requirements_sha256']==engine.LOCK_SHA
    for arm in ('baseline','candidate'):
        fixed=checked['snapshot']['arms'][arm]['fixed']
        assert fixed[str(root.parent/'context/MATCHED_HINTS.json')]==checked['matched_control']['matched_hints_sha256']


@pytest.mark.parametrize('target',['archive_hints','archive_epoch','parent_receipt','harness','reproduction','source_code','unexercised'])
def test_matched_gate_rejects_context_mismatch_before_owner_load(matched,target):
    wrapper,root=matched;study=root.parent
    if target.startswith('archive'):
        path=study/'HF_RESUME_SOURCE_AUDIT.json';row=json.loads(path.read_text())
        if target=='archive_epoch':row['path_in_repo']='experiments/v45-request-contract/2026-11-15/resume-coverage-v1/checkpoints/fictional.tar.gz'
        else:row['matched_context']['hint_sha256']='f'*64
        write(path,row)
    elif target=='source_code':
        (study/'runtime/matched_arm.py').write_text("raise RuntimeError('must not load')\n")
    else:
        path=study/'COVERAGE_COMPARISON.json';row=json.loads(path.read_text())
        if target=='unexercised':row['cohorts']['train100']['consumed_exposure_count']=0
        else:
            key={'parent_receipt':'verified_parent_audit_sha256','harness':'matched_arm_sha256','reproduction':'parent_baseline_reproduction_counts'}[target]
            row['matched_input_control'][key]={'train100':99,'public1000':1000} if target=='reproduction' else 'f'*64
        write(path,row)
    gate=json.loads((root/'INFER_INPUTS.json').read_text())
    for name in ('source_audit','comparison'):gate[name]['sha256']=sha(Path(gate[name]['path']))
    write(root/'INFER_INPUTS.json',gate)
    pins=json.loads((root/'CODE.json').read_text());pins['train100-v1/INFER_INPUTS.json']=sha(root/'INFER_INPUTS.json')
    write(root/'CODE.json',pins)
    with pytest.raises(ValueError):wrapper.configured(root).validate(root)


def test_matched_worker_retains_cleanup_on_arm_failure_and_uses_controlled_children(matched,monkeypatch):
    wrapper,root=matched;engine=wrapper.configured(root);checked=engine.validate(root)
    from contextlib import contextmanager
    from types import SimpleNamespace
    events=[];commands=[]
    @contextmanager
    def resources(logs):
        try:yield SimpleNamespace(check_model=lambda expected:{'id':'fake','root':str(expected)}),1
        finally:events.append('cleaned')
    monkeypatch.setattr(engine,'validate',lambda root:checked)
    for name in ('protect_inputs','enable_loopback','initialize_gpu'):monkeypatch.setattr(engine,name,lambda *args:None)
    monkeypatch.setattr(engine,'load_owner',lambda path:SimpleNamespace(model_resources=resources))
    monkeypatch.setattr(engine,'owned_model',lambda path:{'pid':88,'start_ticks':'123','argv':[]})
    monkeypatch.setattr(engine,'model_stopped',lambda row:bool(events))
    class Child:
        pid=999
        def __init__(self,argv,**kwargs):commands.append(argv)
        def wait(self,timeout=None):return 7
        def poll(self):return 7
    monkeypatch.setattr(engine.subprocess,'Popen',Child)
    with pytest.raises(ValueError,match='exits failed'):engine.run(root)
    assert events==['cleaned'] and json.loads((root/'state.json').read_text())['phase']=='FAILED'
    assert len(commands)==2
    for argv in commands:
        assert str(root.parent/'runtime/matched_arm.py') in argv
        assert argv[argv.index('--hints')+1]==str(root.parent/'context/MATCHED_HINTS.json')
        assert argv[argv.index('--hints-sha256')+1]==checked['matched_control']['matched_hints_sha256']
        assert argv[argv.index('--cohort')+1]=='train100' and argv[argv.index('--workers')+1]=='4'


def test_matched_context_directory_is_readonly_and_original_worker_bytes_are_required(matched,monkeypatch):
    wrapper,root=matched;engine=wrapper.configured(root);checked=engine.validate(root);mounted=[]
    monkeypatch.setattr(engine,'readonly_directories',lambda paths:mounted.extend(map(str,paths)) or list(map(str,paths)))
    engine.protect_inputs(root,checked)
    assert str(root.parent/'context') in mounted
    (root/'infer_worker.py').write_text('raise AssertionError("untrusted")\n')
    with pytest.raises(ValueError,match='original.*worker'):wrapper.configured(root)


def test_matched_worker_module_is_available():
    assert callable(worker().configured)


@pytest.mark.parametrize('alter_control',[False,True])
def test_complete_requires_both_controlled_arm_snapshots_and_finished_owner_cleanup(matched,monkeypatch,alter_control):
    from contextlib import contextmanager
    from types import SimpleNamespace
    wrapper,root=matched;engine=wrapper.configured(root);checked=engine.validate(root);events=[]
    @contextmanager
    def resources(logs):
        try:yield SimpleNamespace(check_model=lambda expected:{'id':'fake','root':str(expected)}),1
        finally:
            assert json.loads((root/'state.json').read_text())['phase']=='paired_inference'
            events.append('cleaned')
    monkeypatch.setattr(engine,'validate',lambda root:checked)
    for name in ('protect_inputs','enable_loopback','initialize_gpu'):monkeypatch.setattr(engine,name,lambda *args:None)
    monkeypatch.setattr(engine,'load_owner',lambda path:SimpleNamespace(model_resources=resources))
    monkeypatch.setattr(engine,'owned_model',lambda path:{'pid':88,'start_ticks':'123','argv':[]})
    monkeypatch.setattr(engine,'model_stopped',lambda row:bool(events))
    class Child:
        pid=999
        def __init__(self,argv,**kwargs):
            output=Path(argv[argv.index('--out')+1]);output.mkdir(parents=True)
            ids=checked['question_ids'];arm=output.name;snap=deepcopy(checked['snapshot']['arms'][arm])
            if alter_control:snap['fixed'].pop(str(root.parent/'context/MATCHED_HINTS.json'))
            (output/'records.jsonl').write_text(''.join(json.dumps({'id':qid,'status':'source_verified','prediction':{'type':'number','value':17}})+'\n' for qid in ids))
            (output/'submission.jsonl').write_text(''.join(json.dumps({'id':qid,'type':'number','value':17})+'\n' for qid in ids))
            (output/'calls.jsonl').write_text('')
            write(output/'study.json',{'status':'COMPLETE','mode':'infer','question_count':100,'question_ids':ids,
                'cohort_complete':True,'inputs_unchanged':True,'workers':4,'infrastructure_ids':[],
                'source_kind':arm,'source_file_count':58 if arm=='baseline' else 60,
                'protected_before':snap,'protected_after':deepcopy(snap),
                'files_sha256':{name:sha(output/name) for name in ('records.jsonl','calls.jsonl','submission.jsonl')}})
        def wait(self,timeout=None):return 0
        def poll(self):return 0
    monkeypatch.setattr(engine.subprocess,'Popen',Child)
    if alter_control:
        with pytest.raises(ValueError,match='matched inference input snapshot'):engine.run(root)
    else:engine.run(root)
    state=json.loads((root/'state.json').read_text())
    assert events==['cleaned'] and state['model_service_cleaned_up'] is True
    assert state['phase']==('FAILED' if alter_control else 'COMPLETE')
    assert not (root/'worker-exit.json').exists()
