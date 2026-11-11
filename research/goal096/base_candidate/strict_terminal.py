#!/usr/bin/env python3
"""External V50 acceptance gate: verify terminal journals, never read reference answers."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


SOURCE_FREEZE='064edd8f2f7d76ad92713e89a6c6d1bfe8d78da902f13223286dc566696567b0'
QUESTIONS_SHA='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
CONFIG_SHA='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
CORPUS='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
REVISION='43c9d014b231474fa7212dbb48a762566c2b255d'
MODEL='gemma-43c9d014b231-43c9d014b231'
REMOTE='/marimo/zaic26-v50/research/v50-goal/'
FIELDS=('id','business_id','question','as_of_date')
FORBIDDEN={'gold','correct','score','reference','expected_answer'}
FILES={'records.run.json','records.jsonl','attempt-records.jsonl','metrics.json','evaluation.json',
       'evaluation-oracle-freeze.json','submission.jsonl','frozen-artifacts.before.json','frozen-artifacts.after.json'}


def require(value,reason):
    if not value:raise ValueError(reason)


def sha(path):
    path=Path(path);require(path.is_file() and not path.is_symlink(),'regular_file_required')
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def read(path):return json.loads(Path(path).read_text())
def rows(path):return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
def context(row):return {key:row.get(key) for key in FIELDS}


def retryable(row):
    return bool(row.get('retryable') or row.get('status') in {'prepare_failed','solve_failed','llm_error'}
                or any(s.get('status')=='llm_error' for s in row.get('samples',[])))


def verify(run,questions,pins,pins_sha256,frozen_root):
    run,questions,pins,frozen_root=map(Path,(run,questions,pins,frozen_root))
    require(sha(pins)==pins_sha256,'external_terminal_pins')
    pins=read(pins)
    require(set(pins)=={'run_id','source_freeze_sha256','preflight_sha256','files'}
            and pins['source_freeze_sha256']==SOURCE_FREEZE and set(pins['files'])==FILES,'terminal_pin_inventory')
    for name,pin in pins['files'].items():require(sha(run/name)==pin,'terminal_file_pin:'+name)
    metrics=read(run/'metrics.json')
    require(metrics.get('n')==metrics.get('expected_questions')==1000
            and metrics.get('all_terminal_noninfra') is True and metrics.get('inference_reference_blind') is True
            and metrics.get('frozen_artifacts_unchanged') is True
            and metrics.get('infrastructure_record_ids')==[],'terminal1000_claim_required')
    research=frozen_root/'research/v50-goal'
    require(sha(research/'source-freeze.json')==SOURCE_FREEZE,'frozen_source_identity')
    freeze=read(research/'source-freeze.json')
    for name,pin in freeze.items():require(sha(frozen_root/name)==pin,'frozen_payload_pin:'+name)
    manifest=read(run/'records.run.json');run_id=pins['run_id']
    require(manifest.get('run_id')==metrics.get('run_id')==run_id
            ==digest({k:v for k,v in manifest.items() if k!='run_id'})
            and metrics.get('manifest_sha256')==pins['files']['records.run.json'],'run_manifest_identity')
    full=manifest['full_public'];fixed=full['frozen_artifacts']['fixed']
    require(fixed.get(REMOTE+'source-freeze.json')==SOURCE_FREEZE
            and full['frozen_artifacts']['source']=={n:h for n,h in freeze.items() if n.startswith('src/')}
            and full.get('reference_used_only_after_all_terminal') is True,'frozen_source_identity')
    require(sha(research/'candidate-config.json')==fixed.get(REMOTE+'candidate-config.json')==CONFIG_SHA
            and manifest['config']==metrics['config']==read(research/'candidate-config.json')
            and manifest.get('examples')==CORPUS,'frozen_config')
    model=manifest['model'];card=model['served']
    require(model.get('requested')==card.get('id')==MODEL and card.get('root')=='google/gemma-4-12B-it'
            and card.get('parent') is None and model.get('revision')==model.get('tokenizer_revision')==REVISION,
            'base_identity')
    retries=full.get('infra_retry_passes')
    require(type(retries) is int and 0<=retries<=2,'infrastructure_retry_budget')
    require(sha(questions)==QUESTIONS_SHA,'official_questions_pin')
    official=rows(questions);ids=[q['id'] for q in official]
    require(len(ids)==len(set(ids))==1000 and len({q['business_id'] for q in official})==14,'official1000_required')
    expected={q['id']:context(q) for q in official}
    hashes={qid:digest(q) for qid,q in expected.items()}
    require(manifest['questions']==[hashes[qid] for qid in ids],'official_question_manifest')
    history=rows(run/'attempt-records.jsonl');latest={};attempts=Counter()
    for row in history:
        require(isinstance(row,dict),'journal_record_shape')
        qid=row.get('id')
        require(qid in expected and context(row)==expected[qid],'journal_context')
        require(row.get('run_id')==run_id and row.get('data_version')=='8:37'
                and row.get('question_hash')==hashes[qid],'journal_identity')
        require(not FORBIDDEN & row.keys(),'journal_reference_contamination')
        require(qid not in latest or retryable(latest[qid]),'terminal_question_retried')
        attempts[qid]+=1
        require(attempts[qid]<=retries+1,'infrastructure_retry_budget')
        latest[qid]=row
    require(set(latest)==set(ids) and not any(retryable(row) for row in latest.values()),'unique_terminal1000_required')
    canonical=rows(run/'records.jsonl')
    require(len(canonical)==1000 and [digest(r) for r in canonical]==[digest(latest[qid]) for qid in ids],
            'canonical_journal_drift')
    require(metrics.get('records_sha256')==pins['files']['records.jsonl']
            and metrics.get('submission_sha256')==pins['files']['submission.jsonl']
            and metrics.get('record_attempts')==len(history)
            and metrics.get('historical_infrastructure_records')==sum(retryable(r) for r in history),'terminal_count_pins')
    for name,pin in pins['files'].items():require(sha(run/name)==pin,'terminal_changed_during_check')
    return dict(status='strict_terminal_journal_verified',n=1000,run_id=run_id,journal_records=len(history),
        infrastructure_records=sum(retryable(r) for r in history),maximum_records_per_question=max(attempts.values()),
        terminal_retry_rejected=True,canonical_matches_unique_terminal_journal=True,official_order_verified=True,
        source_freeze_sha256=SOURCE_FREEZE,config_sha256=CONFIG_SHA,questions_sha256=QUESTIONS_SHA,
        reviewed_terminal_pins_sha256=pins_sha256,terminal_file_pins=pins['files'],checker_sha256=sha(__file__),
        reference_contents_parsed=False,PA_computed=False,model_calls=0)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['run','questions','pins','frozen-root','output']:parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--pins-sha256',required=True);args=parser.parse_args()
    require(not args.output.exists() and not args.output.is_symlink(),'preserving_existing_verification')
    result=verify(args.run,args.questions,args.pins,args.pins_sha256,args.frozen_root)
    with args.output.open('x') as stream:stream.write(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,sort_keys=True))
