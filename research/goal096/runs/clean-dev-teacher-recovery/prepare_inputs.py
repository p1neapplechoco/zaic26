"""Freeze DEV input fields and a train-only view of unchanged R0; no targets."""
from collections import Counter, defaultdict
import hashlib
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
SOURCE=ROOT/'research/goal096/candidate-v56-grounding'
TRACE=ROOT/'research/goal096/runs/v45/train-terminal-root-reextract-2e7c84f5f4c744f39e1f8f42acce6b46'
OUTPUT=HERE/'frozen-inputs-v1'
KEYS={'id','business_id','question','as_of_date'}
S=importlib.util.spec_from_file_location('recovery_spans',HERE/'json_spans.py')
spans=importlib.util.module_from_spec(S);S.loader.exec_module(spans)


def require(test,message):
    if not test:raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def context(row):return digest([row['business_id'],row['question'],row['as_of_date']])


def project_questions(lines,dev,holdout):
    result=[];counts=Counter();seen=set()
    for text in lines:
        header={}
        for key,value in spans.members(text):
            if key in {'id','business_id'}:
                require(key not in header,'duplicate identity key');header[key]=json.loads(value)
            if len(header)==2:break
        require(set(header)=={'id','business_id'} and all(isinstance(v,str) and v for v in header.values()),'identity required')
        require(header['id'] not in seen,'duplicate question identity');seen.add(header['id'])
        if header['business_id'] in holdout:
            counts['HOLDOUT_bodies_opaque']+=1;continue
        require(header['business_id'] in dev,'foreign question business')
        pairs=list(spans.members(text));require(len(pairs)==len({k for k,v in pairs}),'duplicate DEV root key')
        row={key:json.loads(value) for key,value in pairs if key in KEYS}
        require(set(row)==KEYS and all(isinstance(v,str) and v for v in row.values()),'complete question-only fields required')
        require(all(row[k]==v for k,v in header.items()),'identity projection mismatch')
        result.append(row);counts['DEV_inputs_projected']+=1
    return result,dict(counts)


def context_ids(rows):
    groups=defaultdict(set)
    for row in rows:groups[context(row)].add(row['id'])
    return groups


def make_universe(rows,train,validation,protected):
    groups=context_ids(rows);manifest=[];eligible=[]
    for row in sorted(rows,key=lambda q:q['id']):
        fold='train' if row['business_id'] in train else 'validation'
        require(row['business_id'] in train|validation,'foreign DEV business')
        if fold=='train' and row['id'] in protected:continue
        denied=fold=='train' and bool(groups[context(row)]&protected)
        manifest.append(dict(id=row['id'],business_id=row['business_id'],fold=fold,question_sha256=digest(row),
            context_sha256=context(row),training_allowed=fold=='train' and not denied,
            protected_ID=row['id'] in protected,protected_context_copy=denied))
        if not denied:eligible.append(row)
    return manifest,eligible


def make_view(lines,train,questions,protected):
    groups=context_ids(questions);retained=[];audit=[]
    for index,text in enumerate(lines):
        biz=spans.value(text,'business_id')
        record=dict(original_row_index=index,original_line_sha256=hashlib.sha256(text.encode()).hexdigest(),business_id=biz)
        if biz not in train:record['reason']='outside_train_businesses'
        else:
            # Read only permitted train context before decoding its existing plan.
            ctx={k:spans.value(text,k) for k in ('business_id','question','as_of_date')}
            ids=groups.get(context(ctx),set());record.update(context_sha256=context(ctx),matched_DEV_ids=sorted(ids))
            if not ids:record['reason']='unmapped_DEV_context'
            elif ids&protected:record['reason']='protected_context'
            else:
                row=json.loads(text);require(set(row)=={'business_id','question','as_of_date','plan'},'unexpected R0 row shape')
                record.update(reason='retained',view_row_index=len(retained),row_digest=digest(row));retained.append(text)
        audit.append(record)
    return retained,audit


def main():
    require(not OUTPUT.exists(),'fresh frozen view path required')
    contract=HERE/'PIN_CONTRACT.json';pin=json.loads(contract.read_bytes())
    files={contract:'8507e053f5be6326c12f9bdbfb959521237dec6ecd32e913dccbf90134e9b62b',
        HERE/'UNIVERSES.json':pin['split']['universe_metadata_sha256'],
        ROOT/pin['split']['path']:pin['split']['sha256'],HERE/'STUDY_CONFIG.proposed.json':pin['configuration']['proposed_sha256'],
        SOURCE/'research/v56-goal/source-freeze.json':pin['source']['freeze_sha256'],
        SOURCE/'src/plan/splits.json':pin['split']['frozen_official_splits_sha256'],
        SOURCE/pin['base_corpus']['path']:pin['base_corpus']['sha256'],
        TRACE/'records.jsonl':'bd336eec550b0cf1230fb368c6e8cd58584e309f4a081557373bd65d5ba49546'}
    for spec in pin['split']['protected_lists'].values():files[ROOT/spec['path']]=spec['sha256']
    require(all(sha(path)==expected for path,expected in files.items()),'input pin mismatch')
    official=json.loads((SOURCE/'src/plan/splits.json').read_bytes());dev=set(official['dev']);hold=set(official['holdout'])
    with (TRACE/'records.jsonl').open() as stream:questions,boundary=project_questions(stream,dev,hold)
    require(boundary=={'DEV_inputs_projected':1897,'HOLDOUT_bodies_opaque':1103},'complete DEV boundary')
    protected=set()
    for label,spec in pin['split']['protected_lists'].items():
        item=json.loads((ROOT/spec['path']).read_bytes());ids=item['question_ids' if label=='eval94' else 'ordered_ids']
        require(len(ids)==spec['n'] and digest(sorted(ids))==spec['ID_set_sha256'],'protected ID inventory');protected.update(ids)
    train=set(pin['split']['train_businesses']);val=set(pin['split']['validation_businesses'])
    require(len(train)==16 and len(val)==4 and not train&val and train|val==dev,'business partition')
    manifest,eligible=make_universe(questions,train,val,protected)
    require(Counter(q['fold'] for q in manifest)=={'train':1414,'validation':394},'complete unfiltered universe')
    corpus=SOURCE/pin['base_corpus']['path']
    with corpus.open() as stream:view,audit=make_view(stream,train,questions,protected)
    require(len(audit)==238 and view,'base corpus inventory or empty view')
    pilot=[]
    for fold in ('train','validation'):
        ids={q['id'] for q in manifest if q['fold']==fold and (fold=='validation' or q['training_allowed'])}
        pilot.extend(sorted(ids)[:2])
    OUTPUT.mkdir()
    (OUTPUT/'questions.jsonl').write_text(''.join(json.dumps(q,ensure_ascii=False)+'\n' for q in eligible))
    (OUTPUT/'examples.jsonl').write_text(''.join(view))
    report=dict(status='frozen_DEV_inputs_and_R0_view_no_targets',rows=manifest,all_original_DEV=1897,
        train_original_before_protected=1503,train_after_protected_ID_exclusion=1414,validation_all_original=394,
        train_additional_protected_context_copy_exclusions=sum(q['protected_context_copy'] for q in manifest),
        questions_available=len(eligible),view_base_rows=238,view_rows=len(view),view_audit=audit,
        view_exclusion_counts=dict(Counter(q['reason'] for q in audit)),pilot_ids=pilot,
        boundary=boundary,model_native_executor_scorer_or_tokenizer_calls=0,new_targets=0)
    for name in ('questions.jsonl','examples.jsonl'):report[name+'_sha256']=sha(OUTPUT/name)
    (OUTPUT/'MANIFEST.json').write_text(json.dumps(report,indent=2)+'\n')
    require(all(sha(path)==expected for path,expected in files.items()),'input mutation after freeze')
    provenance=dict(inputs={str(path.relative_to(ROOT)):expected for path,expected in files.items()},
        files={name:sha(OUTPUT/name) for name in ('MANIFEST.json','questions.jsonl','examples.jsonl')},
        prepare_tool_sha256=sha(Path(__file__)),span_helper_sha256=sha(HERE/'json_spans.py'),inputs_unchanged=True)
    (OUTPUT/'PROVENANCE.json').write_text(json.dumps(provenance,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in {'rows','view_audit','pilot_ids'}}))


if __name__=='__main__':main()
