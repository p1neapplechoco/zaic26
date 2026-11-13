"""Fictional terminal bundles and labels only. No model, native or network calls."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile

import pytest

HERE=Path(__file__).parent
RUNS=HERE.parent


def encoded(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def sha(raw):return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def fixture(tmp_path,monkeypatch):
    path=HERE/'terminal.py';assert path.exists(),'offline closure helper is missing'
    spec=importlib.util.spec_from_file_location('fictional_terminal',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    qs=[dict(id=f'fictional-{i}',business_id=f'fictional-shop-{i%20}',question=f'Wholly fictional count {i}',as_of_date='2048-02-01') for i in range(160)]
    source={f'src/fictional_{i}.py':'a'*64 for i in range(60)};m.SOURCE_SHA=sha(encoded(source))
    cohort=dict(selected=160,selected_businesses=20,all_headers=3000,question_file_sha256='b'*64,
        rows=[dict(id=q['id'],business_id=q['business_id'],raw_row_sha256=sha(json.dumps(q).encode())) for q in qs])
    m.COHORT_SHA=sha(encoded(cohort))
    model={f:dict(bytes=1,sha256=sha(f.encode())) for f in ['chat_template.jinja','config.json','generation_config.json','processor_config.json','tokenizer.json','tokenizer_config.json','model.safetensors']}
    model_path=tmp_path/'model-proof.json';model_path.write_bytes(encoded(dict(status='PASS_MODEL7_PINS',files=model)));m.MODEL_SHA=sha(model_path.read_bytes())
    prepared={f'{family}/fictional-shop-{i}{suffix}':'d'*64 for i in range(30) for family,suffix in [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]}
    raw_inputs={'questions.jsonl':cohort['question_file_sha256'],'rulebook.md':'e'*64,'calendar.csv':'f'*64}
    raw_inputs.update({f'data/fictional-shop-{i%30}/Fictional{i}.csv':'a'*64 for i in range(158)})
    prep_path=tmp_path/'preparation.json';prep_path.write_bytes(encoded(dict(prepared_files=prepared,raw_inputs_sha256=raw_inputs,full_gate_sha256=m.FULL_SHA,source_freeze_sha256=m.SOURCE_SHA)));m.PREP_SHA=sha(prep_path.read_bytes())
    native='/fictional/native';split='/fictional/raw';model_root='/fictional/model';work='/fictional/work'
    protected={native+'/COHORT.json':m.COHORT_SHA,'/fictional/SOURCE_FREEZE.json':m.SOURCE_SHA,'/fictional/FULL_GATE.json':m.FULL_SHA,'/fictional/PREPARATION.json':m.PREP_SHA,'/fictional/MODEL_BEFORE_SERVICE.json':m.MODEL_SHA}
    protected.update({model_root+'/'+k:v['sha256'] for k,v in model.items() if k!='model.safetensors'})
    configs={};base=dict(n_samples=3,max_repairs=2,max_tokens=4096,temperature=.6,thinking=True,intent_checks=True,intent_source='deterministic',source_fact_checks=True,repair_context=True,repair_source_inspection=False)
    values={a:dict(base) for a in m.ARMS};values[m.ARMS[1]]['repair_source_inspection']=True;values[m.ARMS[2]]['thinking']=False
    blobs={'COHORT.json':encoded(cohort)}
    for arm,cfg in values.items():
        name='tools/configs/'+arm+'.json';blobs[name]=encoded(cfg);configs[arm]=native+'/'+name;protected[configs[arm]]=sha(blobs[name])
    for filename in ['driver.py','train_guard.py','json_spans.py']:
        blobs['tools/'+filename]=(RUNS/'dev160-source-repair-tools-v1'/filename).read_bytes();protected[native+'/tools/'+filename]=sha(blobs['tools/'+filename])
    binding=dict(status='BOUND_FROZEN_DEV160_PILOT',native_root=native,source_root='/fictional/candidate',source_map='/fictional/SOURCE_FREEZE.json',full_gate='/fictional/FULL_GATE.json',preparation='/fictional/PREPARATION.json',service='/fictional/SERVICE_READY.json',model_root=model_root,split=split,work=work,cohort=native+'/COHORT.json',configs=configs,protected_files=protected)
    blobs['BINDING.json']=encoded(binding);m.BINDING_SHA=sha(blobs['BINDING.json'])
    blobs['controller.py']=(RUNS/'dev160-source-repair-tools-v1/bound-v1/controller.py').read_bytes()
    root=dict(pid=77,pgid=77,start_ticks=123,argv=['python','-B',native+'/controller.py','inference'],binding_sha256=m.BINDING_SHA,controller_sha256=sha(blobs['controller.py']),reference_supplied=False,selected_per_arm=160,arms=3)
    blobs['ROOT_INFERENCE_LAUNCH.json']=encoded(root)
    blobs['ROOT_INFERENCE_POLL.json']=encoded(dict(status='ACTUAL_OWNED_INFERENCE_CONTROLLER_EXIT_ZERO',pid=77,start_ticks=123,returncode=0,root_launch_sha256=sha(blobs['ROOT_INFERENCE_LAUNCH.json'])))
    blobs['control/inference/COMPLETE.json']=encoded(dict(status='ACTUAL_ALL_THREE_CHILDREN_EXIT_ZERO',mode='inference',arms=list(m.ARMS)))
    fixed={**protected,native+'/BINDING.json':m.BINDING_SHA,split+'/questions.jsonl':cohort['question_file_sha256']}
    active={q['business_id'] for q in qs}
    selected_inputs={n:h for n,h in raw_inputs.items() if n in {'rulebook.md','calendar.csv'} or n.startswith('data/') and n.split('/')[1] in active}
    snapshot=dict(source=source,prepared_root=work,prepared=prepared,context_fingerprints={},fixed=fixed,source_inputs={split+'/'+n:h for n,h in selected_inputs.items()})
    stable=dict(served=dict(root=model_root),revision='fictional',tokenizer_revision='fictional',max_model_len=32768,process=dict(pid=88,start_ticks=456,max_num_seqs=48))
    for index,arm in enumerate(m.ARMS):
        prefix='out/inference/'+arm+'/';control='control/inference/'+arm+'/'
        blobs[prefix+'questions.jsonl']=b''.join(json.dumps(q).encode()+b'\n' for q in qs)
        identity=dict(format=2,questions=[digest(q) for q in qs],business_ids=sorted({q['business_id'] for q in qs}),source_files=sorted([[n,h] for n,h in selected_inputs.items()]),implementation=sorted([[n.removeprefix('src/'),h] for n,h in source.items()]),config=values[arm],model=dict(requested='fictional',endpoint='http://127.0.0.1:8000/v1',local_files=[[n,v['sha256']] for n,v in sorted(model.items())]),pilot=dict(arm=arm,binding_sha256=m.BINDING_SHA,cohort_sha256=m.COHORT_SHA,workers=32,infrastructure_retries=0,runtime=stable,protected_snapshot_sha256=digest(snapshot)))
        identity['run_id']=digest(identity);blobs[prefix+'records.run.json']=encoded(identity)
        rows=[];submissions=[]
        for i,q in enumerate(qs):
            pred=None if i==2 or index==2 else dict(type='number',answer=9 if (i==1 and index==0) or (i==3 and index==1) else 1)
            attempt=dict(prompt_tokens=None if i==0 else 5,completion_tokens=3,finish_reason='stop')
            row={**q,'run_id':identity['run_id'],'data_version':'8:38','question_hash':digest(q),'status':'all_failed' if pred is None else 'agree','prediction':pred,'samples':[dict(status='failed' if pred is None else 'answered',errors=[],attempts=[attempt])]}
            if index==1:row['source_inspection']=dict(spent=False,status='unused',eligible_failures=0,collection_attempts=0,attached_batches=0,token_counter_calls=0,added_tokens=0)
            rows.append(row);submissions.append({'id':q['id'],**(pred or {'type':'abstain'})})
        blobs[prefix+'records.jsonl']=b''.join(json.dumps(q).encode()+b'\n' for q in rows)
        blobs[prefix+'submission.jsonl']=b''.join(json.dumps(q).encode()+b'\n' for q in submissions)
        for name in ['frozen-before.json','frozen-after.json']:blobs[prefix+name]=encoded(snapshot)
        for name in ['runtime-before.json','runtime-after.json']:blobs[prefix+name]=encoded(dict(stable=stable))
        result=dict(status='COMPLETE_UNSCORED_DEV160',arm=arm,mode='inference',selected=160,completed=160,run_id=identity['run_id'],protected_unchanged=True,reference_supplied_to_pipeline=False,whole_question_infrastructure_retries=0,records_sha256=sha(blobs[prefix+'records.jsonl']),submission_sha256=sha(blobs[prefix+'submission.jsonl']),model_calls=160,wall_s=12)
        blobs[prefix+'RESULT.json']=encoded(result)
        launch=dict(arm=arm,mode='inference',pid=100+index,pgid=77,start_ticks=200+index,argv=['python','-B','-I',native+'/tools/driver.py','--binding',native+'/BINDING.json','--binding-sha256',m.BINDING_SHA,'--arm',arm,'--mode','inference'],binding_sha256=m.BINDING_SHA,driver_sha256=m.DRIVER_SHA,started_utc='2048-02-01T00:00:00+00:00')
        blobs[control+'LAUNCH.json']=encoded(launch);blobs[control+'stdout']=b'';blobs[control+'stderr']=b''
        blobs[control+'RESULT.json']=encoded({**launch,'returncode':0,'finished_utc':'2048-02-01T00:00:15+00:00','stdout_sha256':sha(b''),'stderr_sha256':sha(b''),'result_sha256':sha(blobs[prefix+'RESULT.json']),'status':'COMPLETE_UNSCORED_DEV160'})
    bundle=tmp_path/'terminals.tar.gz';receipt=tmp_path/'HF_UPLOAD_RECEIPT.json'
    def seal():
        with tarfile.open(bundle,'w:gz') as archive:
            for name,raw in blobs.items():
                info=tarfile.TarInfo(name);info.size=len(raw);archive.addfile(info,io.BytesIO(raw))
        receipt.write_bytes(encoded(dict(status='uploaded_and_download_verified',private=True,revision='f'*40,all_files_redownloaded_and_sha256_verified=True,files={bundle.name:dict(bytes=bundle.stat().st_size,sha256=sha(bundle.read_bytes()))})))
        return sha(receipt.read_bytes())
    ref=tmp_path/'fictional-reference.jsonl'
    ref.write_bytes(b''.join(json.dumps(dict(id=q['id'],type='number',answer=1)).encode()+b'\n' for q in qs)+b''.join(json.dumps(dict(id=f'opaque-{i}',type={'opaque':'not a scalar'},answer={'opaque':'do not decode'})).encode()+b'\n' for i in range(2840)))
    m.REFERENCE_SHA=sha(ref.read_bytes())
    return m,blobs,seal,bundle,receipt,prep_path,model_path,ref,tmp_path/'out'


def invoke(f):
    m,_,seal,bundle,receipt,prep,model,ref,out=f
    return m.run(bundle,receipt,seal(),prep,model,ref,out)


@pytest.mark.parametrize('bad',['missing_terminal','false_exit','changed_submission','runtime_change','checkpoint_not_verified'])
def test_incomplete_or_inconsistent_terminal_cannot_open_reference(fixture,monkeypatch,bad):
    m,blobs,*_=fixture;arm=m.ARMS[0];prefix='out/inference/'+arm+'/'
    if bad=='missing_terminal':del blobs[prefix+'records.jsonl']
    elif bad=='false_exit':
        key='control/inference/'+arm+'/RESULT.json';value=json.loads(blobs[key]);value['returncode']=False;blobs[key]=encoded(value)
    elif bad=='changed_submission':blobs[prefix+'submission.jsonl']=b'{}\n'
    elif bad=='runtime_change':blobs[prefix+'runtime-after.json']=encoded({'stable':{'foreign':'runtime'}})
    else:
        f=list(fixture);original=f[2];receipt=f[4]
        def unverified():
            original();value=json.loads(receipt.read_bytes());value['private']=False;receipt.write_bytes(encoded(value));return sha(receipt.read_bytes())
        f[2]=unverified;fixture=tuple(f)
    monkeypatch.setattr(m,'selected_references',lambda *a:(_ for _ in ()).throw(AssertionError('reference opened before closure')))
    with pytest.raises((ValueError,KeyError)):invoke(fixture)


def test_complete_fictional_bundle_scores_without_decoding_unselected_labels(fixture,monkeypatch):
    m,*_=fixture;original=m.json.loads
    def guarded(raw,*a,**kw):
        if isinstance(raw,(str,bytes)) and ('"id": "opaque-' in (raw.decode() if isinstance(raw,bytes) else raw)):
            raise AssertionError('unselected reference object decoded')
        return original(raw,*a,**kw)
    monkeypatch.setattr(m.json,'loads',guarded)
    result=invoke(fixture)
    assert result['arms'][m.ARMS[0]]['all']==dict(n=160,correct=158,wrong=1,abstain=1,PA=.98125)
    assert result['arms'][m.ARMS[0]]['telemetry']['known_prompt_tokens']==795
    assert result['arms'][m.ARMS[0]]['telemetry']['missing_prompt_usage']==1
    assert result['paired'][m.ARMS[0]+'__'+m.ARMS[1]]['transitions']['-1->1']==1
    assert result['paired'][m.ARMS[0]+'__'+m.ARMS[1]]['transitions']['1->-1']==1
    assert result['reference_selected_values_decoded']==160 and result['reference_unselected_values_decoded']==0


@pytest.mark.parametrize('change',['coherent_question','source_identity'])
def test_coherent_rebinding_cannot_replace_original_question_or_source(fixture,monkeypatch,change):
    m,blobs,*_=fixture
    for arm in m.ARMS if change=='coherent_question' else [m.ARMS[0]]:
        prefix='out/inference/'+arm+'/';key=prefix+'records.run.json';identity=json.loads(blobs[key])
        qs=[json.loads(line) for line in blobs[prefix+'questions.jsonl'].splitlines()]
        if change=='coherent_question':
            qs[0]['question']='A coherent but foreign fictional question'
            blobs[prefix+'questions.jsonl']=b''.join(json.dumps(q).encode()+b'\n' for q in qs)
            identity['questions']=[digest(q) for q in qs]
        else:identity['source_files'][0][1]='0'*64
        identity.pop('run_id');identity['run_id']=digest(identity);blobs[key]=encoded(identity)
        rows=[json.loads(line) for line in blobs[prefix+'records.jsonl'].splitlines()];expected={q['id']:q for q in qs}
        for row in rows:
            row.update(expected[row['id']]);row['question_hash']=digest(expected[row['id']]);row['run_id']=identity['run_id']
        blobs[prefix+'records.jsonl']=b''.join(json.dumps(row).encode()+b'\n' for row in rows)
        result=json.loads(blobs[prefix+'RESULT.json']);result.update(run_id=identity['run_id'],records_sha256=sha(blobs[prefix+'records.jsonl']));blobs[prefix+'RESULT.json']=encoded(result)
        child='control/inference/'+arm+'/RESULT.json';value=json.loads(blobs[child]);value['result_sha256']=sha(blobs[prefix+'RESULT.json']);blobs[child]=encoded(value)
    monkeypatch.setattr(m,'selected_references',lambda *a:(_ for _ in ()).throw(AssertionError('reference opened for substituted evidence')))
    with pytest.raises(ValueError):invoke(fixture)
