"""Full PUBLIC1000 paired grading, after successful native exits and trace replay.

Reference answers are never imported by the native workers.
References are decoded only after every source/model/archive/journal gate below.
"""
import argparse
from collections import Counter,defaultdict,deque
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import zlib

HERE=Path(__file__).resolve().parent
ARMS=('lexical','selector')
SOURCE_SHA='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
BASE_SHA='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
RESTORE_SHA='32e230b6ab65773c0739109744da5d019f25606ac0717983780332d26f1d7eff'
REFERENCE_SHA='39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'
SHARED_SHA='1e0b6207b5f6a0dee702c352a6476a2d0a48f79b34668c18392d36c60b34a56d'
RERANK_SHA='69ca4fbd1fc6a2cd38e2e39cafa3c9a202bbfb6f7f9bedf7dff5d9e15a845d48'
OWNER_SHA='bfe65a57a5be7d6c1c097d55b7474625ea8218eec6fc605b2ea1814052ff9aaa'
RELEASE_SHA='d7bb042d8995bf1e364d03355ff67a11b18c4e7e52321d240b3bfbbf4072d77a'
SCORER_SHA='dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3'
EVALUATOR_SHA='957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
QUESTION_FIELDS=('id','business_id','question','as_of_date')
RUN_FIELDS=('arm','model','backend','backend_sha256','auxiliary_generation','planner_transport','config','source','prepared',
    'workers','reference_blind','example_pool_sha256','example_pool_rows','admission_profiles_sha256','questions_sha256','protected_before')
REQUIRED_CODE={'analyze.py','worker.py','run_arm.py','rerank_pool.py','checkpoint.py','launcher.py',
    'support/protocol.py','support/run_study.py','support/gpu_worker.py','support/paired_analysis.py','support/rerank_pool.py'}


def require(ok,message):
    if not ok:raise ValueError(message)
def read(path):return json.loads(Path(path).read_text())
def rows(path):return [json.loads(s) for s in Path(path).read_text().splitlines() if s.strip()]
def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def digest(value,compact=False):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str,
        **({'separators':(',',':')} if compact else {})).encode()).hexdigest()
def tree_hashes(root):
    return {p.relative_to(root).as_posix():sha(p) for p in sorted(Path(root).rglob('*'))
        if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
def shared():
    path=HERE/'support/paired_analysis.py'
    require(sha(path)==SHARED_SHA and sha(HERE/'support/rerank_pool.py')==RERANK_SHA,'frozen replay helper differs')
    module=load('public_frozen_paired_analysis',path)
    require(sha(module.HERE/'rerank_pool.py')==RERANK_SHA,'resolved replay selector dependency differs')
    return module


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


def verify_archive(root,receipt):
    checkpoint,verified=read(root/'checkpoint.json'),read(receipt)
    require(checkpoint.get('actual_worker_exit_recorded') is True
        and checkpoint.get('questions_completed')==dict.fromkeys(ARMS,1000),'checkpoint is not terminal1000 pair')
    require(verified.get('status')=='VERIFIED_ALL_ARCHIVE_MEMBERS' and re.fullmatch('[0-9a-f]{64}',verified.get('archive_sha256',''))
        and verified.get('checkpoint_sha256')==sha(root/'checkpoint.json')
        and verified.get('files_sha256')==checkpoint['files_sha256'],'all-member archive receipt differs')
    for name,pin in checkpoint['files_sha256'].items():
        p=Path(name)
        require(not p.is_absolute() and '..' not in p.parts and re.fullmatch('[0-9a-f]{64}',pin),'unsafe archive member')
        require((root/p).is_file() and not (root/p).is_symlink() and sha(root/p)==pin,'archive member changed: '+name)
    return checkpoint['files_sha256']


def check_run_id(manifest):
    require(manifest['run_id']==digest({k:manifest[k] for k in RUN_FIELDS}),'run identity differs')
    return manifest['run_id']


def verify_bundle(root,source,receipt):
    """Metadata and byte checks only; no receiving questions or answers decoded."""
    members=verify_archive(root,receipt);code=read(root/'code-inputs.json')
    require(REQUIRED_CODE<=set(code),'required runtime/grading code pin missing')
    for name,pin in code.items():
        p=Path(name)
        require(not p.is_absolute() and '..' not in p.parts,'unsafe code input')
        require(members.get(name)==pin==sha(root/name)==sha(HERE/name),'approved runtime/grading code differs')
    replay=shared()
    required={'worker-exit.json','worker-launch.json','state.json','arm-exits.json','code-inputs.json','input-restore.json',
        'preflight.json','model-launch.json','assets-ready.json','model-owner-source/docker/predict.py','model-owner-source/docker/release.json'}
    require(required<=set(members),'required native receipt lacks verified archive binding')
    require(sha(root/'rerank_pool.py')==RERANK_SHA,'selector wrapper differs')
    freeze=source/'research/v45-goal/source-freeze.json';config=source/'research/v45-goal/candidate-config.json'
    require(sha(freeze)==SOURCE_SHA and sha(config)==CONFIG_SHA,'source58/configuration pin differs')
    expected={n.removeprefix('src/'):h for n,h in read(freeze).items() if n.startswith('src/')}
    require(len(expected)==58 and tree_hashes(source/'src')==expected,'actual source58 differs')
    require(sha(source/'src/evaluator.py')==EVALUATOR_SHA and sha(source/'src/plan/examples.jsonl')==BASE_SHA,'source evaluator/R0 differs')
    require(all(members.get('source/src/'+n)==h for n,h in expected.items())
        and members.get('source/research/v45-goal/source-freeze.json')==SOURCE_SHA
        and members.get('source/research/v45-goal/candidate-config.json')==CONFIG_SHA,'source58 archive binding differs')
    require(sha(root/'input-restore.json')==RESTORE_SHA,'public input restoration receipt differs')
    restore=read(root/'input-restore.json');split,prepared=restore['split_sha256'],restore['baseline_prepared_sha256']
    require(type(restore['returncode']) is int and restore['returncode']==0 and restore['question_count']==1000
        and restore['business_count']==14 and restore['raw_files']==len(split)==97 and restore['prepared_files']==len(prepared)==56
        and restore['cache_version']==8 and restore['semantic_version']==36
        and restore['example_business_disjointness_checked'] is True and restore['reference_content_copied'] is False
        and restore['prior_predictions_copied'] is False,'public97/cache56 restoration contract differs')
    checkpoint=read(root/'checkpoint.json')
    require(checkpoint['prepared_sha256']==prepared and checkpoint['raw_sha256']==split
        and checkpoint['parent_prepared_checkpoint']==restore['prepared_archive']
        and checkpoint['parent_raw_archive']==restore['raw_archive'],'checkpoint parent raw/prepared archive binding differs')
    for name in ('questions.jsonl','calendar.csv','rulebook.md'):
        require(members.get('public1000/split/'+name)==split[name],'receiving small-input archive binding differs')
    snapshot=dict(source=expected,source_freeze_sha256=SOURCE_SHA,configuration_sha256=CONFIG_SHA,pool_sha256=BASE_SHA,
        split=split,prepared=prepared,input_restore_sha256=RESTORE_SHA)
    preflight=read(root/'preflight.json')
    require(preflight==dict(status='VERIFIED',questions=1000,businesses=14,workers_per_arm=16,protected=snapshot,model_calls=0),
        'native fullpublic preflight differs')
    owner=root/'model-owner-source/docker/predict.py';release_path=owner.with_name('release.json')
    require(sha(owner)==OWNER_SHA and sha(release_path)==RELEASE_SHA,'original model owner/release differs')
    release,ready,model=(read(p) for p in (release_path,root/'assets-ready.json',root/'model-launch.json'))
    require(ready['model_revision']==release['model_revision'] and ready['files']==release['model_files']
        and model['served']['id']==release['served_model_name'] and model['model_owner_sha256']==OWNER_SHA
        and model['model_release_sha256']==RELEASE_SHA and model['assets_ready_sha256']==sha(root/'assets-ready.json')
        and model['expected_model_root'] in model['argv'] and 'vllm.entrypoints.cli.main' in model['argv']
        and type(model['pid']) is int and model['pid']>0 and model['start_ticks'],'model weights/ownership/served identity differs')
    cfg=read(config);manifests={};admissions={}
    runtime_receipts={'model-launch.json','assets-ready.json','bootstrap-exit.json','requirements.lock','runtime-inputs.json','gpu-info.json','worker-launch.json'}
    for arm in ARMS:
        directory=root/'runs'/arm;manifest=read(directory/'study.json');manifests[arm]=manifest
        require(members.get(f'runs/{arm}/study.json')==sha(directory/'study.json'),'arm study lacks verified archive binding')
        backend='ExamplePool' if arm=='lexical' else 'LLMBasedExamplePool'
        backend_sha=expected['plan/examples.py'] if arm=='lexical' else RERANK_SHA
        aux=None if arm=='lexical' else dict(temperature=0,thinking=False,max_tokens=512,seed=0,http_max_retries=0,timeout_s=180)
        require(manifest['status']=='COMPLETE' and not manifest.get('error') and not manifest['infrastructure_ids']
            and manifest['arm']==arm and manifest['config']==cfg and manifest['workers']==16 and manifest['reference_blind'] is True
            and manifest['example_pool_rows']==238 and manifest['example_pool_sha256']==BASE_SHA and manifest['model']==model['served']
            and manifest['backend']==backend and manifest['backend_sha256']==backend_sha and manifest['auxiliary_generation']==aux
            and manifest['planner_transport']==dict(http_max_retries=2,timeout_s=600,policy='original source58 LLMClient'),
            'paired configuration/model/transport/status differs')
        check_run_id(manifest);protected=manifest['protected_before'];runtime=protected['runtime']
        require(protected==manifest['protected_after'] and protected['inputs']==snapshot,'protected public97/cache56/source58 differs')
        require(runtime['code_inputs_sha256']==sha(root/'code-inputs.json') and runtime['code_sha256']==code
            and set(runtime['receipts_sha256'])==runtime_receipts and all(pin is not None and members.get(n)==pin==sha(root/n)
                for n,pin in runtime['receipts_sha256'].items()),'protected runtime receipt differs')
        require(manifest['questions_sha256']==split['questions.jsonl'],'arm question input differs')
        files=manifest['files_sha256']
        require(set(files)=={'records.jsonl','calls.jsonl','selector-audit.jsonl','submission.jsonl','admission-profiles.json'},'arm terminal journal inventory differs')
        require(all(members.get(f'runs/{arm}/{n}')==pin==sha(directory/n) for n,pin in files.items()),'arm journal/admission archive binding differs')
        require(manifest['admission_profiles_sha256']==files['admission-profiles.json'],'admission not bound to initial run identity')
        admissions[arm]=replay.verify_admission(read(directory/'admission-profiles.json'),prepared,split)
    require(admissions['lexical']==admissions['selector'] and len(admissions['lexical'])==14,'receiving admission profiles differ')
    return dict(config=cfg,manifests=manifests,admissions=admissions,model=model['served'],members=members,source_files=expected,
        split=split,prepared=prepared)


def replay_selection(arm,event,base,q,entry,record,selected,cfg,rulebook,model,groups,replay):
    eligible=[]
    chosen=base.pick(q['question'],q['business_id'],cfg['n_examples'],candidates=tuple(record['entities']),intent=record['intent'],
        audit=eligible,**replay.admission_args(entry['profile'],cfg,rulebook))
    if arm=='lexical':
        require(event is None and selected==eligible,'lexical selection/order/audit differs from original pool')
        return chosen
    if len(selected)==cfg['n_examples']:
        return replay.replay_selector(event,base,q,entry,record['entities'],record['intent'],selected,cfg,rulebook,model,groups)
    # The frozen wrapper supports fewer than k eligible rows; preserve that boundary.
    from src.plan.examples import mask
    from src.agent.llm import strip_reasoning
    rerank=replay.helper('rerank_pool');all_eligible=[]
    base.pick(q['question'],q['business_id'],len(base.rows),candidates=tuple(record['entities']),intent=record['intent'],audit=all_eligible,
        **replay.admission_args(entry['profile'],cfg,rulebook))
    require(len(all_eligible)<cfg['n_examples'] and selected==eligible,'short-bank selected examples differ')
    by_index={a['row_index']:a for a in all_eligible};bank=[rerank._summary(i,base.rows[i]) for i in sorted(by_index)]
    query=mask(q['question'],(c['value'] for c in record['entities']))
    bank_hash=rerank._hash({'bank':bank,'rows':[(i,by_index[i]['row_digest']) for i in sorted(by_index)]})
    require(event['kind']=='example_selector' and event['question_id']==q['id'] and event['mode']==cfg['retrieval']
        and event['bank_hash']==bank_hash and event['selected_indices']==[a['row_index'] for a in selected]
        and event['chosen_rows']==[{k:a[k] for k in ('row_index','row_digest')} for a in selected]
        and all(type(event[k]) is bool for k in ('cache_hit','call_attempted','model_called')),'short-bank selector attribution differs')
    if not bank:
        require(event['fallback_reason']=='no_selection_needed' and event['model'] is None and event['request'] is None
            and event['reply'] is None and event['context_budget'] is None and event['usage']=={}
            and not any(event[k] for k in ('cache_hit','call_attempted','model_called')),'empty-bank selector trace differs')
    else:
        if event['request'] is None:
            require(event['fallback_reason']=='identity_error' and event['model'] is None and event['usage']=={}
                and not any(event[k] for k in ('cache_hit','call_attempted','model_called')),'short-bank identity fallback differs')
            return chosen
        require(event['model']==model,'short-bank served model differs')
        if event['reply'] is not None:
            require(isinstance(event['reply'].get('raw_content'),str)
                and event['reply'].get('content')==strip_reasoning(event['reply']['raw_content']),'raw short-bank selector normalization differs')
        class RecordedClient:
            def context_budget(self,*args,**kwargs):return event['context_budget']
            def chat(self,*args,**kwargs):
                if event['reply'] is None:raise RuntimeError('recorded selector transport failure')
                return event['reply']
        parsed=rerank.LLMBasedExamplePool(base,RecordedClient())._select(bank,query,len(bank),model)
        require(all(parsed[k]==event[k] for k in ('request','context_budget','reply','fallback_reason'))
            and (event['fallback_reason'] or parsed['selected_indices']==event['selected_indices']),'short-bank parser replay differs')
        attempted=parsed['call_attempted'] and not event['cache_hit']
        require(event['usage']==({} if event['cache_hit'] else parsed['usage']) and event['call_attempted']==attempted
            and event['model_called']==attempted,'short-bank selector accounting differs')
        groups[rerank._hash((query,bank_hash,cfg['n_examples'],cfg['retrieval'],model))].append(event)
    return chosen


def audit_arm(arm,records,calls,events,questions,admissions,base,cfg,rulebook,model):
    """Replay lexical or model selection, then the same original planner/vote path."""
    from src.agent.llm import strip_reasoning
    from src.plan.vote import decide
    replay=shared();original={q['id']:q for q in questions};pending=defaultdict(deque);by_event={};groups=defaultdict(list)
    require(arm in ARMS and (arm!='lexical' or not events),'lexical arm must have zero auxiliary events')
    for call in calls:
        require(call['question_id'] in original and call['mode']=='base' and not call['call_error'],'foreign or failed planner call')
        pending[(call['question_id'],call['request']['kwargs']['seed'])].append(call)
    for event in events:
        key=(event['question_id'],event['sample_index'])
        require(key not in by_event and event['arm']==arm and event['stage']=='planner_sample'
            and type(event['sample_index']) is int,'duplicate/foreign selector sample event')
        by_event[key]=event
    require(len(records)==len({r['id'] for r in records})==len(original) and {r['id'] for r in records}==set(original),'record cohort differs')
    exposure=Counter();by_business={}
    for record in records:
        q=original[record['id']];qid=q['id'];entry=admissions[q['business_id']];samples=record['samples']
        require({k:record.get(k) for k in QUESTION_FIELDS}==q and record['question_hash']==digest(q,True),'record receiving input differs')
        require(len(samples)<=cfg['n_samples'] and [s['i'] for s in samples]==list(range(len(samples))),'sample sequence differs')
        for sample in samples:
            i=sample['i'];seed=zlib.crc32(f'{qid}|{i}'.encode());key=(qid,i);attempts=sample['attempts']
            require(type(i) is int and sample['seed']==seed,'sample seed differs')
            if not attempts:
                require(not sample['example_audit'] and key not in by_event and sample['status']=='guarded'
                    and sample.get('answer') is None and not sample['plans']
                    and not replay.admission_args(entry['profile'],cfg,rulebook)['enabled'],
                    'retrieval trace missing planner attempt');continue
            require(arm=='lexical' or key in by_event,'missing selector trace for actual planner sample')
            selected=replay_selection(arm,by_event.pop(key,None),base,q,entry,record,sample['example_audit'],cfg,rulebook,model,groups,replay)
            exposure.update(str(a['row_index']) for a in sample['example_audit'])
            messages,schema=replay.initial_request(q,entry,record['entities'],record['intent'],selected,cfg,rulebook)
            require(0<len(attempts)<=cfg['max_repairs']+1,'repair count differs')
            last_plan=None
            for position,attempt in enumerate(attempts):
                require(pending[(qid,seed)],'missing planner call journal')
                call=pending[(qid,seed)].popleft();request,reply=call['request'],call['reply']
                require(request['messages'][:2]==messages and (position!=0 or request['messages']==messages),
                    'actual planner examples/profile/task differ from reconstructed original prompt')
                require(request['kwargs']==dict(temperature=cfg['temperature'],max_tokens=cfg['max_tokens'],thinking=cfg['thinking'],
                    seed=seed,response_format=schema),'planner sampling/schema differs')
                require(attempt['seed']==seed and attempt['sample_index']==i and attempt['attempt_index']==position
                    and not attempt['call_error'] and attempt['cutoff_recovery']==cfg['cutoff_recovery']
                    and attempt['mode']==('initial' if position==0 else 'repair') and attempt['output_mode']=='json_schema'
                    and attempt['requested_max_tokens']==cfg['max_tokens'] and attempt['temperature']==cfg['temperature']
                    and attempt['thinking']==cfg['thinking'] and attempt['message_hash']==digest(request['messages'])
                    and attempt['schema_hash']==digest(schema),'planner attempt telemetry differs')
                require(isinstance(reply.get('raw_content'),str) and strip_reasoning(reply['raw_content'])==reply['content'],'raw planner reply normalization differs')
                try:last_plan=json.loads(reply['content'])
                except (ValueError,TypeError):last_plan=None
                require(call['declaration'] is None and not call['protocol_errors'] and call['plan_sha256']==(
                    digest(last_plan,True) if isinstance(last_plan,dict) else None),'actual parsed planner plan differs')
                require(attempt.get('plan_hash') is None or attempt['plan_hash']==digest(last_plan),'executed plan differs from raw planner reply')
                usage={k:v for k,v in reply.items() if 'token' in k or 'usage' in k or k in ('latency_s','request_id','finish_reason')}
                require(call['usage']==usage and all(attempt.get(k)==reply.get(k) for k in
                    ('finish_reason','prompt_tokens','completion_tokens','reasoning_tokens','request_id','latency_s')),'planner usage telemetry differs')
                require(all(type(reply.get(k)) is int and reply[k]>=0 for k in ('prompt_tokens','completion_tokens')),'planner token accounting incomplete')
            require(sample['messages']==request['messages'],'recorded final planner messages differ')
            if sample['status']=='answered' and sample.get('answer') is not None:
                require(sample['plans'][-1:]==[last_plan] and attempt.get('plan_hash')==digest(last_plan),'accepted sample differs from actual reply')
        if samples:
            stop_at_two=not any(s.get('answer') is not None for s in samples[:2]) or decide(samples[:2],entry['semantic_status'])[0] is not None
            require(len(samples)==(2 if cfg['early_stop'] and cfg['n_samples']==3 and stop_at_two else cfg['n_samples']),
                'original early-stop/sample count differs')
            prediction,status=decide(samples,entry['semantic_status'])
            require(record.get('prediction')==prediction and record['status']==status,'final answer/consensus differs from original vote')
        else:
            direct=record.get('source_plan',{})
            require((record['status']=='source_plan' and direct.get('answer') is not None and record.get('prediction')==direct['answer'])
                or (record['status']=='source_verified' and record.get('prediction')=={'type':'unanswerable'}
                    and any(c.get('decision')=='absent' for c in record.get('source_fact_certificates',[]))),
                'zero-sample record lacks original source proof')
    require(not by_event and not any(pending.values()),'unmatched selector or planner call journal');replay.verify_cache(groups)
    def planner_totals(items):
        return dict(logical_calls=len(items),cutoffs=sum(c['reply'].get('finish_reason')=='length' for c in items),
            **{k:sum(c['reply'].get(k) or 0 for c in items) for k in ('prompt_tokens','completion_tokens','reasoning_tokens')})
    for business in sorted(admissions):
        ids={q['id'] for q in questions if q['business_id']==business}
        by_business[business]=dict(planner=planner_totals([c for c in calls if c['question_id'] in ids]),
            selector=replay.selector_totals([e for e in events if e['question_id'] in ids]),
            example_rows=dict(Counter(str(a['row_index']) for r in records if r['business_id']==business
                for s in r['samples'] for a in s['example_audit'])))
    return dict(selector=replay.selector_totals(events),planner=planner_totals(calls),example_rows=dict(exposure),by_business=by_business)


def grade_answers(runs,questions,references,scorer):
    """Original answer scorer; retain prediction details privately, no reference copy."""
    from src.evaluator import score_single_prediction
    qids={q['id'] for q in questions};by_ref={r['id']:r for r in references}
    require(len(by_ref)==len(references)==len(qids) and set(by_ref)==qids,'full-cohort reference IDs differ')
    scores,details,samples={},{},{}
    for arm in ARMS:
        result=scorer.compare(runs[arm]['predictions'],references,questions)
        details[arm]={r['id']:{k:v for k,v in r.items() if k!='reference'} for r in result.pop('details')};scores[arm]=result
        sample_rows=[];correct_abstain=[]
        for record in runs[arm]['records']:
            for sample in record['samples']:
                score=score_single_prediction(sample.get('answer'),by_ref[record['id']])
                sample_rows.append(dict(id=record['id'],sample_index=sample['i'],status=sample['status'],score=score,
                    final_score=details[arm][record['id']]['score']))
                if score==1 and details[arm][record['id']]['score']==0:correct_abstain.append(record['id'])
        samples[arm]=dict(samples=sample_rows,correct_sample_but_final_abstain_ids=sorted(set(correct_abstain)))
    names={1:'C',-1:'W',0:'A'}
    def transitions(ids):return dict(Counter(names[details['lexical'][q]['score']]+'->'+names[details['selector'][q]['score']] for q in ids))
    return dict(scores=scores,details=details,samples=samples,PA_delta=round(scores['selector']['all']['PA']-scores['lexical']['all']['PA'],6),
        transitions=transitions(qids),transitions_by_business={b:transitions([q['id'] for q in questions if q['business_id']==b])
            for b in sorted({q['business_id'] for q in questions})},
        score_changed_ids=sorted(q for q in qids if details['lexical'][q]['score']!=details['selector'][q]['score']))


def analyze(args):
    root=Path(args.artifact_root).resolve();verify_exit(root)
    source,out=Path(args.source).resolve(),Path(args.out).resolve()
    require(not out.exists(),'analysis output must be fresh')
    context=verify_bundle(root,source,Path(args.archive_receipt).resolve());replay=shared()
    split=root/'public1000/split';questions=rows(split/'questions.jsonl')
    require(len(questions)==len({q['id'] for q in questions})==1000 and all(set(q)==set(QUESTION_FIELDS)
        and all(isinstance(v,str) and v.strip() for v in q.values()) for q in questions)
        and {q['business_id'] for q in questions}==set(context['admissions']['lexical']),'complete receiving1000 cohort fields differ')
    replay.source_imports(source)
    from src.plan.examples import ExamplePool
    base=ExamplePool.load(source/'src/plan/examples.jsonl');cfg=context['config'];rulebook=(split/'rulebook.md').read_text()
    require(len(base.rows)==238 and not ({r['business_id'] for r in base.rows}&{q['business_id'] for q in questions}),
        'original R0 pool/public-business exclusion differs')
    runs,audits,record_hashes={},{},{}
    for arm in ARMS:
        directory=root/'runs'/arm;manifest=context['manifests'][arm]
        records,predictions,calls,events=(rows(directory/(n+'.jsonl')) for n in ('records','submission','calls','selector-audit'))
        require(len(records)==1000 and all(r['run_id']==manifest['run_id'] and r['data_version']=='8:36'
            and not ({'gold','correct'}&set(r)) and not (r.get('retryable') or r.get('status') in
                {'prepare_failed','solve_failed','llm_error','norm_fail'} or any(s.get('status')=='llm_error' for s in r['samples'])) for r in records),
            'record cohort/version/infrastructure differs')
        require(len(predictions)==len({p['id'] for p in predictions})==1000 and {p['id']:p for p in predictions}=={
            r['id']:{'id':r['id'],**(r.get('prediction') or {'type':'abstain'})} for r in records},'submission differs from records')
        audits[arm]=audit_arm(arm,records,calls,events,questions,context['admissions'][arm],base,cfg,rulebook,context['model'])
        runs[arm]=dict(records=records,predictions=predictions)
        record_hashes[arm]={r['id']:hashlib.sha256(line).hexdigest() for r,line in zip(records,(directory/'records.jsonl').read_bytes().splitlines())}
    # The full local reference is first decoded below, after every native gate.
    scorer_path=Path(getattr(args,'scorer',None) or HERE.parents[1]/'scripts/score_public.py').resolve()
    require(sha(scorer_path)==SCORER_SHA and sha(source/'src/evaluator.py')==EVALUATOR_SHA,'original scorer/evaluator differs')
    reference=Path(args.references).resolve()
    require(not reference.is_relative_to(root) and sha(reference)==REFERENCE_SHA,'local full1000 reference path/hash differs')
    protected={str(p):sha(p) for p in [root/n for n in context['members']]+[root/'checkpoint.json',Path(args.archive_receipt).resolve(),
        source/'research/v45-goal/source-freeze.json',source/'research/v45-goal/candidate-config.json',scorer_path,reference]}
    references=rows(reference)
    require(len(references)==1000,'local reference must remain the full1000 file')
    scorer=load('public_original_answer_scorer',scorer_path)
    require(Path(sys.modules['src.evaluator'].__file__).resolve()==source/'src/evaluator.py','foreign evaluator import')
    result=grade_answers(runs,questions,references,scorer)
    result.update(status='PASS_POST_EXIT_PAIRED_PUBLIC_ANSWER_ANALYSIS',question_count=1000,arm_names=list(ARMS),exposure=audits,
        record_sha256_by_id=record_hashes,reference_sha256=REFERENCE_SHA,
        tokens={arm:{k:audits[arm][k] for k in ('selector','planner')} for arm in ARMS},
        limits=['Previously observed public set; local user-reference accuracy is not a new official competition score.',
            'Both concurrent arms use16 workers; original planner SDK retry policy is unchanged, logical planner calls are journaled.',
            'Correct individual samples can still end in final abstention under original voting.'])
    require({str(p):sha(p) for p in map(Path,protected)}==protected and tree_hashes(source/'src')==context['source_files'],'analysis input/source drift')
    out.mkdir(parents=True)
    def write(name,value):(out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    write('ANALYSIS.json',result)
    compact={k:v for k,v in result.items() if k not in {'details','samples','record_sha256_by_id','exposure','score_changed_ids'}}
    compact['by_business_cost_exposure']={a:audits[a]['by_business'] for a in ARMS}
    compact['example_rows']={a:audits[a]['example_rows'] for a in ARMS}
    write('SUMMARY.json',compact)
    write('MANIFEST.json',dict(source_freeze_sha256=SOURCE_SHA,configuration_sha256=CONFIG_SHA,
        actual_worker_exit_sha256=sha(root/'worker-exit.json'),protected_inputs=protected,
        outputs_sha256={n:sha(out/n) for n in ('ANALYSIS.json','SUMMARY.json')},model_calls=0))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('artifact-root','source','archive-receipt','references','out'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--scorer',type=Path)
    result=analyze(parser.parse_args());print(json.dumps({k:result[k] for k in ('status','question_count','PA_delta','transitions')}))
