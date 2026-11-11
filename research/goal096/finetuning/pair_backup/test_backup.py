import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture(scope='module')
def core():
    path=Path(__file__).with_name('core.py')
    assert path.exists(),'pair backup core is missing'
    spec=importlib.util.spec_from_file_location('pair_backup_test_core',path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def world(core,tmp_path):
    root=tmp_path/'pair';root.mkdir()
    encode=lambda x:core.canonical(x)+b'\n'
    questions=[{'id':f'q{i}','business_id':'fictional_shop','question':f'fictional request {i}','as_of_date':'2051-08-31'} for i in range(94)]
    service={'pid':11,'pgid':11,'start_ticks':2,'argv':['server','--dtype','bfloat16']}
    launch={'pid':22,'pgid':22,'start_ticks':3,'argv':['paired'],'inputs_sha256':'unused','serving_controls_sha256':'unused'}
    meta={'question_ids':[q['id'] for q in questions]}
    inputs={'source_freeze_sha256':'source','config_sha256':'config'}
    control={'engine_process':service,'engine_common':{},'expected_base_root':'base-root','base_alias':'base','adapter':{'root':'/adapter'}}
    data={'questions.jsonl':b''.join(encode(q) for q in questions),'questions.meta.json':encode(meta),
          'evaluation-inputs.json':encode(inputs),'serving-controls.json':encode(control),'service-launch.json':encode(service)}
    launch.update(inputs_sha256=core.sha(data['evaluation-inputs.json']),serving_controls_sha256=core.sha(data['serving-controls.json']))
    data['paired-launch.json']=encode(launch)
    pins={'root':str(root),'snapshot_root':str(tmp_path/'snapshots'),'launch':launch,'service':service,'source_freeze_sha256':'source','config_sha256':'config',
        'evaluator_sha256':'evaluator','base_alias':'base','adapter_alias':'adapter',
        'files':{name:core.sha(value) for name,value in data.items()}}
    for name,value in data.items():(root/name).write_bytes(value)
    for arm in ['base','adapter']:
        folder=root/'paired-validation-v1'/arm;folder.mkdir(parents=True)
        common={'inputs_sha256':pins['files']['evaluation-inputs.json'],'source_freeze_sha256':'source','config_sha256':'config',
            'questions_sha256':pins['files']['questions.jsonl'],'question_ids':meta['question_ids'],'evaluator_sha256':'evaluator',
            'engine_common':{},'server_process':service}
        identity={'common':common,'common_id':core.sha(core.canonical(common)),'arm':arm,'model_alias':arm,
                  'serving_controls_sha256':pins['files']['serving-controls.json'],'inference_reference_blind':True}
        identity['run_id']=core.sha(core.canonical(identity))
        (folder/'records.run.json').write_bytes(encode(identity))
    return root,pins,questions


def row(core,question,run_id):
    return {**question,'run_id':run_id,'data_version':'8:36','question_hash':core.sha(core.canonical(question)),
        'status':'agree','prediction':{'type':'number','answer':7},'samples':[]}


def seal(core,root,questions,arm):
    folder=root/'paired-validation-v1'/arm
    manifest=json.loads((folder/'records.run.json').read_bytes())
    records=b''.join(core.canonical(row(core,q,manifest['run_id']))+b'\n' for q in questions)
    for name in ['records.jsonl','attempt-records.jsonl']:(folder/name).write_bytes(records)
    stamp={'run_id':manifest['run_id'],'n':94,'all_terminal_noninfra':True,'reference_contents_read':False,
        'records_sha256':core.sha(records),'journal_sha256':core.sha(records)}
    (folder/'INFERENCE_COMPLETE.json').write_bytes(core.canonical(stamp)+b'\n')


def test_pending_capture_never_opens_early_reference_files_and_trims_tail(core,world,monkeypatch):
    root,pins,questions=world
    folder=root/'paired-validation-v1/base';identity=json.loads((folder/'records.run.json').read_bytes())
    first=core.canonical(row(core,questions[0],identity['run_id']))+b'\n'
    (folder/'attempt-records.jsonl').write_bytes(first+b'{"torn":')
    (folder/'references.jsonl').write_bytes(b'do not open')
    original=core.bounded_read
    def guarded(path,*args,**kwargs):
        assert Path(path).name!='references.jsonl'
        return original(path,*args,**kwargs)
    monkeypatch.setattr(core,'bounded_read',guarded)
    payload,state=core.capture(root,pins)
    assert payload['paired-validation-v1/base/attempt-records.jsonl']==first
    assert not any(name.endswith('references.jsonl') for name in payload)
    assert state['completed']=={'base':1,'adapter':0} and not state['references_allowed']


def test_one_terminal_arm_does_not_release_references(core,world):
    root,pins,questions=world;seal(core,root,questions,'base')
    payload,state=core.capture(root,pins)
    assert not state['references_allowed'] and not state['both_inference_terminal']


def test_both_terminal_require_matching_request_controls_before_reference_capture(core,world):
    root,pins,questions=world
    for arm in ['base','adapter']:seal(core,root,questions,arm)
    pair=root/'paired-validation-v1'
    (pair/'initial-request-controls.json').write_bytes(b'{"matched":false}\n')
    (pair/'base/references.jsonl').write_bytes(b'poisoned reference is not parsed\n')
    payload,state=core.capture(root,pins)
    assert state['both_inference_terminal'] and not state['references_allowed']
    assert 'paired-validation-v1/base/references.jsonl' not in payload
    (pair/'initial-request-controls.json').write_bytes(b'{"matched":true}\n')
    payload,state=core.capture(root,pins)
    assert state['references_allowed'] and payload['paired-validation-v1/base/references.jsonl'].startswith(b'poisoned')


@pytest.mark.parametrize('fault',['foreign_run','changed_question','gold','bad_stamp'])
def test_foreign_or_incoherent_progress_is_rejected(core,world,fault):
    root,pins,questions=world;seal(core,root,questions,'base')
    folder=root/'paired-validation-v1/base'
    if fault=='bad_stamp':
        path=folder/'INFERENCE_COMPLETE.json';value=json.loads(path.read_bytes());value['journal_sha256']='0'*64
        path.write_bytes(core.canonical(value))
    else:
        path=folder/'attempt-records.jsonl';lines=path.read_bytes().splitlines();value=json.loads(lines[0])
        if fault=='foreign_run':value['run_id']='foreign'
        if fault=='changed_question':value['question']='changed'
        if fault=='gold':value['gold']={'type':'number','answer':7}
        lines[0]=core.canonical(value);path.write_bytes(b'\n'.join(lines)+b'\n')
    with pytest.raises(ValueError):core.capture(root,pins)


def test_symlink_or_oversize_regular_file_is_rejected(core,tmp_path):
    original=tmp_path/'real';original.write_bytes(b'abc')
    link=tmp_path/'link';link.symlink_to(original)
    with pytest.raises(ValueError):core.bounded_read(link)
    with pytest.raises(ValueError):core.bounded_read(original,maximum=2)


def test_two_snapshots_are_immutable_and_archive_verifies_before_extraction(core,world,monkeypatch):
    root,pins,_=world
    monkeypatch.setattr(core,'process_identity',lambda pin:{'state':'R','exited':False})
    receipt,data=core.snapshot(pins)
    again,other=core.snapshot(pins)
    assert receipt['snapshot_id']!=again['snapshot_id']
    assert Path(receipt['archive']).read_bytes()==data
    target=root.parent/'local-copy'
    result=core.verify_archive(Path(receipt['archive']),receipt,target,pins)
    assert result['status']=='progress_backup_verified' and result['completed']=={'base':0,'adapter':0}
    with pytest.raises(ValueError):core.verify_archive(Path(receipt['archive']),receipt,target,pins)
    bad=root.parent/'bad.tar.xz';bad.write_bytes(data+b'bad')
    with pytest.raises(ValueError):core.verify_archive(bad,receipt,root.parent/'must-not-exist',pins)
    assert not(root.parent/'must-not-exist').exists()


def finish(core,root,questions):
    for arm in ['base','adapter']:seal(core,root,questions,arm)
    pair=root/'paired-validation-v1';control={'matched':True}
    (pair/'initial-request-controls.json').write_bytes(core.canonical(control)+b'\n')
    metrics={}
    for arm in ['base','adapter']:
        folder=pair/arm;manifest=json.loads((folder/'records.run.json').read_bytes())
        for name in ['references.jsonl','submission.jsonl','evaluation.json']:(folder/name).write_bytes(b'{}\n')
        value={'run_id':manifest['run_id'],'common_id':manifest['common_id'],'n':94,'all_terminal_noninfra':True,
            'reference_first_opened_after_both_arms_terminal':True,'shared_context_cache_one_process':True,
            'initial_request_controls_sha256':core.sha((pair/'initial-request-controls.json').read_bytes()),
            'manifest_sha256':core.sha((folder/'records.run.json').read_bytes()),
            'input_manifest_sha256':manifest['common']['inputs_sha256'],
            'question_ids':[q['id'] for q in questions],'all':{'n':94,'correct':94,'wrong':0,'abstain':0,'PA':1},
            'files':{p.name:core.sha(p.read_bytes()) for p in folder.iterdir() if p.name!='records.run.json'}}
        (folder/'metrics.json').write_bytes(core.canonical(value)+b'\n');metrics[arm]=value
    report={'status':'both94_arms_independently_source_scored','pipeline_validation_denominator':94,
        'common_id':metrics['base']['common_id'],'actual_initial_request_controls':control,
        **{arm:metrics[arm]['all'] for arm in metrics},**{arm+'_run_id':metrics[arm]['run_id'] for arm in metrics}}
    (pair/'paired-evaluation.json').write_bytes(core.canonical(report)+b'\n')


def test_terminal_archive_includes_both_references_and_binds_metrics_manifest(core,world,monkeypatch):
    root,pins,questions=world;finish(core,root,questions)
    monkeypatch.setattr(core,'process_identity',lambda pin:{'state':'absent','exited':True})
    receipt,_=core.snapshot(pins)
    result=core.verify_archive(Path(receipt['archive']),receipt,root.parent/'terminal',pins)
    assert result['status']=='terminal_backup_verified' and result['completed']=={'base':94,'adapter':94}
    assert (root.parent/'terminal/paired-validation-v1/adapter/references.jsonl').exists()
    path=root/'paired-validation-v1/adapter/metrics.json'
    value=json.loads(path.read_bytes());value['manifest_sha256']='0'*64;path.write_bytes(core.canonical(value))
    with pytest.raises(ValueError,match='terminal_arm_metrics'):core.capture(root,pins)


@pytest.mark.parametrize('kind',['path','symlink'])
def test_archive_paths_and_links_are_refused_before_extract(core,world,monkeypatch,kind):
    from io import BytesIO
    import tarfile
    root,pins,_=world;monkeypatch.setattr(core,'process_identity',lambda pin:{'state':'R','exited':False})
    receipt,data=core.snapshot(pins);archive=root.parent/'malicious.tar.xz'
    with tarfile.open(fileobj=BytesIO(data),mode='r:xz') as source,tarfile.open(archive,'w:xz') as target:
        for member in source:target.addfile(member,source.extractfile(member))
        member=tarfile.TarInfo('../escape' if kind=='path' else 'prepare.log')
        member.size=0
        if kind=='symlink':member.type=tarfile.SYMTYPE;member.linkname='/etc/passwd'
        target.addfile(member,BytesIO(b''))
    receipt.update(bytes=archive.stat().st_size,sha256=core.sha(archive.read_bytes()))
    with pytest.raises(ValueError,match='archive_member_allowlist'):core.verify_archive(archive,receipt,root.parent/'no-extract',pins)
    assert not(root.parent/'no-extract').exists() and not(root.parent/'escape').exists()


@pytest.mark.parametrize('fault',[None,'oversize','foreign_origin'])
def test_mirror_verifies_real_archive_and_never_saves_raw_executor_output(core,world,monkeypatch,fault):
    import sys
    from types import SimpleNamespace
    root,pins,_=world
    monkeypatch.setattr(core,'process_identity',lambda pin:{'state':'R','exited':False})
    receipt,data=core.snapshot(pins)
    path=Path(__file__).with_name('watch.py')
    monkeypatch.setitem(sys.modules,'core',core)
    spec=importlib.util.spec_from_file_location('pair_watch_test',path)
    watch=importlib.util.module_from_spec(spec);spec.loader.exec_module(watch)
    vetted=watch.load_transport()
    receipt['component']='<marimo-download data-data=\'"./@file/'+str(receipt['bytes'])+'-snapshot.xz"\'></marimo-download>'
    if fault=='oversize':receipt['bytes']=core.MAX_ARCHIVE+1
    if fault=='foreign_origin':receipt['component']='<marimo-download data-data=\'"https://example.invalid/file"\'></marimo-download>'
    def bounded(command,timeout):
        if command[0]=='bash':return 'auth-not-to-log\nPAIRED94_BACKUP='+json.dumps(receipt)+'\n'
        destination=Path(command[command.index('--destination')+1]);destination.write_bytes(data);return ''
    transport=SimpleNamespace(EXECUTOR='/unused',DOWNLOADER=vetted.DOWNLOADER,POLICY=vetted.POLICY,
        POLICY_SHA=vetted.POLICY_SHA,bounded=bounded,sha=vetted.sha,load=vetted.load,write=vetted.write)
    evidence=root.parent/'mirrored';evidence.mkdir()
    args=SimpleNamespace(session=None,snapshot_script=Path('/unused'),evidence_root=evidence)
    monkeypatch.setenv('MARIMO_URL','https://example.invalid/')
    if fault:
        with pytest.raises((ValueError,RuntimeError)):watch.once(args,pins,transport)
        assert not list(evidence.iterdir())
    else:
        result=watch.once(args,pins,transport)
        assert result['status']=='progress_backup_verified'
        assert (Path(result['latest_checkpoint'])/'files/manifest.json').exists()
        assert all(b'auth-not-to-log' not in p.read_bytes() for p in evidence.rglob('*') if p.is_file())


def test_live_process_identity_rejects_reused_PID_and_changed_argv(core):
    import os
    folder=Path('/proc')/str(os.getpid())
    fields=(folder/'stat').read_text().rsplit(')',1)[1].split()
    pin={'pid':os.getpid(),'pgid':os.getpgid(0),'start_ticks':int(fields[19]),
         'argv':[x.decode() for x in (folder/'cmdline').read_bytes().split(b'\0') if x]}
    assert not core.process_identity(pin)['exited']
    with pytest.raises(ValueError,match='process_PID_reused'):core.process_identity({**pin,'start_ticks':pin['start_ticks']+1})
    with pytest.raises(ValueError,match='process_argv_changed'):core.process_identity({**pin,'argv':['foreign']})


def test_changed_prepared_input_is_rejected_by_external_pin(core,world):
    root,pins,_=world
    (root/'evaluation-inputs.json').write_bytes(b'{}\n')
    with pytest.raises(ValueError,match='fixed_pin:evaluation-inputs.json'):core.capture(root,pins)
