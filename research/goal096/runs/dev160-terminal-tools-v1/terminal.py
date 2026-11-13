"""Offline DEV160 closure before selected-only grading. No network/native actions."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import tarfile
from types import SimpleNamespace

ARMS=('repair_context_only','repair_context_and_source_inspection','repair_context_no_thinking')
BINDING_SHA='2e9bd94c93846df8d1490a3aef3faba56e6e2ccfb67347bc29ee2236d4478104'
COHORT_SHA='2fbaded0a820b74cb1e6a5c785669932279f704c94ae8ed792acd2bf2261f7c9'
SOURCE_SHA='c578eb6fd117d9b4d0804e09b064df4c359a47e23e78386a3e7ad809a00663b0'
FULL_SHA='a2f117f2ba9a72ce243474227d5e1208c1c17302612d322a9dcfdd804a04c129'
PREP_SHA='c2930a2c52b637ce8e66f2a46ec8e2456327e52ff063b819688df31bd1e6cce1'
MODEL_SHA='a00b3ada43390b9948460cfe5e8ae2a36596a9f3d6572ba26ce3decceb1aa2d1'
DRIVER_SHA='d7950b478f77fff2f69695b588c96f293b94180d9d3e6788aa8526b6f3f9465c'
CONTROLLER_SHA='71e146c2c268be16c823057f3b61ab803f1a17cfaa0ac62ee06ca7b58d92dabc'
EVALUATOR_SHA='957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
GUARD_SHA='ded81ddfd27844073dfbf4711012d973cd71e021906455650b99052a38d4ca3d'
SPANS_SHA='2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05'
REFERENCE_SHA='0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
KEYS={'id','business_id','question','as_of_date'}
HERE=Path(__file__).resolve().parent


def require(value,reason):
    if not value:raise ValueError(reason)
def rawsha(raw):return hashlib.sha256(raw).hexdigest()
def sha(path):
    path=Path(path);require(path.is_file() and not any(p.is_symlink() for p in (path,*path.parents)),'regular pinned input')
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def digest(value):return rawsha(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str).encode())
def integer(value):return type(value) is int and value>=0
def finite(value):
    if isinstance(value,float):require(math.isfinite(value),'nonfinite JSON')
    if isinstance(value,dict):
        for child in value.values():finite(child)
    if isinstance(value,list):
        for child in value:finite(child)
def decode(raw):
    value=json.loads(raw);finite(value);return value
def module(raw,pin,name):
    require(rawsha(raw)==pin,'unchanged helper/evaluator pin')
    scope={'__name__':'offline_'+name,'__file__':name};exec(compile(raw,name,'exec'),scope)
    return SimpleNamespace(**scope)
def rows(stream):
    result=[]
    for line in stream:
        require(line.endswith(b'\n') and line.strip(),'complete committed JSONL row')
        value=decode(line);require(isinstance(value,dict),'JSONL object');result.append(value)
    return result


def telemetry(records,result,child):
    attempts=[a for r in records for s in r.get('samples',[]) for a in s.get('attempts',[])]
    require(result['model_calls']==len(attempts),'recorded generation count')
    summary={'generation_attempts':len(attempts),'cutoffs':sum(a.get('finish_reason')=='length' for a in attempts),
        'missing_finish_reason':sum(not isinstance(a.get('finish_reason'),str) for a in attempts),
        'driver_wall_s':result['wall_s'],'child_wall_s':(datetime.fromisoformat(child['finished_utc'])-datetime.fromisoformat(child['started_utc'])).total_seconds()}
    for field in ['prompt','completion']:
        values=[a.get(field+'_tokens') for a in attempts];known=[v for v in values if integer(v)]
        summary['known_'+field+'_tokens']=sum(known);summary['missing_'+field+'_usage']=len(values)-len(known)
    summaries=[r.get('source_inspection') for r in records]
    summary['inspection_statuses']=dict(Counter(v.get('status','unknown') if isinstance(v,dict) else 'disabled' for v in summaries))
    summary['inspection_known_totals']={};summary['inspection_fields_present']={}
    for field in ['eligible_failures','collection_attempts','attached_batches','token_counter_calls','added_tokens','source_bytes_read','source_files_read','source_read_operations','records_scanned','token_counter_time_s']:
        values=[v[field] for v in summaries if isinstance(v,dict) and field in v]
        require(all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in values),'typed inspection counter')
        summary['inspection_known_totals'][field]=sum(values);summary['inspection_fields_present'][field]=len(values)
    for field in ['unsupported_formats','limitations','selection']:
        counts=Counter()
        for value in summaries:
            if not isinstance(value,dict):continue
            item=value.get(field)
            if isinstance(item,dict):counts.update(item)
            elif isinstance(item,list):counts.update(item)
            elif isinstance(item,str):counts[item]+=1
        summary['inspection_'+field]=dict(counts)
    summary['inspection_attempt_statuses']=dict(Counter(a['source_inspection'].get('status','unknown') for a in attempts if isinstance(a.get('source_inspection'),dict)))
    return summary


def close(bundle,checkpoint,checkpoint_sha,preparation,model_proof):
    """Return validated predictions only after complete durable three-arm closure."""
    inputs={str(p):sha(p) for p in map(Path,[bundle,checkpoint,preparation,model_proof])}
    require(inputs[str(Path(checkpoint))]==checkpoint_sha,'checkpoint receipt pin')
    backup=decode(Path(checkpoint).read_bytes());saved=backup.get('files',{}).get(Path(bundle).name,{})
    require(backup.get('status')=='uploaded_and_download_verified' and backup.get('private') is True
        and backup.get('all_files_redownloaded_and_sha256_verified') is True
        and isinstance(backup.get('revision'),str) and len(backup['revision'])==40,'durable private checkpoint required')
    require(saved.get('sha256')==inputs[str(Path(bundle))] and saved.get('bytes')==Path(bundle).stat().st_size,'exact durable terminal bundle')
    require(inputs[str(Path(preparation))]==PREP_SHA and inputs[str(Path(model_proof))]==MODEL_SHA,'actual preparation/model proof pins')
    prep=decode(Path(preparation).read_bytes());model=decode(Path(model_proof).read_bytes())
    require(prep['source_freeze_sha256']==SOURCE_SHA and prep['full_gate_sha256']==FULL_SHA,'same actual native preparation')
    predictions={};stats={};common_snapshot=common_runtime=common_model=common_config=None;children=set()
    with tarfile.open(bundle) as archive:
        members=archive.getmembers();names=[m.name for m in members]
        require(len(names)==len(set(names)) and all(m.isfile() for m in members),'unique regular bundle members')
        require(all(not PurePosixPath(n).is_absolute() and '..' not in PurePosixPath(n).parts and PurePosixPath(n).name not in {'answers.jsonl','scored.jsonl'} for n in names),'uncontaminated terminal bundle')
        def raw(name):return archive.extractfile(name).read()
        def data(name):return decode(raw(name))
        def lines(name):return rows(archive.extractfile(name))
        require(rawsha(raw('BINDING.json'))==BINDING_SHA and rawsha(raw('COHORT.json'))==COHORT_SHA,'preregistered binding/cohort')
        require(rawsha(raw('controller.py'))==CONTROLLER_SHA and rawsha(raw('tools/driver.py'))==DRIVER_SHA,'reviewed controller/driver')
        guard=module(raw('tools/train_guard.py'),GUARD_SHA,'guard')
        binding=data('BINDING.json');cohort=data('COHORT.json');native=binding['native_root']
        require(cohort['selected']==160 and cohort['selected_businesses']==20 and cohort['all_headers']==3000,'fixed DEV160 population')
        require(len(cohort['rows'])==160 and len({r['id'] for r in cohort['rows']})==160,'unique frozen cohort')
        require(set(binding['configs'])==set(ARMS),'exact registered arms')
        root=data('ROOT_INFERENCE_LAUNCH.json');poll=data('ROOT_INFERENCE_POLL.json');complete=data('control/inference/COMPLETE.json')
        require(poll['status']=='ACTUAL_OWNED_INFERENCE_CONTROLLER_EXIT_ZERO' and type(poll['returncode']) is int and poll['returncode']==0
            and poll['pid']==root['pid']==root['pgid'] and poll['start_ticks']==root['start_ticks']>0
            and poll['root_launch_sha256']==rawsha(raw('ROOT_INFERENCE_LAUNCH.json')),'actual owned controller exit')
        require(root['binding_sha256']==BINDING_SHA and root['controller_sha256']==CONTROLLER_SHA and root['reference_supplied'] is False
            and root['selected_per_arm']==160 and root['arms']==3 and root['argv'][-2:]==[native+'/controller.py','inference'],'controller launch binding')
        require(complete['status']=='ACTUAL_ALL_THREE_CHILDREN_EXIT_ZERO' and complete['mode']=='inference' and complete['arms']==list(ARMS),'three actual children complete')
        questions=None
        for arm in ARMS:
            out='out/inference/'+arm+'/';control='control/inference/'+arm+'/'
            launch=data(control+'LAUNCH.json');child=data(control+'RESULT.json');result=data(out+'RESULT.json')
            require(all(child[k]==v for k,v in launch.items()) and type(child['returncode']) is int and child['returncode']==0,'actual child exit')
            require(launch['arm']==arm and launch['mode']=='inference' and launch['binding_sha256']==BINDING_SHA and launch['driver_sha256']==DRIVER_SHA
                and launch['pgid']==root['pgid'] and integer(launch['pid']) and launch['pid']>1 and integer(launch['start_ticks']) and launch['start_ticks']>0,'child identity')
            require(launch['pid'] not in children,'distinct child');children.add(launch['pid'])
            require(child['stdout_sha256']==rawsha(raw(control+'stdout')) and child['stderr_sha256']==rawsha(raw(control+'stderr')) and child['result_sha256']==rawsha(raw(out+'RESULT.json')),'child receipt hashes')
            require(result['status']==child['status']=='COMPLETE_UNSCORED_DEV160' and result['arm']==arm and result['mode']=='inference'
                and result['selected']==result['completed']==160 and result['protected_unchanged'] is True
                and result['reference_supplied_to_pipeline'] is False and result['whole_question_infrastructure_retries']==0,'complete unscored arm')
            require([rawsha(line) for line in raw(out+'questions.jsonl').splitlines()]==[r['raw_row_sha256'] for r in cohort['rows']],'original question row bytes')
            qs=lines(out+'questions.jsonl');require(len(qs)==160 and all(set(q)==KEYS and all(isinstance(v,str) and v for v in q.values()) for q in qs),'original question snapshots')
            require([(q['id'],q['business_id']) for q in qs]==[(r['id'],r['business_id']) for r in cohort['rows']]
                and Counter(q['business_id'] for q in qs)==Counter({b:8 for b in {q['business_id'] for q in qs}}) and len({q['business_id'] for q in qs})==20,'exact ordered cohort')
            require(questions is None or questions==qs,'same immutable question values');questions=qs
            identity=data(out+'records.run.json');run_id=identity['run_id']
            require(digest({k:v for k,v in identity.items() if k!='run_id'})==run_id==result['run_id'],'stable run identity')
            require(identity['questions']==[digest(q) for q in qs] and identity['business_ids']==sorted({q['business_id'] for q in qs}),'identity population')
            cfg=data('tools/configs/'+arm+'.json')
            require(rawsha(raw('tools/configs/'+arm+'.json'))==binding['protected_files'][binding['configs'][arm]] and all(identity['config'].get(k)==v for k,v in cfg.items()),'exact bound config')
            normalized={**identity['config'],'thinking':True,'repair_source_inspection':False}
            require(common_config is None or common_config==normalized,'paired config factors only');common_config=normalized
            require(identity['config']['repair_source_inspection']==(arm==ARMS[1]) and identity['config']['thinking']==(arm!=ARMS[2]),'registered factors')
            before=data(out+'frozen-before.json');after=data(out+'frozen-after.json')
            require(before==after and (common_snapshot is None or before==common_snapshot),'unchanged before/after/cross-arm context');common_snapshot=before
            require(len(before['source'])==60 and rawsha((json.dumps(before['source'],sort_keys=True,indent=2)+'\n').encode())==SOURCE_SHA,'exact source60')
            require(before['prepared_root']==binding['work'] and before['prepared']==prep['prepared_files'] and len(before['prepared'])==120,'actual cold prepared bytes')
            active={q['business_id'] for q in qs}
            selected_inputs={n:h for n,h in prep['raw_inputs_sha256'].items() if n in {'rulebook.md','calendar.csv'} or n.startswith('data/') and PurePosixPath(n).parts[1] in active}
            require(before['source_inputs']=={binding['split']+'/'+n:h for n,h in selected_inputs.items()},'actual selected raw source bytes')
            require(len(identity['source_files'])==len(selected_inputs) and dict(identity['source_files'])==selected_inputs,'identity raw source join')
            implementation={n.removeprefix('src/'):h for n,h in before['source'].items()}
            require(len(identity['implementation'])==60 and dict(identity['implementation'])==implementation,'identity implementation join')
            expected_fixed={**binding['protected_files'],native+'/BINDING.json':BINDING_SHA,binding['split']+'/questions.jsonl':cohort['question_file_sha256']}
            require(before['fixed']==expected_fixed and before['fixed'][binding['source_map']]==SOURCE_SHA and before['fixed'][binding['full_gate']]==FULL_SHA
                and before['fixed'][binding['preparation']]==PREP_SHA,'all protected source/model/cohort/config pins')
            runtime=data(out+'runtime-before.json')['stable'];require(runtime==data(out+'runtime-after.json')['stable'] and (common_runtime is None or runtime==common_runtime),'same stable runtime');common_runtime=runtime
            require(identity['pilot']=={'arm':arm,'binding_sha256':BINDING_SHA,'cohort_sha256':COHORT_SHA,'workers':32,'infrastructure_retries':0,'runtime':runtime,'protected_snapshot_sha256':digest(before)},'pilot identity binding')
            local_files=identity['model']['local_files'];require(dict(local_files)=={n:v['sha256'] for n,v in model['files'].items()} and len(local_files)==7,'same seven model files')
            require(common_model is None or common_model==identity['model'],'same model identity');common_model=identity['model']
            require(result['records_sha256']==rawsha(raw(out+'records.jsonl')) and result['submission_sha256']==rawsha(raw(out+'submission.jsonl')),'terminal hashes')
            journal=lines(out+'records.jsonl');records,attempts=guard.strict_records(journal,qs,run_id,0)
            require(set(records)=={q['id'] for q in qs} and len(journal)==160 and all(v==1 for v in attempts.values()),'full unique terminal journal')
            require(not any(guard.infrastructure_failure(r) or r.get('retryable') or r['status'] in {'prepare_failed','inference_error'} for r in records.values()),'no infrastructure/exclusions')
            submission=lines(out+'submission.jsonl');expected=[{'id':q['id'],**(records[q['id']]['prediction'] or {'type':'abstain'})} for q in qs]
            require(submission==expected,'submission must preserve exact terminal predictions')
            predictions[arm]=submission;stats[arm]=telemetry(journal,result,child)
    require(all(sha(Path(p))==h for p,h in inputs.items()),'terminal inputs changed during closure')
    return dict(questions=questions,predictions=predictions,telemetry=stats,inputs=inputs,bundle_sha256=inputs[str(Path(bundle))])


def selected_references(path,questions,spans):
    require(sha(path)==REFERENCE_SHA,'unchanged TRAIN reference')
    wanted={q['id'] for q in questions};seen=set();selected={}
    with Path(path).open('rb') as stream:
        for line in stream:
            text=line.decode('utf-8').strip()
            if not text:continue
            require(text.startswith('{') and spans.end(text,0)==len(text),'whole reference object')
            pairs=list(spans.members(text));values=dict(pairs);require(len(values)==len(pairs) and 'id' in values,'reference header')
            qid=json.loads(values['id']);require(isinstance(qid,str) and qid and qid not in seen,'unique reference header');seen.add(qid)
            if qid in wanted:selected[qid]=decode(text)
    require(len(seen)==3000 and set(selected)==wanted,'complete selected reference population')
    return selected


def metrics(values):
    counts=Counter(values);return dict(n=len(values),correct=counts[1],wrong=counts[-1],abstain=counts[0],PA=round(sum(values)/len(values),6))


def run(bundle,checkpoint,checkpoint_sha,preparation,model_proof,reference,out,evaluator=None):
    require(not Path(out).exists(),'fresh grading output required')
    closed=close(bundle,checkpoint,checkpoint_sha,preparation,model_proof)
    evaluator=Path(evaluator) if evaluator else HERE.parents[3]/'src/evaluator.py'
    scorer=module(evaluator.read_bytes(),EVALUATOR_SHA,'evaluator')
    with tarfile.open(bundle) as archive:spans=module(archive.extractfile('tools/json_spans.py').read(),SPANS_SHA,'spans')
    require(all(sha(Path(p))==h for p,h in closed['inputs'].items()),'checkpoint changed before labels')
    refs=selected_references(reference,closed['questions'],spans)
    arms={};signed={}
    for arm,predictions in closed['predictions'].items():
        by_business=defaultdict(list);by_type=defaultdict(list);scores={}
        for q,pred in zip(closed['questions'],predictions):
            ref=refs[q['id']];require(scorer.score_single_prediction(ref,ref)==1,'selected reference format')
            value=scorer.score_single_prediction(pred,ref);scores[q['id']]=value;by_business[q['business_id']].append(value);by_type[ref['type']].append(value)
        signed[arm]=scores;arms[arm]=dict(all=metrics(list(scores.values())),by_business={b:metrics(v) for b,v in sorted(by_business.items())},by_type={t:metrics(v) for t,v in sorted(by_type.items())},telemetry=closed['telemetry'][arm])
    paired={}
    for i,left in enumerate(ARMS):
        for right in ARMS[i+1:]:
            changes=[signed[right][q]-signed[left][q] for q in signed[left]]
            paired[left+'__'+right]=dict(n=160,transitions=dict(Counter(str(signed[left][q])+'->'+str(signed[right][q]) for q in signed[left])),signed_delta_sum=sum(changes),PA_delta=round(sum(changes)/160,6),improved=sum(v>0 for v in changes),worsened=sum(v<0 for v in changes),unchanged=sum(v==0 for v in changes))
    require(all(sha(Path(p))==h for p,h in closed['inputs'].items()) and sha(reference)==REFERENCE_SHA,'inputs changed during grading')
    result=dict(status='COMPLETE_OFFLINE_DEV160_GRADED',arms=arms,paired=paired,signed_scores=signed,reference_selected_values_decoded=160,reference_unselected_values_decoded=0,reference_sha256=REFERENCE_SHA,evaluator_sha256=EVALUATOR_SHA,terminal_input_pins=closed['inputs'],native_model_HF_network_calls=0)
    Path(out).mkdir(parents=True);(Path(out)/'GRADING.json').write_text(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['bundle','checkpoint','preparation','model-proof','reference','out']:parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--checkpoint-sha256',required=True);parser.add_argument('--evaluator',type=Path)
    args=parser.parse_args();result=run(args.bundle,args.checkpoint,args.checkpoint_sha256,args.preparation,args.model_proof,args.reference,args.out,args.evaluator)
    print(json.dumps({'status':result['status'],'arms':{a:v['all'] for a,v in result['arms'].items()}},sort_keys=True))
