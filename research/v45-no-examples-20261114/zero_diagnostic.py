"""Reproduce saved zero-arm diagnostics offline; never changes inference inputs."""
from pathlib import Path
from collections import Counter, defaultdict
import hashlib, importlib.util, json, re, statistics

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'research/v45-no-examples-20261114'
RUN=OUT/'runs/zero-checkpoint/zero'
SOURCE=ROOT/'research/goal096/frozen-v45'
REF=ROOT/'submissions/public_test_answers_double_checked/submission.jsonl'
HIST=ROOT/'submissions/pipeline_v45_e370cafc/submission.jsonl'
QUESTIONS=ROOT/'data/public_test/questions.jsonl'
protected=[RUN/'records.jsonl',RUN/'submission.jsonl',RUN/'metrics.json',REF,HIST,QUESTIONS,OUT/'ZERO_VERIFICATION.json',Path(__file__).resolve(),OUT/'analyze.py']
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(p.read_text())
def rows(p):return [json.loads(s) for s in p.read_text().splitlines() if s.strip()]
before={str(p.relative_to(ROOT)):sha(p) for p in protected}
spec=importlib.util.spec_from_file_location('ablation_analysis',OUT/'analyze.py');helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
scorer,cfg,_=helper.load_scorer(SOURCE)
records=rows(RUN/'records.jsonl');references=rows(REF);questions=rows(QUESTIONS)
score=scorer.compare(rows(RUN/'submission.jsonl'),references,questions)
historical=scorer.compare(rows(HIST),references,questions)
assert score['all']==read(OUT/'ZERO_VERIFICATION.json')['all']==read(RUN/'evaluation.json')['all']
D={r['id']:r for r in score['details']};HD={r['id']:r for r in historical['details']};R={r['id']:r for r in records}

def stats(vals):
 vals=sorted(vals)
 def pct(p):
  x=(len(vals)-1)*p;i=int(x);return vals[i]+(vals[min(i+1,len(vals)-1)]-vals[i])*(x-i)
 return {'n':len(vals),'sum':round(sum(vals),3),'median':round(statistics.median(vals),3),'p95':round(pct(.95),3),'max':max(vals)} if vals else {'n':0}
def metric(ids):return scorer.metrics([D[i]['score'] for i in ids])
def bucket_counts(items):return dict(sorted(Counter(items).items(),key=lambda x:(-x[1],str(x[0]))))
def eligible_conflicts(attempt):return [f for f in attempt.get('intent_findings',[]) if f.get('state')=='contradiction' and (f.get('origin')!='model' or f.get('field')=='entities')]
def repair_kind(error):
 e=error.lower()
 if e.startswith('the reply was cut off'):return 'token_limit'
 if e.startswith('intent contradiction'):return 'intent_contradiction'
 if e.startswith('scope contradiction'):return 'scope_contradiction'
 if e.startswith('period required') or e.startswith('period from needs') or e.startswith('period to needs'):return 'period_schema'
 if e.startswith('item not found') or e.startswith('customer not found') or e.startswith('staff not found') or e.startswith('supplier not found'):return 'unresolved_identity'
 if e.startswith('per_day with by'):return 'unsupported_per_day_grouping'
 if e.startswith('price selector needs'):return 'incompatible_price_selectors'
 if e.startswith('quantitative plan does not consume'):return 'rating_dependency_missing'
 if e.startswith('source fact not proven absent') or e.startswith('executor unanswerable needs'):return 'absence_proof_missing'
 if e.startswith('answer does not fit type'):return 'answer_type_coercion'
 if 'unit' in e or 'conversion' in e:return 'unit_conversion_contract'
 if e.startswith('shop does not record'):return 'source_capability_missing'
 if any(t in e for t in ('json','parse','expecting value','unterminated')):return 'parse'
 return 'other_tool_or_schema_contract'

perq={};all_attempts=[];all_samples=[]
for r in records:
 attempts=[a for s in r['samples'] for a in s['attempts']];all_attempts.extend(attempts);all_samples.extend(r['samples'])
 repaired=sum(a.get('mode')!='initial' for a in attempts)
 conflicts=[f for a in attempts for f in eligible_conflicts(a)]
 repair_errors=[a['repair_error'] for a in attempts if a.get('repair_error')]
 sample_scores=[scorer.score_single_prediction(s['answer'],next(ref for ref in references if ref['id']==r['id'])) for s in r['samples']]
 perq[r['id']]={'id':r['id'],'business_id':r['business_id'],'reference_type':D[r['id']]['reference_type'],
 'score':D[r['id']]['score'],'status':r['status'],'latency_s':r['latency_s'],'sample_count':len(r['samples']),
 'logical_calls':len(attempts),'repair_calls':repaired,'repair_errors':len(repair_errors),
 'cutoff_calls':sum(a.get('finish_reason')=='length' for a in attempts),
 'completion_tokens':sum(a.get('completion_tokens') or 0 for a in attempts),
 'reasoning_tokens':sum(a.get('reasoning_tokens') or 0 for a in attempts),
 'intent_rejection_calls':sum(bool(eligible_conflicts(a)) for a in attempts),
 'scope_rejection_calls':sum(bool(a.get('scope_findings')) for a in attempts),
 'repair_categories':bucket_counts(repair_kind(e) for e in repair_errors),
 'sample_statuses':bucket_counts(s['status'] for s in r['samples']),
 'sample_correct':sum(s==1 for s in sample_scores),'sample_wrong':sum(s==-1 for s in sample_scores),
 'historical_score':HD[r['id']]['score']}

cohorts={}
for label,predicate in {
 'with_length_cutoff':lambda q:q['cutoff_calls']>0,
 'without_length_cutoff':lambda q:q['cutoff_calls']==0,
 'with_repair':lambda q:q['repair_calls']>0,
 'without_repair':lambda q:q['repair_calls']==0,
 'with_intent_rejection':lambda q:q['intent_rejection_calls']>0,
 'with_scope_rejection':lambda q:q['scope_rejection_calls']>0,
 'source_only':lambda q:q['logical_calls']==0,
 'model_attempted':lambda q:q['logical_calls']>0,
 'latency_over_300s':lambda q:q['latency_s']>300,
 'latency_over_600s':lambda q:q['latency_s']>600,
 }.items():
 qs=[q for q in perq.values() if predicate(q)]
 cohorts[label]={'score':metric([q['id'] for q in qs]),'statuses':bucket_counts(q['status'] for q in qs),
 'logical_calls':sum(q['logical_calls'] for q in qs),'completion_tokens':sum(q['completion_tokens'] for q in qs),
 'cutoff_calls':sum(q['cutoff_calls'] for q in qs),'latency_s':stats([q['latency_s'] for q in qs])}

statuses={s:metric([q['id'] for q in perq.values() if q['status']==s]) for s in sorted({q['status'] for q in perq.values()})}
repairs=[a for a in all_attempts if a.get('repair_error')]
intent=[f for a in all_attempts for f in eligible_conflicts(a)]
scope=[f for a in all_attempts for f in a.get('scope_findings',[])]
wrong=[q for q in perq.values() if q['score']==-1]
listwrong=[q for q in wrong if q['reference_type']=='list']
list_shapes=Counter()
for q in listwrong:
 d=D[q['id']];p=d['prediction'];ref=d['reference']
 if p.get('type')!='list':list_shapes['different_output_type']+=1
 else:list_shapes['same_length' if len(p['answer'])==len(ref['answer']) else 'different_length']+=1

top=sorted(perq.values(),key=lambda q:q['latency_s'],reverse=True)[:20]
result={
 'status':'ZERO_ONLY_DIAGNOSTIC_COMPLETE_CONTROL_PENDING',
 'run_id':read(RUN/'metrics.json')['run_id'],'score':score['all'],
 'by_business':score['by_business'],'by_reference_type':score['by_type'],'by_terminal_status':statuses,
 'cohorts':cohorts,
 'sample_and_call_telemetry':{
  'sample_statuses':bucket_counts(s['status'] for s in all_samples),
  'sample_attempt_histogram':bucket_counts(str(len(s['attempts'])) for s in all_samples),
  'question_samples_histogram':bucket_counts(str(q['sample_count']) for q in perq.values()),
  'question_calls_histogram':bucket_counts(str(q['logical_calls']) for q in perq.values()),
  'initial_calls':sum(a['mode']=='initial' for a in all_attempts),'repair_calls':sum(a['mode']!='initial' for a in all_attempts),
  'repair_error_calls':len(repairs),'repair_error_categories':bucket_counts(repair_kind(a['repair_error']) for a in repairs),
  'enforced_intent_rejection_calls':sum(bool(eligible_conflicts(a)) for a in all_attempts),
  'enforced_intent_contradiction_findings_by_field':bucket_counts(f['field'] for f in intent),
  'scope_rejection_calls':sum(bool(a.get('scope_findings')) for a in all_attempts),
  'scope_findings_by_field':bucket_counts(f['field'] for f in scope),
  'call_latency_s':stats([a['latency_s'] for a in all_attempts]),
  'completion_tokens':sum(a.get('completion_tokens') or 0 for a in all_attempts),
  'reasoning_tokens':sum(a.get('reasoning_tokens') or 0 for a in all_attempts),
  'cutoff_requested_token_limits':bucket_counts(str(a['requested_max_tokens']) for a in all_attempts if a.get('finish_reason')=='length'),
  'cutoff_thinking_flags':bucket_counts(str(a['thinking']) for a in all_attempts if a.get('finish_reason')=='length'),
  'cutoff_completion_token_limits':bucket_counts(str(a['completion_tokens']) for a in all_attempts if a.get('finish_reason')=='length'),
  'nonempty_example_audits':sum(bool(s['example_audit']) for s in all_samples)},
 'wrong_answer_observations':{
  'wrong_selected_answers_with_at_least_two_individually_wrong_samples':sum(q['sample_wrong']>=2 for q in wrong),
  'wrong_selected_answers_with_any_individually_correct_sample':sum(q['sample_correct']>0 for q in wrong),
  'wrong_list_output_cardinality':dict(list_shapes),
  'source_only_wrong_candidate_alias':{'id':'q_b38db1ef2bcc','rule':'prediction equals reference after removal of trailing parenthesized phone digits','rule_matches':re.sub(r'\s*\(\d{10}\)\s*$', '', D['q_b38db1ef2bcc']['reference']['answer'])==D['q_b38db1ef2bcc']['prediction']['answer'], 'same_prediction_as_historical':HD['q_b38db1ef2bcc']['prediction']==D['q_b38db1ef2bcc']['prediction'],'historical_score':HD['q_b38db1ef2bcc']['score'],'interpretation':'Candidate accepted-alias mismatch, not an independently adjudicated correction; preserved score unchanged.'}},
 'observations':[
  '61 cutoff questions (6.1%) consumed 39.0% of output tokens and ended in 27 abstentions. This directly shows a costly token-limit tail, not the cause of all errors: 66 of 71 wrong answers had no cutoff.',
  '146 repaired questions (14.6%) consumed 59.1% of output tokens and account for 55 of 64 abstentions. Hard questions need more repairs; this association does not prove repairs harm answers.',
  'All 144 length-cutoff calls requested and emitted4096 tokens with thinking enabled. Frozen legacy recovery reuses the configured thinking/token budget rather than the alternative fresh short recovery.',
  '70 model-selected wrong answers passed the two-answer agreement quorum. In 18 of these, a third sample was individually correct; agreement is not an independent semantic verification.',
  'One source-only local wrong answer equals the reference name after stripping a parenthesized phone suffix, and is identical to historical V45. This is a candidate alias mismatch, not a newly introduced zero-example failure.'],
 'latency_s':stats([r['latency_s'] for r in records]),
 'longest_20_questions':top,
 'historical_descriptive_only':{'score':historical['all'],'zero_vs_historical':helper.paired(D,HD),
  'limit':'Historical environment, source preparation, software and batching differ; this is not the matched ablation control.'},
 'limits':[
  'Fresh two-example control remains in progress; no change is attributed causally to retrieved examples here.',
  'One stochastic run; within-run cohort associations are descriptive and overlap.',
  'All scores use the preserved local owner reference, without official accepted aliases; official .941 remains artifact-unbound.',
  'A recorded length cutoff is direct evidence of token-budget exhaustion. Trace-reported contract rejection explains a repair, not proof that the question is impossible.',
  'Question latency includes model generation and execution; overlapping question latencies and model-call latencies cannot be summed into wall-clock runtime.',
  'Wrong-list cardinality separates only shape errors; same-length identity/order/alias disagreement needs item-level source review.',
  'No raw question, answer, entity or source-cell literals are emitted; this report neither modifies production nor changes inference.'],
 'provenance':{'inputs_before':before,'inputs_after':{str(p.relative_to(ROOT)):sha(p) for p in protected},
 'source_freeze_sha256':helper.SOURCE_SHA,'frozen_scorer_sha256':helper.SCORER_SHA,
 'frozen_evaluator_sha256':helper.EVALUATOR_SHA,'model_or_network_calls_during_diagnostic':0}}
assert result['provenance']['inputs_before']==result['provenance']['inputs_after']
assert result['sample_and_call_telemetry']['completion_tokens']==2554106
assert result['sample_and_call_telemetry']['nonempty_example_audits']==0
(OUT/'ZERO_DIAGNOSTIC.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')

lines=['# V45 zero retrieved examples: diagnostics while matched control runs','',
 'Full PUBLIC1000 local score: **0.794**, with **865 correct, 71 wrong, 64 abstain**. Fresh two-example control remains pending; these observations do not attribute the difference from historical V45 to examples.','',
 '| Cohort | Questions | Correct | Wrong | Abstain | PA | Calls | Output tokens |',
 '|---|---:|---:|---:|---:|---:|---:|---:|']
for name in ['source_only','model_attempted','with_length_cutoff','without_length_cutoff','with_repair','without_repair','with_intent_rejection','with_scope_rejection','latency_over_600s']:
 c=cohorts[name];m=c['score'];lines.append(f"| {name} | {m['n']} | {m['correct']} | {m['wrong']} | {m['abstain']} | {m['PA']:.3f} | {c['logical_calls']} | {c['completion_tokens']:,} |")
t=result['sample_and_call_telemetry'];lat=result['latency_s']
lines+=['',f"The 1,965 model samples made 2,293 calls: {t['initial_calls']:,} initial calls and {t['repair_calls']:,} repair calls. There were 144 length cutoffs. Every retrieved-example audit was empty. Output tokens total 2,554,106, including 2,427,128 reasoning tokens ({2427128/2554106:.1%}); 4,105.728 seconds is the runner wall time.",'',
 f"Question latency median is {lat['median']:.2f}s, p95 {lat['p95']:.2f}s, maximum {lat['max']:.2f}s. The longest 20 questions and their call, cutoff, error and terminal-status counts are saved in ZERO_DIAGNOSTIC.json.",'',
 'Recorded repair mechanisms (one category per repair error):','']
lines += [f'- {name}: {count}' for name,count in t['repair_error_categories'].items()]
lines+=['',f"Enforced intent contradictions affected {t['enforced_intent_rejection_calls']} calls; their field counts are {json.dumps(t['enforced_intent_contradiction_findings_by_field'],sort_keys=True)}. Scope checks rejected {t['scope_rejection_calls']} calls.",'',
 f"Among 71 selected wrong answers, {result['wrong_answer_observations']['wrong_selected_answers_with_at_least_two_individually_wrong_samples']} had at least two individually wrong samples; {result['wrong_answer_observations']['wrong_selected_answers_with_any_individually_correct_sample']} also had an individually correct sample. Agreement can therefore select a wrong answer; independent source interpretation is still needed. Wrong list cardinality: {json.dumps(dict(list_shapes),sort_keys=True)}.",'',
 'One source-only wrong answer (`q_b38db1ef2bcc`) matches the reference name after removing its parenthesized phone suffix. Historical V45 returned the same answer. This is a candidate alias mismatch; the local score is preserved.','',
 'Business and answer-type aggregates, statuses, all call-count distributions, and historical transitions are in ZERO_DIAGNOSTIC.json. The weakest answer type is list (43 correct, 18 wrong, 3 abstain; PA 0.391). Historical V45 scored 0.931 locally; the different historical environment prevents causal attribution.','']
lines += ['- '+x for x in result['observations']]
lines += ['','Limits:','']
lines += ['- '+x for x in result['limits']]
(OUT/'ZERO_DIAGNOSTIC.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:result[k] for k in ['score','by_terminal_status','cohorts','sample_and_call_telemetry','wrong_answer_observations','historical_descriptive_only']},indent=2))
