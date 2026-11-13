"""Synthetic native/compatibility receipts only; never invokes native, model or QA."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tarfile
import xml.etree.ElementTree as ET

import pytest

HERE=Path(__file__).parent

def api():
    path=HERE/'proofs.py';assert path.exists(),'V69 retained-proof checks are missing'
    spec=importlib.util.spec_from_file_location('v69_pilot_proof_controls',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,sort_keys=True,indent=2)+'\n');return path

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def test_missing_full_pin_refuses_before_any_proof_read(tmp_path):
    m=api()
    with pytest.raises(ValueError,match='full_sha256'):
        m.validate_full({'full_sha256':None,'full_gate':str(tmp_path/'absent.json')})

def test_old_native_gate_never_qualifies_as_v69(tmp_path):
    m=api();p=save(tmp_path/'out/FULL_GATE.json',dict(status='PASS_NATIVE_FULL_CPU_GATE',source_freeze_sha256='f64c6d83696be1566576b03e14b42a88282ad65ad7abad7fec0abcd320cddbc5',candidate_commit='c86e7f798f9efa9908b4ff3621127f2a521d67de',returncode=0,selected_cases=4497,passed=4484,skipped=13,deselected=1,failures=0,errors=0))
    with pytest.raises(ValueError):m.validate_full({'full_sha256':digest(p),'full_gate':str(p),'protected_files':{str(p):digest(p)}})

@pytest.fixture
def native(tmp_path):
    m=api();root=tmp_path/'fictional-native';root.mkdir()
    archive=HERE.parent/'v69-native-full-packet-v1/capsule.tar.gz'
    with tarfile.open(archive) as source:
        for member in source.getmembers():
            path=root/member.name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(source.extractfile(member).read())
    baseline=json.loads((root/'BASELINE_CASES.json').read_bytes());expected=json.loads((root/'EXPECTED_CASES.json').read_bytes())
    skip={tuple(v['id']):v['reason'] for v in baseline['skips']};tree=ET.Element('testsuite')
    for cls,name in expected['cases']:
        case=ET.SubElement(tree,'testcase',classname=cls,name=name)
        if (cls,name) in skip:ET.SubElement(case,'skipped',message=skip[(cls,name)])
    out=root/'out';out.mkdir();ET.ElementTree(tree).write(out/'full.xml');(out/'full.log').write_text('synthetic fixture only: 4508 passed, 13 skipped, 1 deselected\n')
    spec=json.loads((root/'GATE_INPUTS.json').read_bytes());fixtures=json.loads((root/'TEST_FIXTURE_RESTORE.json').read_bytes())
    for n in ['SOURCE_BEFORE.json','SOURCE_AFTER.json']:save(out/n,spec['capsule_files'])
    for n in ['FIXTURES_BEFORE.json','FIXTURES_AFTER.json']:save(out/n,{n:v['sha256'] for n,v in fixtures['files'].items()})
    counts=dict(selected_cases=4521,passed=4508,skipped=13,deselected=1,failures=0,errors=0)
    flags={k:True for k in ['source_before_after_unchanged','original_4010_case_ids_preserved','exact_13_skip_ids_and_reasons_preserved','original_tests_and_support_unchanged','exact_candidate_case_ids_preserved','test_fixtures_before_after_unchanged']}
    save(out/'launch.json',dict(pid=313,pgid=313,proc_start_ticks=456,supervisor=dict(pid=311,pgid=311,proc_start_ticks=455)))
    save(out/'result.json',dict(status='passed',returncode=0,pid=313,proc_start_ticks=456,**counts,**flags))
    save(root/'ROOT_LAUNCH.json',dict(pid=311,pgid=311,start_ticks=455,source60_sha256=m.SOURCE_SHA,archive_sha256=m.ARCHIVE_SHA,worker_sha256=m.WORKER_SHA))
    save(root/'ROOT_POLL.json',dict(status='ACTUAL_OWNED_NATIVE_FULL_EXIT_ZERO',pid=311,start_ticks=455,actual_returncode=0))
    full=dict(status='PASS_NATIVE_FULL_CPU_GATE',candidate_commit=m.COMMIT,source_freeze_sha256=m.SOURCE_SHA,returncode=0,native_duckdb_version='1.5.4',**counts,**flags,
        capsule_inventory_sha256=digest(root/'GATE_INPUTS.json'),worker_sha256=m.WORKER_SHA,new_skips_or_assertion_edits=0,
        baseline_cases_sha256=digest(root/'BASELINE_CASES.json'),expected_cases_sha256=digest(root/'EXPECTED_CASES.json'),test_fixture_restore_sha256=digest(root/'TEST_FIXTURE_RESTORE.json'),
        evidence={n:dict(path=str(out/n),sha256=digest(out/n)) for n in ['launch.json','result.json','full.log','full.xml','SOURCE_BEFORE.json','SOURCE_AFTER.json']})
    save(out/'FULL_GATE.json',full)
    b=dict(full_gate=str(out/'FULL_GATE.json'),full_sha256=digest(out/'FULL_GATE.json'),source_root=str(root/'candidate'),source_map=str(root/'SOURCE_FREEZE.json'),
        protected_files={str(p):digest(p) for p in root.rglob('*') if p.is_file() and not p.is_relative_to(root/'candidate')})
    return m,b,root,full

def test_synthetic_complete_native_evidence_reopens_source_cases_and_fixtures(native):
    m,b,_,_=native;assert len(m.validate_full(b))==60

@pytest.mark.parametrize('defect',['fixture','xml','owned_exit'])
def test_broken_retained_native_join_never_authorizes_qa(native,defect):
    m,b,root,full=native
    if defect=='fixture':(root/'out/FIXTURES_AFTER.json').unlink()
    elif defect=='xml':
        p=root/'out/full.xml';tree=ET.parse(p);tree.getroot().remove(tree.getroot()[0]);tree.write(p)
        full['evidence']['full.xml']['sha256']=digest(p);b['protected_files'][str(p)]=digest(p)
    else:
        p=root/'ROOT_POLL.json';value=json.loads(p.read_bytes());value['actual_returncode']=False;save(p,value);b['protected_files'][str(p)]=digest(p)
    save(root/'out/FULL_GATE.json',full);b['full_sha256']=digest(root/'out/FULL_GATE.json');b['protected_files'][b['full_gate']]=b['full_sha256']
    with pytest.raises(ValueError):m.validate_full(b)

def test_missing_compatibility_proof_refuses_before_qa(tmp_path):
    m=api()
    with pytest.raises(ValueError,match='compatibility'):m.validate_compatibility({}, {})

@pytest.fixture
def compatibility(tmp_path):
    m=api();records=[]
    bank=[dict(case_id='fictional-'+str(i),messages=[{'role':'user','content':'Wholly fictional request '+str(i)}],
        response_format={'type':'json_schema','json_schema':{'name':'fictional','schema':{'type':'object'}}},seed=i,max_tokens=4096,thinking=True,temperature=.6) for i in range(4)]
    for phase in m.PHASES:
        for i in range(4):
            reply=dict(content='{}',raw_content='{}',reasoning='fictional',finish_reason='length' if i==0 else 'stop',prompt_tokens=1,completion_tokens=3,reasoning_tokens=2,latency_s=.01,request_id='fictional')
            request={k:bank[i][k] for k in ['messages','response_format','seed','max_tokens','thinking','temperature']};request['thinking_token_budget']=2048
            request_sha=hashlib.sha256(json.dumps(request,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            records.append(dict(case_id='fictional-'+str(i),phase=phase,request_sha256=request_sha,reply=reply,error=None,schema_valid=i!=0,parse_error='fictional cutoff' if i==0 else None,raw_reply_sha256=m.digest(reply)))
    paths={}
    for name,value in [('records',records),('bank',bank),('worker',{'fictional':'immutable source surrogate'}),('launch',{'pid':123,'pgid':123,'start_ticks':456})]:paths[name]=save(tmp_path/(name+'.json'),value)
    receipt=dict(status=m.COMPAT_STATUS,source60_sha256=m.SOURCE_SHA,candidate_commit=m.COMMIT,client_sha256='a'*64,config_sha256=m.CONFIG_SHA,
        service_sha256='b'*64,model_manifest_sha256='c'*64,request_treatment=m.TREATMENT,case_count=4,phases=list(m.PHASES),attempted=16,completed=16,
        records_sha256=digest(paths['records']),bank_sha256=digest(paths['bank']),worker_sha256=digest(paths['worker']),cutoffs=4,errors=0,valid_schema=12,stopped=12,reasoning_present=16,
        service_process_unchanged=True,benchmark_question_values_decoded=0,reference_files_opened=0,quality_measured=False,tokenizer_budgets=[dict(input_tokens=1,max_model_len=32768,max_tokens=4096)]*4)
    paths['receipt']=save(tmp_path/'receipt.json',receipt)
    paths['poll']=save(tmp_path/'poll.json',dict(status=m.POLL_STATUS,pid=123,start_ticks=456,returncode=0,root_launch_sha256=digest(paths['launch'])))
    contract={}
    for name,path in paths.items():contract[name]=str(path);contract[name+'_sha256']=digest(path)
    b=dict(compatibility=contract,service='service.json',model_proof='model.json',protected_files={str(p):digest(p) for p in paths.values()})
    b['protected_files'].update({'service.json':'b'*64,'model.json':'c'*64})
    return m,b,paths,receipt

def test_complete_compatibility_keeps_cutoff_observations_without_claiming_quality(compatibility):
    m,b,_,_=compatibility
    result=m.validate_compatibility(b,{'src/agent/llm.py':'a'*64})
    assert result['completed']==16 and result['cutoffs']==4 and result['valid_schema']==12

def observations(compatibility,errors):
    m,b,paths,receipt=compatibility;records=json.loads(paths['records'].read_bytes())
    for i,row in enumerate(records):
        if errors:row.update(reply=None,error='fictional transport failure',schema_valid=False,parse_error=None,raw_reply_sha256=None)
        else:
            row['reply']['finish_reason']='stop' if i==0 else 'length';row.update(schema_valid=i==0,parse_error=None if i==0 else 'fictional cutoff',raw_reply_sha256=m.digest(row['reply']))
    save(paths['records'],records);receipt.update(records_sha256=digest(paths['records']),cutoffs=0 if errors else 15,errors=16 if errors else 0,valid_schema=0 if errors else 1,stopped=0 if errors else 1,reasoning_present=0 if errors else 16)
    save(paths['receipt'],receipt)
    for name,path in paths.items():b['compatibility'][name+'_sha256']=digest(path);b['protected_files'][str(path)]=digest(path)
    return m,b

def test_complete_all_error_observations_do_not_prove_wire_compatibility(compatibility):
    m,b=observations(compatibility,True)
    with pytest.raises(ValueError):m.validate_compatibility(b,{'src/agent/llm.py':'a'*64})

def test_one_valid_json_plus_cutoffs_remains_an_admissible_observation(compatibility):
    m,b=observations(compatibility,False)
    value=m.validate_compatibility(b,{'src/agent/llm.py':'a'*64})
    assert value['valid_schema']==1 and value['cutoffs']==15

@pytest.mark.parametrize('defect',['case','request'])
def test_repeated_rows_must_match_the_bound_effective_case_request(compatibility,defect):
    m,b,paths,receipt=compatibility;rows=json.loads(paths['records'].read_bytes())
    if defect=='case':
        for row in rows:row['case_id']='foreign-'+row['case_id']
    else:rows[0]['request_sha256']='0'*64
    save(paths['records'],rows);receipt['records_sha256']=digest(paths['records']);save(paths['receipt'],receipt)
    for name,path in paths.items():b['compatibility'][name+'_sha256']=digest(path);b['protected_files'][str(path)]=digest(path)
    with pytest.raises(ValueError):m.validate_compatibility(b,{'src/agent/llm.py':'a'*64})

@pytest.mark.parametrize('bad',['client','counter','poll','raw'])
def test_incomplete_or_foreign_compatibility_cannot_authorize_qa(compatibility,bad):
    m,b,paths,receipt=compatibility
    if bad=='client':receipt['client_sha256']='0'*64
    elif bad=='counter':receipt['cutoffs']=0
    elif bad=='poll':
        value=json.loads(paths['poll'].read_bytes());value['returncode']=False;save(paths['poll'],value)
    else:
        value=json.loads(paths['records'].read_bytes());value[0]['reply']['raw_content']='changed';save(paths['records'],value)
        receipt['records_sha256']=digest(paths['records'])
    save(paths['receipt'],receipt)
    for name,path in paths.items():b['compatibility'][name+'_sha256']=digest(path);b['protected_files'][str(path)]=digest(path)
    with pytest.raises(ValueError):m.validate_compatibility(b,{'src/agent/llm.py':'a'*64})
