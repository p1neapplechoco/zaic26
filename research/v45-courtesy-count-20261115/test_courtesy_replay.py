"""Fictional conditional replay boundaries; no production imports or model calls."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'v45-request-contract-20261115'


def module(path,name):
    assert path.is_file(),'conditional courtesy replay is not implemented'
    spec=importlib.util.spec_from_file_location(name,path);value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value);return value


def helpers():
    implementation=module(HERE/'courtesy_replay.py','courtesy_replay_test')
    replay=module(OLD/'replay_arm.py','courtesy_recorded_client_test')
    trace=module(OLD/'trace_compare.py','courtesy_trace_test')
    policy=module(OLD/'replay_trace_policy.py','courtesy_policy_test')
    original=replay.canonical
    replay.canonical=lambda value:original(policy.normalize(json.loads(original(trace.normalize_native_result(value)))))
    return implementation,replay


def call(qid,content='fictional reply'):
    return {'question_id':qid,'mode':'base','call_error':None,'protocol_errors':[],
        'request':{'messages':[{'role':'user','content':'fictional request '+qid}],
                   'kwargs':{'seed':17,'temperature':0.6,'response_format':{'type':'json_object'}}},
        'reply':{'content':content}}


def data():
    questions=[{'id':qid,'business_id':'fictional_shop','question':'fictional '+qid,'as_of_date':'2038-07-12'} for qid in ('unchanged','proved','zero')]
    records={q['id']:{**q,'prediction':{'type':'number','answer':7},'status':'agree','samples':[],
        'intent':{},'latency_s':1,'data_version':'8:36','question_hash':'fictional-hash','run_id':'old-run'} for q in questions}
    direct={**questions[1],'prediction':{'type':'number','answer':2},'status':'source_plan','samples':[],
        'intent':{},'entities':[],'source_plan':{'plan':{'type':'number','measure':'debt_left','by':'customer','pick':{'output':'count'},
            'period':{'kind':'until','date':'2038-07-12'},'where':[]},'answer':{'type':'number','answer':2},'sql':[]},'latency_s':2}
    exposed={'proved':{'native_result':direct}}
    calls=[call('unchanged'),call('proved','unused first'),call('proved','unused second')]
    return questions,records,exposed,calls


class Pipe:
    def __init__(self,records,exposed):self.llm=object();self.records=records;self.exposed=exposed;self.events=[]
    def solve(self,q,cfg,*args):
        self.events.append(q['id'])
        if q['id']=='proved':return deepcopy(self.exposed[q['id']]['native_result'])
        if q['id']=='unchanged':
            request=call(q['id'])['request'];self.llm.chat(request['messages'],**request['kwargs'])
        result=deepcopy(self.records[q['id']])
        for key in ('run_id','data_version','question_hash'):result.pop(key)
        result['latency_s']=99
        return result


def execute(implementation,replay,pipe,questions,records,exposed,calls):
    return implementation.replay_questions(replay,pipe,SimpleNamespace(n_samples=3,temperature=0.6),questions,
        records,calls,exposed,lambda record:'fictional-hash',lambda record:False)


def test_filtered_replay_consumes_all_unexposed_calls_and_discloses_unused_exposed_calls():
    implementation,replay=helpers();questions,records,exposed,calls=data();pipe=Pipe(records,exposed);original=pipe.llm
    result,account=execute(implementation,replay,pipe,questions,records,exposed,calls)
    assert [r['id'] for r in result]==[q['id'] for q in questions] and pipe.llm is original
    assert account=={'recorded_calls':3,'consumed_calls':1,'unused_exposed_calls':2,'unchanged_records_matched':2,
        'exposed_direct_records':1,'new_responses':0,'unused_calls_by_question':{'proved':2}}
    assert result[1]['status']=='source_plan' and result[1]['prediction']=={'type':'number','answer':2}


@pytest.mark.parametrize('damage',['request','extra','unconsumed','record','answer','direct_model_call'])
def test_any_new_request_record_drift_or_unconsumed_filtered_call_fails_and_restores_llm(damage):
    implementation,replay=helpers();questions,records,exposed,calls=data();pipe=Pipe(records,exposed);original=pipe.llm
    if damage=='request':calls[0]['request']['kwargs']['seed']=18
    elif damage=='extra':calls=[c for c in calls if c['question_id']!='unchanged']
    elif damage=='unconsumed':calls.insert(1,call('unchanged'))
    elif damage=='record':records['unchanged']['intent']={'changed':True}
    elif damage=='answer':
        actual=deepcopy(exposed);actual['proved']['native_result']['prediction']['answer']=3;pipe.exposed=actual
    else:
        old=pipe.solve
        def solve(q,*args):
            if q['id']=='proved':pipe.llm.chat([],seed=1)
            return old(q,*args)
        pipe.solve=solve
    if damage=='record':
        actual=deepcopy(records);actual['unchanged']['intent']={};pipe.records=actual
    with pytest.raises((ValueError,replay.ReplayMismatch)):
        execute(implementation,replay,pipe,questions,records,exposed,calls)
    assert pipe.llm is original


@pytest.mark.parametrize('method',['chat','context_budget','check_model'])
def test_deny_client_never_returns_or_fabricates_a_response(method):
    implementation,replay=helpers();client=implementation.DenyClient(replay,['proved'])
    with client.question('proved'):
        with pytest.raises(replay.ReplayMismatch):getattr(client,method)([])
    client.assert_consumed();assert client.consumed==0


def test_all_archived_calls_are_validated_even_when_unused():
    implementation,replay=helpers();questions,records,exposed,calls=data();calls[1]['call_error']='fictional error'
    with pytest.raises(ValueError):execute(implementation,replay,Pipe(records,exposed),questions,records,exposed,calls)


def test_canonical_record_allows_existing_row_bags_and_keeps_other_values_exact():
    implementation,replay=helpers();questions,records,exposed,calls=data();record=deepcopy(records['unchanged'])
    record['samples']=[{'answer':{'type':'number','answer':7},'sql':[{'sql':'SELECT DISTINCT name FROM fictional_lines','params':[], 'rows':[['B'],['A'],['A']]}]}]
    other=deepcopy(record);other['samples'][0]['sql'][0]['rows'].reverse();other['latency_s']=200
    assert implementation.canonical_record(replay,record)==implementation.canonical_record(replay,other)
    for key in ('prediction','sample_answer','params','duplicate'):
        changed=deepcopy(other)
        if key=='prediction':changed['prediction']['answer']=8
        elif key=='sample_answer':changed['samples'][0]['answer']['answer']=8
        elif key=='params':changed['samples'][0]['sql'][0]['params']=[1]
        else:changed['samples'][0]['sql'][0]['rows'].pop()
        assert implementation.canonical_record(replay,record)!=implementation.canonical_record(replay,changed)


@pytest.mark.parametrize('damage',['foreign','duplicate','count','case','question','proof'])
def test_exposure_partition_is_only_from_complete_verified_comparison_and_approved_rows(damage):
    implementation,replay=helpers();questions,_,_,_=data()
    baseline=[{'id':q['id'],'question_metadata':q,'new_proof_names':[]} for q in questions]
    candidate=deepcopy(baseline);candidate[1]['new_proof_names']=['courtesy.debt_count']
    cohort={'question_count':3,'unchanged_without_new_proof':2,'new_proof_count':1,'consumed_exposure_count':1,
        'consumed_exposure_ids':['proved'],'cases':[{'id':'proved','business_id':'fictional_shop',
        'new_proof_names':['courtesy.debt_count'],'exposure':'changed_direct_source_result',
        'baseline_outcome':'planner_request','candidate_outcome':'source_plan'}]}
    comparison={'cohorts':{'train100':cohort}};seen=[]
    if damage=='foreign':cohort['consumed_exposure_ids']=['foreign']
    elif damage=='duplicate':cohort['consumed_exposure_ids']=['proved','proved']
    elif damage=='count':cohort['consumed_exposure_count']=2
    elif damage=='case':cohort['cases'][0]['exposure']='invented'
    elif damage=='question':candidate[1]['question_metadata']={**questions[1],'as_of_date':'2038-08-13'}
    else:candidate[1]['new_proof_names']=[]
    with pytest.raises(ValueError):implementation.exposure_partition(comparison,baseline,candidate,questions,{},lambda *args:seen.append(args),None)


def test_successful_exposure_partition_runs_existing_approved_proof_validator():
    implementation,replay=helpers();questions,_,_,_=data();a=[{'id':q['id'],'question_metadata':q,'new_proof_names':[]} for q in questions];b=deepcopy(a);b[1]['new_proof_names']=['courtesy.debt_count']
    c={'question_count':3,'unchanged_without_new_proof':2,'new_proof_count':1,'consumed_exposure_count':1,'consumed_exposure_ids':['proved'],
       'cases':[{'id':'proved','business_id':'fictional_shop','new_proof_names':['courtesy.debt_count'],'exposure':'changed_direct_source_result','baseline_outcome':'planner_request','candidate_outcome':'source_plan'}]};seen=[]
    assert implementation.exposure_partition({'cohorts':{'train100':c}},a,b,questions,{},lambda *args:seen.append(args),None)=={'proved':b[1]}
    assert len(seen)==1 and seen[0][:2]==(a[1],b[1])


@pytest.fixture
def parent_audit(tmp_path):
    implementation,replay=helpers();run=tmp_path/'old_run';run.mkdir();parent=tmp_path/'parent';parent.mkdir()
    (parent/'CODE.json').write_text('{}\n');(parent/'INPUTS.json').write_text('{}\n')
    digest=lambda value:hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
    questions=[{'id':'fictional_'+str(i),'business_id':'fictional_shop','question':'fictional request '+str(i),'as_of_date':'2038-07-12'} for i in range(100)]
    origin={'source':{'fictional.py':'a'*64},'split':{'questions.jsonl':'b'*64},'prepared':{'fictional.duckdb':'c'*64},'fixed':{'/fictional/native_arm.py':'d'*64}}
    metadata={'cache_version':8,'semantic_version':36,'businesses':{}}
    records=[{**q,'prediction':{'type':'number','answer':7},'status':'agree','samples':[],'run_id':'e'*64,'latency_s':1} for q in questions]
    calls=[call(q['id']) for q in questions for _ in range(2)]+[call(q['id']) for q in questions[:14]]
    def rows(name,values):
        (run/name).write_text(''.join(json.dumps(v)+'\n' for v in values))
    rows('records.jsonl',records);rows('calls.jsonl',calls);rows('submission.jsonl',[{'id':q['id'],'type':'number','answer':7} for q in questions])
    raw={r['id']:hashlib.sha256(line).hexdigest() for r,line in zip(records,(run/'records.jsonl').read_bytes().splitlines())}
    manifest={'status':'COMPLETE','mode':'infer','run_id':'e'*64,'inputs_unchanged':True,'cohort_complete':True,'infrastructure_ids':[],
        'reference_blind':True,'preparation_performed':False,'question_ids':[q['id'] for q in questions],'question_count':100,'business_ids':['fictional_shop'],
        'source_kind':'baseline','source_file_count':58,'source_freeze_sha256':'freeze','config_sha256':'config','example_pool_sha256':'pool','example_pool_rows':238,
        'prepared_metadata':metadata,'questions_sha256':'b'*64,'source_root':'/fictional/source','protected_before':origin,'protected_after':origin,
        'files_sha256':{name:implementation.sha(run/name) for name in ('records.jsonl','calls.jsonl','submission.jsonl')},'raw_record_sha256_by_id':raw,'model_calls':214,'logical_chat_calls':214}
    admission={'status':'ADMITTED','run_id':'e'*64,'question_ids':manifest['question_ids'],'question_count':100,'protected_inputs':origin,'config_sha256':'config','example_pool_sha256':'pool'}
    (run/'study.json').write_text(json.dumps(manifest));(run/'admission.json').write_text(json.dumps(admission))
    source_code=implementation.sha(parent/'CODE.json')
    audit={'status':'VERIFIED_TERMINAL_MATCHED_TRAIN_ARCHIVE','revision':implementation.OLD_REVISION,'repo_private_independently_checked':True,
        'actual_worker_exit_recorded':True,'questions_completed':{'baseline':100,'candidate':100},'record_count':{'baseline':100,'candidate':100},
        'logical_calls':{'baseline':214},'worker_exit':{'returncode':0},'state':{'phase':'COMPLETE','model_service_cleaned_up':True,'inputs_unchanged':True,'code_pins_unchanged':True},
        'files_sha256':{'runs/baseline/'+name:implementation.sha(run/name) for name in ('study.json','admission.json','records.jsonl','calls.jsonl','submission.jsonl')},'raw_record_sha256_by_arm':{'baseline':raw}}
    audit['files_sha256']['receipts/source_CODE.json']=source_code
    audit['files_sha256']['receipts/source_INPUTS.json']=implementation.sha(parent/'INPUTS.json')
    verified={'status':'COMPLETE','question_count':100,'records_matched':100,'recorded_calls':214,'consumed_calls':214,'inputs_unchanged':True,'model_calls':0,'network_calls':0,
        'source_kind':'baseline','source_file_count':58,'study_sha256':implementation.sha(run/'study.json'),'files_sha256':manifest['files_sha256'],'run_id':'e'*64,
        'config_sha256':'config','example_pool_sha256':'pool','source_sha256':digest(origin['source']),
        'matched_context':{'code_pins_unchanged':True,'matched_hints_sha256':implementation.HINT_SHA,'cohort':'train100','source_code_receipt_sha256':source_code,
            'original_replay_sha256':'5de2bbfa9bc34337f152fc0a029930aaedd07e454d32f0c9d8275456dd324746'},
        'replay_trace_policy':{'version':2,'v2_helper_sha256':implementation.V2_SHA,'policy_sha256':implementation.POLICY_SHA,'code_pins_unchanged':True,
            'v1_helper_sha256':'c4a57213a14b8107381f30c1288ef4e99d3ee40214e042d8c7e359f3c40c59fb','source_code_receipt_sha256':source_code},
        'inputs_sha256':digest(replay.normalized_snapshot(origin,manifest['source_root'])),'raw_records_sha256':digest(raw)}
    paths={}
    for name,value in (('old_audit',audit),('baseline_replay',verified)):
        path=tmp_path/(name+'.json');path.write_text(json.dumps(value));paths[name]=path
    native=SimpleNamespace(digest=digest,FREEZE_SHA='freeze',CONFIG_SHA='config',POOL_SHA='pool')
    return implementation,replay,native,SimpleNamespace(run=run,parent_study=parent,**paths),questions,origin,metadata


def test_authenticated_original_full_cohort_is_reused_without_forging_a_filtered_manifest(parent_audit):
    implementation,replay,native,args,questions,origin,metadata=parent_audit
    manifest,indexed,calls,pins=implementation.audit_parent(replay,native,args,questions,origin,metadata)
    assert manifest['question_count']==len(indexed)==100 and len(calls)==214 and len(pins)==5


@pytest.mark.parametrize('damage',['old_file','source','data','admission','replay_count','record_hash','audit_revision'])
def test_old_native_artifact_input_or_replay_pin_drift_is_rejected(parent_audit,damage):
    implementation,replay,native,args,questions,origin,metadata=parent_audit
    if damage=='old_file':(args.run/'calls.jsonl').write_text('changed\n')
    elif damage=='source':origin={**origin,'source':{'foreign.py':'f'*64}}
    elif damage=='data':origin={**origin,'prepared':{'foreign.duckdb':'f'*64}}
    elif damage=='admission':(args.run/'admission.json').write_text('{}')
    elif damage=='replay_count':
        value=json.loads(args.baseline_replay.read_text());value['consumed_calls']=213;args.baseline_replay.write_text(json.dumps(value))
    elif damage=='record_hash':
        value=json.loads(args.old_audit.read_text());value['raw_record_sha256_by_arm']['baseline']={};args.old_audit.write_text(json.dumps(value))
    else:
        value=json.loads(args.old_audit.read_text());value['revision']='0'*40;args.old_audit.write_text(json.dumps(value))
    with pytest.raises(ValueError):implementation.audit_parent(replay,native,args,questions,origin,metadata)


def test_cli_gate_hash_mismatch_fails_before_any_runtime_source_or_pipeline_loading(tmp_path):
    implementation,_=helpers();gate=tmp_path/'gate.json';gate.write_text('{}\n');out=tmp_path/'fresh'
    args=SimpleNamespace(out=out,study=tmp_path/'missing-study',parent_study=tmp_path/'missing-parent',
        old_audit=gate,old_audit_sha256='0'*64)
    result=implementation.replay_candidate(args)
    assert result['status']=='FAILED' and 'gate pin differs: old_audit' in result['error']
    assert result['model_calls']==result['network_calls']==result['new_responses']==0
    assert json.loads((out/'REPLAY.json').read_text())==result and not (out/'records.jsonl').exists()


def test_pinned_helper_is_not_executed_after_code_drift(tmp_path):
    implementation,_=helpers();path=tmp_path/'fictional.py';marker=tmp_path/'executed'
    path.write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("executed")\n')
    with pytest.raises(ValueError):implementation.pinned_module(path,'0'*64,'forbidden_fictional_helper')
    assert not marker.exists()
