"""Aggregate-only saved-trace diagnosis; no question/message or answer literals emitted."""
import hashlib,json,pathlib,sys,types,re
from collections import Counter
ROOT=pathlib.Path('/home/pineapple/Desktop/projects/zaic26');R=pathlib.Path(__file__).resolve().parent
RUNS=ROOT/'research/goal096/runs';REF=ROOT/'submissions/public_test_answers_double_checked/submission.jsonl'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def load(name,path,pin):
 assert sha(path)==pin;m=types.ModuleType(name);m.__file__=str(path);exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__);return m
sp=load('opaque_spans',RUNS/'v65-intent-witness-tools/json_spans.py','2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05')
ev=load('src.evaluator',ROOT/'src/evaluator.py','957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77')
old={n:sys.modules.get(n) for n in ['src','src.evaluator']};pkg=types.ModuleType('src');pkg.__path__=[];sys.modules['src']=pkg;sys.modules['src.evaluator']=ev
try:sc=load('unchanged_score',ROOT/'scripts/score_public.py','dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3')
finally:
 for n,m in old.items():
  if m is None:sys.modules.pop(n,None)
  else:sys.modules[n]=m
Q=RUNS/'v64-public-terminal-tools/outputs/terminal-v2/actual/questions.jsonl'
questions=[{k:sp.value(line,k) for k in ['id','business_id']} for line in Q.read_text().splitlines()]
assert len(questions)==1000 and len({q['id'] for q in questions})==1000 and sha(REF)=='39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'
references=sc.read_jsonl(REF);ref={r['id']:r for r in references}
DATA={'V45':RUNS/'v45/full-public-v45','V62':RUNS/'v62-public-terminal-tools/outputs/terminal-v1/actual','V64':RUNS/'v64-public-terminal-tools/outputs/terminal-v2/actual'}
paths={Q,REF,ROOT/'scripts/score_public.py',ROOT/'src/evaluator.py'}|{p/n for p in DATA.values() for n in ['submission.jsonl','records.jsonl']}
before={str(p):sha(p) for p in sorted(paths)}
LABELS={};WRONG_DIRECT={}

def field(values,name,default=None):return json.loads(values[name]) if name in values else default
def project_array(raw,keys):
 if raw is None:return []
 return [{k:json.loads(v) for k,v in sp.members(item) if k in keys} for item in sp.elements(raw)]
def families(error):
 s=error.lower();found=set()
 if 'executor unanswerable needs original-question source absence proof' in s:
  if 'outside data range' in s:found.add('date_coverage_UA_rejected_without_original_absence_proof')
  elif any(v in s for v in ['does not record','not recorded','no recorded','no unit conversions']):found.add('availability_UA_rejected_without_original_absence_proof')
  else:found.add('other_executor_UA_rejected_without_original_absence_proof')
 elif 'source fact not proven absent:' in s:found.add('attribute_absence_not_certified')
 elif 'unanswerable requires only type and a supported fact' in s:found.add('unsupported_UA_fact_shape')
 if 'intent contradiction:' in s:found.add('intent_validation')
 if 'scope contradiction:' in s:found.add('scope_validation')
 if 'does not consume the original source requirement' in s:found.add('required_attribute_dependency')
 if any(v in s for v in ['unknown field','unknown measure','unsupported field','unsupported measure','unexpected keys','missing required','requires by','needs by','requires a','requires only','invalid period','unknown comparison','must be','not supported','not allowed','unknown keys']):found.add('schema_or_tool_contract_validation')
 if any(v in s for v in ['jsondecodeerror','expecting value','expecting property','expecting delimiter','unterminated','extra data','no json','complete json','json block','json object','no valid json','could not find']):found.add('parse_failure')
 if any(v in s for v in ['not found:', 'cannot resolve','ambiguous:']):found.add('literal_identity_resolution')
 if any(v in s for v in ['conversion','unit factors','base unit','native unit','unit argument']):found.add('unit_or_conversion_contract')
 if not found:found.add('unclassified_saved_error')
 return found

def read_record(values):
 top={k:field(values,k) for k in ['id','business_id','status','prediction']}
 top['has_source_plan']='source_plan' in values;top['source_certificates']=project_array(values.get('source_fact_certificates'),{'fact','decision','reason'})
 top['samples']=[]
 for raw in sp.elements(values.get('samples','[]')):
  v=dict(sp.members(raw));s={k:field(v,k) for k in ['i','status','answer','errors','plans']}
  s['attempts']=project_array(v.get('attempts'),{'attempt_index','mode','finish_reason','repair_error','call_error','plan_hash','message_hash','schema_hash','cutoff_recovery'})
  s['intent_findings']=project_array(v.get('intent_findings'),{'field','state','origin'})
  s['scope_findings']=project_array(v.get('scope_findings'),{'code','kind','field','state'})
  s['certificates']=project_array(v.get('source_fact_certificates'),{'fact','decision','reason'})
  top['samples'].append(s)
 return top

def summarize(version,path):
 score=sc.compare(sc.read_jsonl(path/'submission.jsonl'),references,questions,scope='all')
 labels={d['id']:d for d in score['details'] if d['score']!=1};status_all=Counter();records={}
 LABELS[version]={d['id']:d['score'] for d in score['details']}
 for line in (path/'records.jsonl').read_text().splitlines():
  qid=sp.value(line,'id');status_all[sp.value(line,'status')]+=1
  if qid in labels:records[qid]=read_record(dict(sp.members(line)))
 assert len(records)==len(labels)
 result={'score':score['all'],'all_routes':dict(status_all),'failed':{}}
 for group,label in [('wrong',-1),('abstain',0)]:
  chosen={q:r for q,r in records.items() if labels[q]['score']==label};route=Counter();samples=Counter();terminal=Counter();evidence=Counter();exclusive=Counter();ref_types=Counter();wrong_shapes=Counter();initial=Counter();nogree=Counter();known_intent_conflicts=Counter();certs=Counter();cutoffs=0;attempts=0;cases_cutoff=0;raw_missing=0;error_unknown=Counter();by_route={}
  for qid,r in chosen.items():
   route[r['status']]+=1;ref_types[labels[qid]['reference_type']]+=1
   if group=='wrong':wrong_shapes[('same_type' if labels[qid]['reference_type']==labels[qid]['prediction_type'] else 'different_type')]+=1
   fam=set();case_cutoff=False;all_attempts=[];parsed=[];firstplans=[];answered=[];lastfamilies=[]
   for s in r['samples']:
    samples[s['status']]+=1;all_attempts+=s['attempts'];parsed += [p for p in s.get('plans') or [] if isinstance(p,dict)]
    if s.get('answer') is not None:answered.append(s['answer'])
    first=next((p for p in s.get('plans') or [] if isinstance(p,dict)),None)
    if first is not None:firstplans.append(digest(first))
    for a in s['attempts']:
     attempts+=1;cutoffs+=a.get('finish_reason')=='length';case_cutoff|=a.get('finish_reason')=='length'
    if s['attempts']:terminal[str(s['attempts'][-1].get('finish_reason'))]+=1
    else:raw_missing+=1
    errors=s.get('errors') or []
    sf=set()
    for error in errors:
     ef=families(error);fam|=ef;sf|=ef
     if ef=={'unclassified_saved_error'}:error_unknown[digest(error)]+=1
    if s['attempts'] and s['attempts'][-1].get('repair_error'):lastfamilies.append(families(s['attempts'][-1]['repair_error']))
    for f in s['intent_findings']:
     if f.get('state')=='contradiction':known_intent_conflicts[f.get('field','unknown')]+=1
    for c in s['certificates']:certs[(c.get('decision','unknown'),c.get('reason','unknown'))]+=1
   for c in r['source_certificates']:certs[(c.get('decision','unknown'),c.get('reason','unknown'))]+=1
   evidence.update(fam);cases_cutoff+=case_cutoff
   strict_cutoff=bool(all_attempts) and all(a.get('finish_reason')=='length' for a in all_attempts) and not parsed and not answered
   if strict_cutoff:category='cutoff_only_no_parsed_plan'
   elif not fam and r['samples'] and all(s['status']=='unsupported' for s in r['samples']):category='model_unsupported_without_saved_validation_error'
   elif not fam:category='no_saved_error_cause'
   elif len(fam)==1:category=next(iter(fam))
   else:category='mixed_evidenced_failure_families'
   exclusive[category]+=1
   detail=by_route.setdefault(r['status'],{'cases':0,'exclusive_saved_trace_taxonomy':Counter(),'overlapping_case_error_evidence':Counter(),'cases_with_cutoff':0,'sample_statuses':Counter(),'reference_types':Counter()})
   detail['cases']+=1;detail['exclusive_saved_trace_taxonomy'][category]+=1;detail['overlapping_case_error_evidence'].update(fam);detail['cases_with_cutoff']+=case_cutoff;detail['sample_statuses'].update(s['status'] for s in r['samples']);detail['reference_types'][labels[qid]['reference_type']]+=1
   if group=='wrong':
    if r['status']=='source_plan':WRONG_DIRECT.setdefault(version,{})[qid]=digest(r['prediction'])
    if not r['samples']:initial['no_model_samples_direct_route']+=1
    elif len(firstplans)!=len(r['samples']):initial['missing_initial_parsed_plan']+=1
    elif len(set(firstplans))==1:initial['all_initial_parsed_plans_equal']+=1
    else:initial['initial_parsed_plans_differ']+=1
    initial['cases_with_any_repair_error']+=any(s.get('errors') for s in r['samples'])
    initial['cases_with_all_attempt0_stopped']+=bool(r['samples']) and all(s['attempts'] and s['attempts'][0].get('finish_reason')=='stop' for s in r['samples'])
   if r['status']=='no_agreement':
    correct=sum(ev.score_single_prediction(a,ref[qid])==1 for a in answered)
    nogree['cases']+=1;nogree['accepted_answers']+=len(answered);nogree['correct_saved_answers']+=correct
    nogree['cases_with_correct_saved_answer']+=correct>0;nogree['cases_without_correct_saved_answer']+=correct==0
  result['failed'][group]={'n':len(chosen),'routes':dict(route),'by_terminal_route':by_route,'reference_types':dict(ref_types),'sample_terminal_statuses':dict(samples),'terminal_finish_reasons':dict(terminal),'exclusive_saved_trace_taxonomy':dict(exclusive),'overlapping_case_error_evidence':dict(evidence),'cases_with_any_cutoff':cases_cutoff,'cutoff_attempts':cutoffs,'saved_attempts':attempts,'wrong_final_type_comparison':dict(wrong_shapes),'wrong_initial_plan_observations':dict(initial),'no_agreement':dict(nogree),'contradicted_intent_fields_occurrences':dict(known_intent_conflicts),'certificate_decision_reason_occurrences':{str(k):v for k,v in certs.items()},'samples_missing_attempt_telemetry':raw_missing,'unclassified_error_hash_occurrences':dict(error_unknown)}
 return result

results={v:summarize(v,p) for v,p in DATA.items()}
assert results['V64']['score']=={'n':1000,'correct':945,'wrong':17,'abstain':38,'PA':0.928}
assert all(set(LABELS[v])==set(LABELS['V64']) for v in LABELS)
transitions={}
name={1:'correct',0:'abstain',-1:'wrong'}
for v in ['V45','V62']:
 transitions[v+'_to_V64']=dict(Counter(name[LABELS[v][qid]]+'_to_'+name[LABELS['V64'][qid]] for qid in LABELS['V64']))
assert WRONG_DIRECT['V45']==WRONG_DIRECT['V62']==WRONG_DIRECT['V64'] and len(WRONG_DIRECT['V64'])==1
after={str(p):sha(p) for p in sorted(paths)};assert after==before
out={'status':'AGGREGATE_ONLY_SAVED_TRACE_DIAGNOSTIC','versions':results,'outcome_transitions':transitions,'persistent_same_direct_source_plan_wrong_answer':{'cases':1,'same_case_and_prediction_hash_all_three':True},'input_pins':before,'protected_before_after_unchanged':True,'question_and_message_fields_decoded':0,'row_question_answer_or_reference_literals_emitted':False,'production_or_grader_changes':0,'native_model_HF_network_calls':0,'limits':['Error-family counters are overlapping observed trace evidence, not raw-source or causal proofs.','Same-type accepted wrong answers have unresolved semantic/arithmetic/alias causes without question/raw-source review.','Historical versions use their saved telemetry; absent traces remain unknown.','Combined source and serving changes prevent source-only causal attribution.']}
assert not (R/'MECHANISMS.json').exists();(R/'MECHANISMS.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps({'V64_abstain_by_route':results['V64']['failed']['abstain']['by_terminal_route'],'V64_wrong_type':results['V64']['failed']['wrong']['wrong_final_type_comparison'],'V64_cutoffs':{'wrong':results['V64']['failed']['wrong']['cutoff_attempts'],'abstain':results['V64']['failed']['abstain']['cutoff_attempts']},'outcome_transitions':transitions,'same_direct_wrong_all_versions':True}))
