"""Post-terminal evaluation only; exact official scorer, selected DEV labels only."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,importlib.util,json,re,sys
ROOT=Path(__file__).resolve().parents[5]
BASE=ROOT/'research/goal096'
RUN=BASE/'runs/v53-structural-r2'
OUT=Path(__file__).parent

def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
    verification=RUN/'bank-terminal-review/VERIFICATION.json'
    proof=json.loads(verification.read_text())
    # Root independently binds the verifier's actual PASS before touching labels.
    assert proof['status']=='independently_verified_blind_DEV24_terminal' and proof['clean_terminal_claim'] is True
    assert all(proof['conditions'].values()) and proof['verifier_sha256']=='3d393b15b03ffcca8a71c7d862e27032d7bcfbe5ae7ef1ec84d048d9e88df31d'
    assert all(sha(RUN/'bank-terminal-files'/n)==h for n,h in proof['terminal_files'].items())
    complete=json.loads((RUN/'bank-terminal-files/INFERENCE_COMPLETE.json').read_text())
    assert complete['n']==24 and complete['strict_journal_verified'] and complete['frozen_artifacts_unchanged']
    assert complete['run_id']=='db22d4ff7f98cd04e352e05fd3d88981b35602205831e0125c5384e5e43a2e2f'
    answers=ROOT/'data/train/answers.jsonl'
    assert sha(answers)=='0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
    qpath=BASE/'runs/v53-research/dev24/questions.jsonl';assert sha(qpath)=='346cba6313e55dee6c97ea148a9461eb0ee613731b3dc12d9ae8a2a1e11a97ae'
    questions=[json.loads(x) for x in qpath.read_text().splitlines()];ids={q['id'] for q in questions}
    selected=[];headers=0;pattern=re.compile(rb'^\s*\{\s*"id"\s*:\s*"([^"\\]+)"\s*,')
    with answers.open('rb') as f:
        for line in f:
            if not line.strip():continue
            match=pattern.match(line);assert match,'official label metadata shape changed';headers+=1
            if match[1].decode('ascii') in ids:selected.append(json.loads(line))
    assert headers==3000 and len(selected)==24 and {r['id'] for r in selected}==ids
    frozen=BASE/'candidate-v53-structural-r2'
    sys.path.insert(0,str(frozen))
    spec=importlib.util.spec_from_file_location('unchanged_official_score',frozen/'scripts/score_public.py')
    scorer=importlib.util.module_from_spec(spec);spec.loader.exec_module(scorer)
    import src.evaluator as evaluator
    assert sha(Path(evaluator.__file__))=='957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
    rows=scorer.read_jsonl(RUN/'bank-terminal-files/records.jsonl')
    result=scorer.compare(rows,selected,questions,scope='all')
    # Retain exact full score privately; keep answers outside inference and Git.
    (OUT/'OFFICIAL_SCORE.private.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    selection=json.loads((BASE/'runs/v53-research/dev24/QUESTION_FREEZE.json').read_text())
    audited=set(selection['audited_ids']);controls=set(selection['control_ids_in_hash_order'])
    strata={name:scorer.metrics([d['score'] for d in result['details'] if d['id'] in group]) for name,group in [('historical_error12',audited),('metadata_selected_control12',controls)]}
    summary={'status':'post_terminal_DEV24_score_using_unchanged_official_evaluator','created_utc':datetime.now(timezone.utc).isoformat(),'run_id':complete['run_id'],'source_freeze_sha256':complete['source_freeze_sha256'],'all':result['all'],'strata':strata,'by_business':result['by_business'],'by_type':result['by_type'],'score_details':[{'id':d['id'],'score':d['score'],'reference_type':d['reference_type'],'prediction_type':d['prediction_type']} for d in result['details']],'reference_sha256':sha(answers),'reference_rows_header_inspected':headers,'reference_bodies_decoded':24,'unselected_reference_bodies_decoded':0,'questions_sha256':sha(qpath),'terminal_verification_sha256':sha(verification),'scorer_sha256':sha(frozen/'scripts/score_public.py'),'evaluator_sha256':sha(Path(evaluator.__file__)),'full_private_score_sha256':sha(OUT/'OFFICIAL_SCORE.private.json'),'inference_reference_access':False,'optimizer_updates':0,'new_QA_rows':0,'public_PA_measured':False,'population_accuracy_claim':False,'comparison_limits':'Historically enriched DEV cohort; controls selected by metadata hash, not untouched holdout. HistoricalV45 results are not a matched fresh run.','selected_best_public':{'candidate':'V45','PA':0.931}}
    (OUT/'SUMMARY.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps({'all':summary['all'],'strata':strata,'public_PA_measured':False,'population_accuracy_claim':False}))
if __name__=='__main__':main()
