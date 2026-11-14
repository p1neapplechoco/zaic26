"""Grade the paired TRAIN20 experiment only after native exit and full trace replay.

Reference bytes are decoded only after provenance, admission and actual-call gates.
Prepared databases remain in their verified parent checkpoint; only profiles travel.
"""
import argparse
from collections import Counter,defaultdict,deque
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import zlib

HERE=Path(__file__).resolve().parent
ARMS=('baseline','teachers')
REFERENCE_SHA='8fbf6ebd6b69efd47f77903a374f3f8b366663ec244159a50c8a799714d15d4b'
SOURCE_SHA='50a8df66ea5931ca21f6709aed5a0c6f82461fe78495bba451a67884b16a21fe'
CONFIG_SHA='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
BASE_SHA='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
TEACHER_SHA='d5008da8f634bb798268a59d9e82dce9be3beb90ce32db425d0be94755b4f237'
RERANK_SHA='69ca4fbd1fc6a2cd38e2e39cafa3c9a202bbfb6f7f9bedf7dff5d9e15a845d48'
OWNER_SHA='bfe65a57a5be7d6c1c097d55b7474625ea8218eec6fc605b2ea1814052ff9aaa'
RELEASE_SHA='d7bb042d8995bf1e364d03355ff67a11b18c4e7e52321d240b3bfbbf4072d77a'
SCORER_SHA='dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3'
EVALUATOR_SHA='957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
QUESTION_FIELDS=('id','business_id','question','as_of_date')
RUN_FIELDS=('arm','model','backend','backend_sha256','auxiliary_generation','planner_transport','config','source','prepared',
    'workers','reference_blind','example_pool_sha256','example_pool_rows','teacher_certification_sha256',
    'admission_profiles_sha256','questions_sha256','protected_before')


def require(ok,message):
    if not ok: raise ValueError(message)


def read(path): return json.loads(Path(path).read_text())
def rows(path): return [json.loads(s) for s in Path(path).read_text().splitlines() if s.strip()]
def sha(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()
def digest(value,compact=False):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,
        **({'separators':(',',':')} if compact else {})).encode()).hexdigest()


def helper(name):
    sys.path[:0]=[str(HERE),str(HERE/'support')]
    path=HERE/(name+'.py')
    spec=importlib.util.spec_from_file_location('stock_pilot_analysis_'+name.replace('/','_'),path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def verify_exit(root):
    require((root/'worker-exit.json').is_file(),'actual worker exit missing')
    exit=read(root/'worker-exit.json')
    require(type(exit.get('returncode')) is int and exit['returncode']==0,'actual worker exit is not zero')
    state,arms,launch=(read(root/n) for n in ('state.json','arm-exits.json','worker-launch.json'))
    require(state.get('phase')=='COMPLETE' and state.get('model_service_cleaned_up') is True,'native model cleanup incomplete')
    require(set(arms)==set(ARMS) and all(type(arms[a].get('returncode')) is int and arms[a]['returncode']==0
        and type(arms[a].get('pid')) is int and arms[a]['pid']>0 for a in ARMS),'actual arm exit is not zero')
    require(type(exit.get('pid')) is int and exit['pid']>0 and exit['pid']==launch.get('pid')
        and launch.get('credential_environment_present') is False and '--net' in launch['argv'] and '-I' in launch['argv'],
        'actual exit differs from isolated launched worker')
    pre=read(root/'preselect-exit.json')
    require(type(pre.get('returncode')) is int and pre['returncode']==0,'actual preselection exit is not zero')


def verify_archive(root,receipt):
    checkpoint,verified=read(root/'checkpoint.json'),read(receipt)
    require(checkpoint.get('actual_worker_exit_recorded') is True
        and checkpoint.get('questions_completed')==dict.fromkeys(ARMS,20),'checkpoint is not terminal20 pair')
    require(verified.get('status')=='VERIFIED_ALL_ARCHIVE_MEMBERS' and re.fullmatch('[0-9a-f]{64}',verified.get('archive_sha256',''))
        and verified.get('checkpoint_sha256')==sha(root/'checkpoint.json')
        and verified.get('files_sha256')==checkpoint['files_sha256'],'all-member archive receipt differs')
    for name,pin in checkpoint['files_sha256'].items():
        p=Path(name)
        require(not p.is_absolute() and '..' not in p.parts and re.fullmatch('[0-9a-f]{64}',pin),'unsafe archive member')
        require((root/p).is_file() and not (root/p).is_symlink() and sha(root/p)==pin,'archive member changed: '+name)
    return checkpoint['files_sha256']


def verify_admission(admission,prepared,split):
    require(admission['rulebook_sha256']==split['rulebook.md'] and admission['calendar_sha256']==split['calendar.csv'],
        'admission rulebook/calendar differs')
    businesses=admission['businesses']
    require(set(businesses)=={Path(n).name.removesuffix('.semantic.json') for n in prepared if n.endswith('.semantic.json')},
        'admission business inventory differs')
    for business,entry in businesses.items():
        require(entry['semantic_json_sha256']==prepared[f'sem/{business}.semantic.json'],'admission parent semantic hash differs')
        require(entry['semantic_status']=='ok' and type(entry['no_items']) is bool and isinstance(entry['profile'],dict),
            'admission semantic status differs')
    return businesses


def check_run_id(manifest):
    require(manifest['run_id']==digest({k:manifest[k] for k in RUN_FIELDS}),'run identity differs')
    return manifest['run_id']


def source_imports(source):
    sys.dont_write_bytecode=True;sys.path.insert(0,str(source))
    import src.evaluator
    require(all(Path(m.__file__).resolve().is_relative_to(source.resolve()) for n,m in list(sys.modules.items())
        if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None)),'fresh source59 grading process required')


def verify_bundle(root,source,archive_receipt):
    """Read metadata and hashes; receiving question JSON is decoded by analyze later."""
    members=verify_archive(root,archive_receipt)
    code=read(root/'code-inputs.json')
    required={'analyze.py','worker.py','run_arm.py','study.py','preselect.py','rerank_pool.py','checkpoint.py','launcher.py',
        'support/protocol.py','support/run_study.py','support/gpu_worker.py','build_teachers.py'}
    require(required<=set(code),'required runtime/grading code pin missing')
    receipts={'worker-exit.json','worker-launch.json','state.json','arm-exits.json','preselect-exit.json','code-inputs.json',
        'input-manifest.json','model-launch.json','assets-ready.json','native-teacher-certification.json',
        'preselection-summary.json','preselection-cases.jsonl','preselection-aux.jsonl',
        'model-owner-source/docker/predict.py','model-owner-source/docker/release.json'}
    require(receipts<=set(members),'required native receipt lacks verified archive binding')
    require(all(members.get(n)==pin==sha(root/n)==sha(HERE/n) for n,pin in code.items()),'approved runtime/grading code differs')
    require(sha(root/'rerank_pool.py')==RERANK_SHA,'selector wrapper differs')
    study=helper('study')
    require(sha(source/'source-freeze.json')==SOURCE_SHA and sha(source/'research/v45-goal/candidate-config.json')==CONFIG_SHA,
        'source59/configuration pin differs')
    frozen=read(source/'source-freeze.json');expected={n.removeprefix('src/'):h for n,h in frozen.items()}
    require(len(expected)==59 and study.tree_hashes(source/'src')==expected,'actual source59 differs')
    require(sha(source/'src/evaluator.py')==EVALUATOR_SHA and sha(source/'src/plan/examples.jsonl')==BASE_SHA,'source evaluator/R0 differs')
    require(all(members.get('source/src/'+n)==h for n,h in expected.items()),'source59 archive binding differs')
    binding=read(root/'input-manifest.json');parent=root/'input-parent'
    require(binding['source_freeze_sha256']==SOURCE_SHA and binding['configuration_sha256']==CONFIG_SHA
        and binding['parent_prepared_checkpoint']==study.PARENT_CHECKPOINT and binding['businesses']==list(study.BUSINESSES)
        and binding['question_count']==20,'parent/cohort binding differs')
    for name,pin,key in [('questions.jsonl',study.PARENT_QUESTIONS_SHA,'parent_questions_sha256'),
        ('preparation-parity.json',study.SELECTION_PROOF_SHA,'selection_proof_sha256'),
        ('candidate-prepare.json',study.PARENT_PREPARATION_SHA,'parent_preparation_sha256')]:
        require(sha(parent/name)==pin==binding[key] and members.get('input-parent/'+name)==pin,'parent HF evidence differs')
    preparation=read(parent/'candidate-prepare.json');parity=read(parent/'preparation-parity.json')
    require(preparation['status']=='COMPLETE' and len(preparation['prepared'])==40
        and set(parity['profile_changes'])==set(study.BUSINESSES),'parent prepared/profile stratum differs')
    prepared={n:preparation['prepared'][n] for n in study.prepared_names()}
    require(len(prepared)==8 and binding['prepared_sha256']==prepared,'prepared8 differs from parent HF')
    study.verify_raw_subset(binding['split_sha256'],preparation)
    require(len(binding['split_sha256'])==16,'raw16 inventory differs')
    for name in ('questions.jsonl','rulebook.md','calendar.csv'):
        require(members.get('train20/split/'+name)==binding['split_sha256'][name], 'receiving small-input archive binding differs')
    teacher=helper('build_teachers');teacher_manifest=teacher.verify(root/'teachers',source=source)
    require(teacher_manifest['new_pool_sha256']==TEACHER_SHA,'teacher closure/pool differs')
    native=read(root/'native-teacher-certification.json')
    require(native['status']=='VERIFIED' and native['native_process_exit']==0 and native['cache_version']==8
        and native['semantic_version']==37 and native['archived_certification_sha256']==sha(root/'teachers/certification.json')
        and native['comparable_sha256']==native['archived_comparable_sha256'],'actual native teacher certification differs')
    owner=root/'model-owner-source/docker/predict.py';release_path=owner.with_name('release.json')
    require(sha(owner)==OWNER_SHA and sha(release_path)==RELEASE_SHA,'original owned model release differs')
    release,ready,model=(read(p) for p in (release_path,root/'assets-ready.json',root/'model-launch.json'))
    require(ready['model_revision']==release['model_revision'] and ready['files']==release['model_files']
        and model['served']['id']==release['served_model_name'] and model['model_owner_sha256']==OWNER_SHA
        and model['assets_ready_sha256']==sha(root/'assets-ready.json') and model['expected_model_root'] in model['argv']
        and 'vllm.entrypoints.cli.main' in model['argv'] and type(model['pid']) is int and model['pid']>0 and model['start_ticks'],
        'model weights/ownership/served identity differs')
    cfg=read(source/'research/v45-goal/candidate-config.json');manifests={};admissions={}
    for arm,size,pool_pin in [('baseline',238,BASE_SHA),('teachers',242,TEACHER_SHA)]:
        directory=root/'runs'/arm;manifest=read(directory/'study.json');manifests[arm]=manifest
        require(members.get(f'runs/{arm}/study.json')==sha(directory/'study.json'),'arm study lacks verified archive binding')
        require(manifest['status']=='COMPLETE' and not manifest.get('error') and not manifest['infrastructure_ids']
            and manifest['arm']==arm and manifest['config']==cfg and manifest['workers']==4 and manifest['reference_blind'] is True
            and manifest['example_pool_rows']==size and manifest['example_pool_sha256']==pool_pin and manifest['model']==model['served'],
            'arm configuration/model/status differs')
        require(manifest['backend']=='LLMBasedExamplePool' and manifest['backend_sha256']==RERANK_SHA
            and manifest['auxiliary_generation']==dict(temperature=0,thinking=False,max_tokens=512,seed=0,http_max_retries=0,timeout_s=180)
            and manifest['planner_transport']==dict(http_max_retries=2,timeout_s=600,policy='original source59 LLMClient'),
            'paired selector/planner transport differs')
        check_run_id(manifest);protected=manifest['protected_before'];before=protected['inputs'];runtime=protected['runtime']
        require(protected==manifest['protected_after'] and before['source']==expected and before['source_freeze']==SOURCE_SHA
            and before['configuration']==CONFIG_SHA and before['split']==binding['split_sha256'] and before['prepared']==prepared
            and before['input_manifest']==sha(root/'input-manifest.json')
            and before['input_parent']=={n:sha(parent/n) for n in ('questions.jsonl','preparation-parity.json','candidate-prepare.json')},
            'protected source/raw16/prepared8/parent inputs differ')
        require(before['teachers']==study.tree_hashes(root/'teachers') and runtime['code_inputs_sha256']==sha(root/'code-inputs.json')
            and runtime['code_sha256']==code and all(pin is not None and members.get(n)==pin==sha(root/n)
                for n,pin in runtime['receipts_sha256'].items()),'protected runtime/teacher receipt differs')
        require(manifest['questions_sha256']==binding['split_sha256']['questions.jsonl']
            and manifest['teacher_certification_sha256']==sha(root/'teachers/certification.json'),'arm data/certification differs')
        files=manifest['files_sha256']
        require(set(files)=={'records.jsonl','calls.jsonl','selector-audit.jsonl','submission.jsonl','admission-profiles.json'},'arm terminal journal inventory differs')
        require(all(members.get(f'runs/{arm}/{n}')==pin==sha(directory/n) for n,pin in files.items()),'arm journal/admission archive binding differs')
        require(manifest['admission_profiles_sha256']==files['admission-profiles.json'],'admission not bound to initial run identity')
        admissions[arm]=verify_admission(read(directory/'admission-profiles.json'),prepared,binding['split_sha256'])
    require(admissions['baseline']==admissions['teachers'],'receiving admission profiles differ between arms')
    return dict(binding=binding,source_files=expected,config=cfg,manifests=manifests,admissions=admissions,
        model=model['served'],members=members,study=study,teacher_manifest=teacher_manifest)


def admission_args(profile,cfg,rulebook):
    from src.plan.rules import enabled_measures,enabled_fields,enabled_comparisons
    from src.plan.json_schema import surface_measures,surface_fields
    return dict(enabled=surface_measures(enabled_measures(rulebook,profile),profile,cfg['extended_tools']),
        comparisons=enabled_comparisons(rulebook),fields=enabled_fields(rulebook,profile)&surface_fields(profile,cfg['extended_tools']),
        extended_tools=cfg['extended_tools'],profile=profile,policy=cfg['retrieval'],allowed_businesses=cfg['allowed_example_businesses'])


def initial_request(q,entry,candidates,intent,selected,cfg,rulebook):
    from src.plan.prompt import build_messages
    from src.plan.rules import approved_ranking_criteria
    from src.plan.json_schema import build_decoder_json_schema
    inputs=admission_args(entry['profile'],cfg,rulebook)
    messages=build_messages(q['question'],q['as_of_date'],SimpleNamespace(profile=entry['profile'],no_items=entry['no_items']),
        inputs['enabled'],candidates,selected,inputs['comparisons'],structured_output=cfg['structured_output'],
        fields=inputs['fields'],extended_tools=cfg['extended_tools'],tool_docs=cfg['tool_docs'],
        source_fact_checks=cfg['source_fact_checks'],intent=intent if cfg['intent_checks'] else None,
        ranking_criteria=approved_ranking_criteria(rulebook) if cfg['tool_docs']=='compact' else None)
    schema={'type':'json_schema','json_schema':{'name':'plan_v4','schema':build_decoder_json_schema(inputs['enabled'],
        inputs['comparisons'],extended_tools=cfg['extended_tools'],fields=inputs['fields'],profile=entry['profile'],
        source_fact_checks=cfg['source_fact_checks'])}} if cfg['structured_output'] else None
    return messages,schema


def replay_selector(event,base,q,entry,candidates,intent,selected,cfg,rulebook,model,groups):
    """Recompute the complete receiving-profile gate and replay the pinned parser."""
    from src.plan.examples import mask
    from src.agent.llm import strip_reasoning
    rerank=helper('rerank_pool');eligible=[]
    base.pick(q['question'],q['business_id'],len(base.rows),candidates=tuple(candidates),intent=intent,audit=eligible,
        **admission_args(entry['profile'],cfg,rulebook))
    by_index={a['row_index']:a for a in eligible}
    require(len(selected)==cfg['n_examples']==2 and len({a['row_index'] for a in selected})==2
        and all(type(a['row_index']) is int and a==by_index.get(a['row_index']) for a in selected),'selected examples escape receiving admission')
    bank=[rerank._summary(i,base.rows[i]) for i in sorted(by_index)]
    query=mask(q['question'],(c['value'] for c in candidates))
    bank_hash=rerank._hash({'bank':bank,'rows':[(i,by_index[i]['row_digest']) for i in sorted(by_index)]})
    require(event['kind']=='example_selector' and event['question_id']==q['id'] and event['mode']==cfg['retrieval']
        and event['bank_hash']==bank_hash and all(type(event[k]) is bool for k in ('cache_hit','call_attempted','model_called')),
        'selector query/bank/mode attribution differs')
    require(event['selected_indices']==[a['row_index'] for a in selected]
        and event['chosen_rows']==[{k:a[k] for k in ('row_index','row_digest')} for a in selected],'selector choices differ from planner example audit')
    if event['request'] is None:
        require(event['fallback_reason']=='identity_error' and event['model'] is None and event['usage']=={}
            and not any(event[k] for k in ('cache_hit','call_attempted','model_called')),'unbound selector identity fallback')
    else:
        require(event['model']==model,'selector served identity differs')
        if event['reply'] is not None:
            require(isinstance(event['reply'].get('raw_content'),str)
                and event['reply'].get('content')==strip_reasoning(event['reply']['raw_content']),'raw selector normalization differs')
        class RecordedClient:
            def context_budget(self,*args,**kwargs):return event['context_budget']
            def chat(self,*args,**kwargs):
                if event['reply'] is None:raise RuntimeError('recorded selector transport failure')
                return event['reply']
        parsed=rerank.LLMBasedExamplePool(base,RecordedClient())._select(bank,query,2,model)
        require(all(parsed[k]==event[k] for k in ('request','context_budget','reply','fallback_reason')),
            'selector request/budget/schema/reply replay differs')
        require(event['fallback_reason'] or parsed['selected_indices']==event['selected_indices'],'selector choice differs from actual raw reply')
        attempted=parsed['call_attempted'] and not event['cache_hit']
        require(event['usage']==({} if event['cache_hit'] else parsed['usage']) and event['call_attempted']==attempted
            and event['model_called']==attempted,'selector usage/cache accounting differs')
        key=rerank._hash((query,bank_hash,2,cfg['retrieval'],model));groups[key].append(event)
    if event['fallback_reason']:require(selected==eligible[:2],'selector fallback is not fresh original ranking')
    return [base.rows[a['row_index']] for a in selected]


def verify_cache(groups):
    for events in groups.values():
        original=[e for e in events if not e['cache_hit']]
        require(len(original)==1,'selector cache must contain one original attempt')
        require(all(all(e[k]==original[0][k] for k in ('request','reply','context_budget','fallback_reason','error')) for e in events),
            'cached selector evidence differs from original')


def stock_plan(value):
    if isinstance(value,dict):return value.get('measure') in {'stock','stock_big'} or any(stock_plan(v) for v in value.values())
    return isinstance(value,list) and any(stock_plan(v) for v in value)


def selector_totals(events):
    actual=[e for e in events if e['model_called']]
    result={'model_calls':len(actual),'cache_hits':sum(e['cache_hit'] for e in events),
        'fallbacks':dict(Counter(e['fallback_reason'] for e in events if e['fallback_reason'])),
        'cutoffs':sum((e.get('reply') or {}).get('finish_reason')=='length' for e in actual)}
    for key in ('prompt_tokens','completion_tokens','reasoning_tokens'):
        values=[e['usage'].get(key) for e in actual]
        result[key]=sum(v for v in values if type(v) is int);result[key+'_missing']=sum(type(v) is not int for v in values)
    return result


def exposure(selected,base):
    from src.plan.examples import plan_measures
    new=[a['row_index'] for a in selected if a['row_index']>=238]
    return bool(new),any('stock_big' in plan_measures(base.rows[i]['plan']) for i in new)


def audit_preselection(cases,events,questions,admissions,base,cfg,rulebook,model):
    original={q['id']:q for q in questions};by_event={e['question_id']:e for e in events};groups=defaultdict(list)
    require(len(cases)==len(events)==len(original) and len(by_event)==len(events)
        and {c['id'] for c in cases}==set(original)==set(by_event),'preselection cohort differs')
    added,vectors=[],[]
    for case in cases:
        q=original[case['id']];entry=admissions[q['business_id']]
        require(case['business_id']==q['business_id'] and case['production_input_sha256']==digest({k:case[k] for k in ('entities','intent')})
            and case['planner_calls_blocked']==1,'preselection production input differs')
        require(case['admission']==dict(no_items=entry['no_items'],semantic_status=entry['semantic_status'],
            profile_sha256=digest(entry['profile']),semantic_file_sha256=entry['semantic_json_sha256']),'preselection receiving profile differs')
        selected=replay_selector(by_event[q['id']],base,q,entry,case['entities'],case['intent'],case['example_audit'],cfg,rulebook,model,groups)
        messages,schema=initial_request(q,entry,case['entities'],case['intent'],selected,cfg,rulebook)
        require(case['planner_message_hash']==digest(messages) and case['planner_schema_hash']==digest(schema),
            'actual planner intercept hashes differ from source59 production inputs')
        is_new,is_vector=exposure(case['example_audit'],base)
        if is_new:added.append(q['id'])
        if is_vector:vectors.append(q['id'])
    verify_cache(groups)
    return dict(added_teacher_exposure_ids=sorted(added),added_stock_big_exposure_ids=sorted(vectors),
        tokens=selector_totals(events),planner_http_calls=0)


def audit_arm(arm,records,calls,events,questions,admissions,base,cfg,rulebook,model):
    from src.agent.llm import strip_reasoning
    from src.plan.vote import decide
    original={q['id']:q for q in questions};pending=defaultdict(deque);by_event={};groups=defaultdict(list)
    for call in calls:
        require(call['question_id'] in original and call['mode']=='base' and not call['call_error'],'foreign or failed planner call')
        pending[(call['question_id'],call['request']['kwargs']['seed'])].append(call)
    for event in events:
        key=(event['question_id'],event['sample_index'])
        require(key not in by_event and event['arm']==arm and event['stage']=='planner_sample'
            and type(event['sample_index']) is int,'duplicate/foreign selector sample event')
        by_event[key]=event
    require(len(records)==len({r['id'] for r in records})==len(original) and {r['id'] for r in records}==set(original),'record cohort differs')
    attempted,accepted,new,vector,final_stock=set(),set(),set(),set(),set();stock_samples=[]
    for record in records:
        q=original[record['id']];qid=q['id'];entry=admissions[q['business_id']]
        require({k:record.get(k) for k in QUESTION_FIELDS}==q and record['question_hash']==digest(q,True),'record receiving input differs')
        samples=record['samples']
        require(len(samples)<=cfg['n_samples'] and [s['i'] for s in samples]==list(range(len(samples))),'sample sequence differs')
        for sample in samples:
            i=sample['i'];seed=zlib.crc32(f'{qid}|{i}'.encode());key=(qid,i)
            require(type(i) is int and sample['seed']==seed,'sample seed differs')
            attempts=sample['attempts']
            if not attempts:
                require(not sample['example_audit'] and key not in by_event,'retrieval trace missing planner attempt');continue
            require(key in by_event,'missing selector trace for actual planner sample')
            event=by_event.pop(key)
            selected=replay_selector(event,base,q,entry,record['entities'],record['intent'],sample['example_audit'],cfg,rulebook,model,groups)
            messages,schema=initial_request(q,entry,record['entities'],record['intent'],selected,cfg,rulebook)
            used_new,used_vector=exposure(sample['example_audit'],base)
            if used_new:new.add(qid)
            if used_vector:vector.add(qid)
            require(0<len(attempts)<=cfg['max_repairs']+1,'repair count differs')
            last_plan=None
            for position,attempt in enumerate(attempts):
                require(pending[(qid,seed)],'missing planner call journal')
                call=pending[(qid,seed)].popleft();request,reply=call['request'],call['reply']
                require(request['messages'][:2]==messages and (position!=0 or request['messages']==messages),
                    'actual planner examples/profile/task differ from reconstructed source59 prompt')
                require(request['kwargs']==dict(temperature=cfg['temperature'],max_tokens=cfg['max_tokens'],thinking=cfg['thinking'],
                    seed=seed,response_format=schema),'planner sampling/schema differs')
                require(attempt['seed']==seed and attempt['sample_index']==i and attempt['attempt_index']==position
                    and not attempt['call_error'] and attempt['cutoff_recovery']==cfg['cutoff_recovery']
                    and attempt['mode']==('initial' if position==0 else 'repair') and attempt['output_mode']=='json_schema'
                    and attempt['requested_max_tokens']==cfg['max_tokens'] and attempt['temperature']==cfg['temperature']
                    and attempt['thinking']==cfg['thinking'] and attempt['message_hash']==digest(request['messages'])
                    and attempt['schema_hash']==digest(schema),'planner attempt telemetry differs')
                require(isinstance(reply.get('raw_content'),str) and strip_reasoning(reply['raw_content'])==reply['content'],
                    'raw planner reply normalization differs')
                try:last_plan=json.loads(reply['content'])
                except (ValueError,TypeError):last_plan=None
                require(call['declaration'] is None and not call['protocol_errors'] and call['plan_sha256']==(
                    digest(last_plan,True) if isinstance(last_plan,dict) else None),'actual parsed planner plan differs')
                require(attempt.get('plan_hash') is None or attempt['plan_hash']==digest(last_plan),'executed plan differs from raw planner reply')
                usage={k:v for k,v in reply.items() if 'token' in k or 'usage' in k or k in ('latency_s','request_id','finish_reason')}
                require(call['usage']==usage and all(attempt.get(k)==reply.get(k) for k in
                    ('finish_reason','prompt_tokens','completion_tokens','reasoning_tokens','request_id','latency_s')),'planner usage telemetry differs')
                require(all(type(reply.get(k)) is int and reply[k]>=0 for k in ('prompt_tokens','completion_tokens')),'planner token accounting incomplete')
                if stock_plan(last_plan):attempted.add(qid)
            require(sample['messages']==request['messages'],'recorded final planner messages differ')
            if sample['status']=='answered' and sample.get('answer') is not None:
                require(sample['plans'][-1:]==[last_plan] and attempt.get('plan_hash')==digest(last_plan),'accepted sample differs from actual reply')
                if stock_plan(last_plan):
                    accepted.add(qid);stock_samples.append({'id':qid,'sample_index':i,'answer':sample['answer'],'plan':last_plan,
                        'lot_fallback':entry['profile'].get('capabilities',{}).get('lot_stock',{}).get('status')=='available'})
                    if sample['answer']==record.get('prediction'):final_stock.add(qid)
        if samples:
            pred,status=decide(samples,entry['semantic_status'])
            require(record.get('prediction')==pred and record['status']==status,'final answer/consensus differs from original vote')
        if stock_plan(record.get('source_plan',{}).get('plan')):
            attempted.add(qid)
            if record['source_plan'].get('answer') is not None:
                require(record.get('prediction')==record['source_plan']['answer'],'direct source plan answer differs')
                accepted.add(qid);final_stock.add(qid)
    require(not by_event and not any(pending.values()),'unmatched selector or planner call journal')
    verify_cache(groups)
    planner={'logical_calls':len(calls),'cutoffs':sum(c['reply'].get('finish_reason')=='length' for c in calls),
        **{k:sum(c['reply'].get(k) or 0 for c in calls) for k in ('prompt_tokens','completion_tokens','reasoning_tokens')}}
    return dict(selector=selector_totals(events),planner=planner,new_teacher_ids=sorted(new),new_stock_big_teacher_ids=sorted(vector),
        attempted_stock_ids=sorted(attempted),accepted_stock_ids=sorted(accepted),final_stock_ids=sorted(final_stock),stock_samples=stock_samples)


def grade_answers(runs,questions,references,scorer):
    """Filter the already-authorized full reference in memory; write no reference copy."""
    qids={q['id'] for q in questions};ids=[r['id'] for r in references]
    require(len(ids)==len(set(ids)) and qids<=set(ids),'cohort reference missing or duplicated')
    selected=[r for r in references if r['id'] in qids];by_ref={r['id']:r for r in selected}
    from src.evaluator import score_single_prediction
    scores,details,sample_reports={},{},{}
    for arm in ARMS:
        result=scorer.compare(runs[arm]['predictions'],selected,questions)
        details[arm]={r['id']:{k:v for k,v in r.items() if k!='reference'} for r in result.pop('details')}
        scores[arm]=result;sample_rows=[];correct_stock_abstain=set();correct_abstain=set()
        for record in runs[arm]['records']:
            for sample in record['samples']:
                score=score_single_prediction(sample.get('answer'),by_ref[record['id']])
                is_stock=stock_plan(sample.get('plans',[]))
                sample_rows.append({'id':record['id'],'sample_index':sample['i'],'status':sample['status'],
                    'score':score,'stock_plan':is_stock,'final_score':details[arm][record['id']]['score']})
                if score==1 and details[arm][record['id']]['score']==0:
                    correct_abstain.add(record['id'])
                    if is_stock:correct_stock_abstain.add(record['id'])
        sample_reports[arm]={'samples':sample_rows,'correct_sample_but_final_abstain_ids':sorted(correct_abstain),
            'correct_stock_sample_but_final_abstain_ids':sorted(correct_stock_abstain)}
    names={1:'C',-1:'W',0:'A'}
    return {'scores':scores,'details':details,'samples':sample_reports,
        'PA_delta':round(scores['teachers']['all']['PA']-scores['baseline']['all']['PA'],6),
        'transitions':dict(Counter(names[details['baseline'][q]['score']]+'->'+names[details['teachers'][q]['score']] for q in qids)),
        'score_changed_ids':sorted(q for q in qids if details['baseline'][q]['score']!=details['teachers'][q]['score'])}


def analyze(args):
    root=Path(args.artifact_root).resolve();verify_exit(root)
    source,out=Path(args.source).resolve(),Path(args.out).resolve()
    require(not out.exists(),'analysis output must be fresh')
    context=verify_bundle(root,source,Path(args.archive_receipt).resolve())
    split=root/'train20/split';questions=rows(split/'questions.jsonl')
    require(len(questions)==len({q['id'] for q in questions})==20 and all(set(q)==set(QUESTION_FIELDS)
        and all(isinstance(v,str) and v.strip() for v in q.values()) for q in questions)
        and {q['business_id'] for q in questions}==set(context['admissions']['baseline']),'receiving cohort20 fields differ')
    source_imports(source)
    from src.plan.examples import ExamplePool
    cfg=context['config'];rulebook=(split/'rulebook.md').read_text()
    pools={'baseline':ExamplePool.load(source/'src/plan/examples.jsonl'),
        'teachers':ExamplePool.load(root/'teachers/examples.jsonl')}
    require(len(pools['baseline'].rows)==238 and len(pools['teachers'].rows)==242
        and not ({r['business_id'] for r in pools['teachers'].rows}&{q['business_id'] for q in questions}),
        'pool rows or source-business exclusion differs')
    pre_summary=read(root/'preselection-summary.json');pre_cases=rows(root/'preselection-cases.jsonl');pre_events=rows(root/'preselection-aux.jsonl')
    require(pre_summary['status']=='COMPLETE' and pre_summary['question_count']==pre_summary['selector_events']==
        pre_summary['planner_calls_blocked']==20 and pre_summary['planner_http_calls']==0
        and pre_summary['teacher_pool_sha256']==TEACHER_SHA and pre_summary['model']==context['model'],
        'preselection completion/model/pool differs')
    require(set(pre_summary['files_sha256'])=={'preselection-cases.jsonl','preselection-aux.jsonl'}
        and all(sha(root/n)==h for n,h in pre_summary['files_sha256'].items()),'preselection journals differ')
    before=context['manifests']['baseline']['protected_before']['inputs']
    require(pre_summary['protected_before']==pre_summary['protected_after']==before
        and pre_summary['source_before']==pre_summary['source_after']==context['source_files'],'preselection protected inputs differ')
    pre=audit_preselection(pre_cases,pre_events,questions,context['admissions']['teachers'],pools['teachers'],cfg,rulebook,context['model'])
    require(pre['added_stock_big_exposure_ids'] and all(pre_summary[k]==pre[k]
        for k in ('added_teacher_exposure_ids','added_stock_big_exposure_ids')) and pre_summary['potential_exercised'] is True,
        'full inference was not admitted by actual stock_big teacher exposure')
    require(pre_summary['model_calls']==pre['tokens']['model_calls'] and pre_summary['aux_usage']=={
        k:pre['tokens'][k] for key in ('prompt_tokens','completion_tokens','reasoning_tokens') for k in (key,key+'_missing')},
        'preselection token accounting differs')
    runs,audits,record_hashes={},{},{}
    for arm in ARMS:
        directory=root/'runs'/arm;manifest=context['manifests'][arm]
        records,predictions,calls,events=(rows(directory/(n+'.jsonl')) for n in ('records','submission','calls','selector-audit'))
        require(len(records)==20 and all(r['run_id']==manifest['run_id'] and r['data_version']=='8:37'
            and not ({'gold','correct'}&set(r)) and not context['study'].infrastructure(r) for r in records),
            'record cohort/version/infrastructure differs')
        require(len(predictions)==20 and len({p['id'] for p in predictions})==20 and {p['id']:p for p in predictions}=={
            r['id']:{'id':r['id'],**(r.get('prediction') or {'type':'abstain'})} for r in records},'submission differs from records')
        audits[arm]=audit_arm(arm,records,calls,events,questions,context['admissions'][arm],pools[arm],cfg,rulebook,context['model'])
        runs[arm]={'records':records,'predictions':predictions}
        record_hashes[arm]={r['id']:hashlib.sha256(line).hexdigest() for r,line in zip(records,(directory/'records.jsonl').read_bytes().splitlines())}
    # Everything above is independent of answer references, including sample admission.
    scorer_path=Path(getattr(args,'scorer',None) or HERE.parents[1]/'scripts/score_public.py').resolve()
    require(sha(scorer_path)==SCORER_SHA and sha(source/'src/evaluator.py')==EVALUATOR_SHA,'original scorer/evaluator differs')
    reference=Path(args.references).resolve()
    require(not reference.is_relative_to(root) and sha(reference)==REFERENCE_SHA,'local full100 reference path/hash differs')
    protected={str(p):sha(p) for p in [root/n for n in context['members']]+[root/'checkpoint.json',Path(args.archive_receipt).resolve(),
        source/'source-freeze.json',source/'research/v45-goal/candidate-config.json',scorer_path,reference]}
    references=rows(reference)  # First reference decode, after every native and replay gate.
    require(len(references)==100,'local reference must remain the full100 file')
    spec=importlib.util.spec_from_file_location('stock_pilot_original_scorer',scorer_path)
    scorer=importlib.util.module_from_spec(spec);spec.loader.exec_module(scorer)
    require(Path(sys.modules['src.evaluator'].__file__).resolve()==source/'src/evaluator.py','foreign evaluator import')
    result=grade_answers(runs,questions,references,scorer)
    result.update(status='PASS_POST_EXIT_PAIRED_ANSWER_ANALYSIS',question_count=20,arm_names=list(ARMS),
        preselection=pre,exposure=audits,record_sha256_by_id=record_hashes,reference_sha256=REFERENCE_SHA,
        tokens={arm:{'selector':audits[arm]['selector'],'planner':audits[arm]['planner']} for arm in ARMS},
        limits=['Historically observed source-defined TRAIN20 diagnostic; not public accuracy or unseen-business validation.',
            'Preselection cost is separate; a correct sample does not establish a final consensus answer.'])
    for arm in ARMS:
        for sample in audits[arm]['stock_samples']:
            ref=next(r for r in references if r['id']==sample['id'])
            sample['score']=sys.modules['src.evaluator'].score_single_prediction(sample['answer'],ref)
            sample['final_score']=result['details'][arm][sample['id']]['score']
    require({str(p):sha(p) for p in map(Path,protected)}==protected
        and context['study'].tree_hashes(source/'src')==context['source_files'],'analysis input/source drift')
    out.mkdir(parents=True)
    (out/'ANALYSIS.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    (out/'MANIFEST.json').write_text(json.dumps({'source_freeze_sha256':SOURCE_SHA,'configuration_sha256':CONFIG_SHA,
        'actual_worker_exit_sha256':sha(root/'worker-exit.json'),'protected_inputs':protected,
        'output_sha256':sha(out/'ANALYSIS.json'),'model_calls':0},indent=2)+'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('artifact-root','source','archive-receipt','references','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--scorer',type=Path)
    result=analyze(parser.parse_args())
    print(json.dumps({k:result[k] for k in ('status','question_count','PA_delta','transitions')}))
