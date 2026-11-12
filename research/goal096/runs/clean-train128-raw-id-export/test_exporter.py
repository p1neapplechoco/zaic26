"""Fictional raw-ID, source-scope, integrity and writer boundaries; no real targets."""
import copy,importlib.util,json,tempfile
from pathlib import Path
import unittest
p=Path(__file__).with_name('exporter.py');s=importlib.util.spec_from_file_location('raw_export',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)

def blob(v):return m.canonical(v)
def h(s):return m.sha(s.encode())

def fixture(prompt=None,tail=None,finish='stop'):
 prompt=prompt if prompt is not None else [2,105,9,106,105,7]
 tail=tail if tail is not None else [100,8,101,9,106]
 cases=[];meta=[]
 for i in range(128):
  c=dict(id=f'fiction_{i}',business_id=f'fiction_shop_{i%16}',fold='train',question_sha256=h('question'+str(i)),context_sha256=h('context'+str(i)),already_run_historical_context=i==0)
  cases.append(c);meta.append({k:v for k,v in c.items() if k!='already_run_historical_context'}|dict(training_allowed=True,protected_ID=False,protected_context_copy=False))
 identity={k:h(k) for k in m.IDENTITY_KEYS if k.endswith('_sha256')}
 identity.update(model_alias='fictional-model',model_revision='a'*40,vocab_size=262144)
 plan={'type':'number','measure':'revenue'};content=json.dumps(plan);reasoning='Fictional supported rationale.'
 response=dict(model=identity['model_alias'],prompt_token_ids=prompt,prompt_text='fictional input',choices=[dict(token_ids=tail,message=dict(role='assistant',content=content,reasoning=reasoning),finish_reason=finish,stop_reason=106)],usage=dict(prompt_tokens=len(prompt),completion_tokens=len(tail)))
 request=dict(model=identity['model_alias'],max_tokens=4096,seed=23,extra_body={'chat_template_kwargs':{'enable_thinking':True}})
 record=dict(i=0,seed=23,status='answered',answer={'type':'number','answer':7},plans=[plan],errors=[],intent_findings=[],scope_findings=[],token_accounting_complete=True,completion_tokens=len(tail),attempts=[dict(attempt_index=0,mode='initial',sample_index=0,seed=23,prompt_tokens=len(prompt),completion_tokens=len(tail))])
 provenance=dict(original_acquisition_receipt_sha256=h('original-acquisition'),record_representation='cached_response_replay',original_acquisition_returncode=1,usage_origin='original_live_response',timing_origin='fresh_offline_replay',new_generation_calls=0,quorum_contribution=0,original_python_SDK_instance_restored=False,replay_returncode=0)
 sample=dict(original_request=blob(request),premeasure_response=blob(dict(tokens=prompt,count=len(prompt),max_model_len=32768)),wire_response=blob(response),sdk_response=blob(response),sample_record=blob(record),plan=plan,provenance=provenance)
 cert=dict(status='PROVIDER_SPECIFIC_SOURCE_STATUS',case=cases[0]['id'],business=cases[0]['business_id'],frozen_question_identity_sha256=cases[0]['question_sha256'],protected_inputs_unchanged=True,labels_references_other_QA_or_scoring_used=False,replay_matches_independent_result=True,reasoning_review={'contradictory_or_unsupported_intermediate_claims_found':[]},model_content_sha256=h(content),model_reasoning_sha256=h(reasoning),model_plan_sha256=m.sha(blob(plan)))
 proof=blob({'source_only_proof':'fictional'});certbytes=blob(cert)
 entry=dict(decision='certified',full_scope_reviewed=True,business_id=cases[0]['business_id'],question_sha256=cases[0]['question_sha256'],context_sha256=cases[0]['context_sha256'],certificate_sha256=m.sha(certbytes),source_proof_sha256=m.sha(proof),certifier_sha256=h('certifier'),provenance=provenance,**{k+'_sha256':m.sha(sample[k]) for k in m.ARTIFACTS})
 f=dict(cohort={'selected_rows':cases},eligibility={'rows':meta},registry={'version':1,'identity':identity,'entries':{cases[0]['id']:entry}},samples={cases[0]['id']:sample},proofs={m.sha(certbytes):certbytes,m.sha(proof):proof},identity=identity)
 return f

def args(f):
 cb,eb,rb=blob(f['cohort']),blob(f['eligibility']),blob(f['registry'])
 expected=f['identity']|dict(cohort_sha256=m.sha(cb),eligibility_sha256=m.sha(eb),registry_sha256=m.sha(rb))
 return cb,eb,rb,f['samples'],f['proofs'],expected

def refresh(f,artifact,value):
 sample=f['samples']['fiction_0'];sample[artifact]=blob(value)
 f['registry']['entries']['fiction_0'][artifact+'_sha256']=m.sha(sample[artifact])

def result(f):return m.assemble_dataset(*args(f))

class RawExportTests(unittest.TestCase):
 def test_exact_fullpromptmask_wholecontinuation_and_quarantine_denominator(self):
  f=fixture();d=result(f);r=d['rows'][0];P=json.loads(f['samples']['fiction_0']['premeasure_response'])['tokens'];T=json.loads(f['samples']['fiction_0']['sdk_response'])['choices'][0]['token_ids']
  self.assertEqual(r['input_ids'],P+T);self.assertEqual(r['labels'],[-100]*len(P)+T)
  self.assertEqual(r['loss_positions'],list(range(len(P),len(P)+len(T))))
  self.assertEqual(d['manifest']['accepted'],1);self.assertEqual(len(d['quarantine']),127)
  self.assertEqual(r['provenance']['acquisition']['original_acquisition_returncode'],1)
  self.assertNotIn('answer',r);self.assertEqual(T.count(106),1)

 def test_above8k_is_preserved_and_above16k_quarantined(self):
  d=result(fixture(prompt=[7]*9001));self.assertEqual(len(d['rows'][0]['input_ids']),9006)
  d=result(fixture(prompt=[7]*16382));self.assertEqual(d['manifest']['accepted'],0);self.assertEqual(len(d['quarantine']),128)

 def test_no_terminal_invention_bool_ID_or_cutoff_training(self):
  for tail,finish in [([7,8],'stop'),([7,106,106],'stop'),([True,106],'stop'),([7,106],'length'),([7]*4096+[106],'stop')]:
   with self.subTest(finish=finish,tail_size=len(tail)):
    d=result(fixture(tail=tail,finish=finish));self.assertEqual(d['manifest']['accepted'],0);self.assertEqual(len(d['quarantine']),128)

 def test_partial_source_scope_and_missing_certificates_quarantine(self):
  f=fixture();f['registry']['entries']['fiction_0']['full_scope_reviewed']=False;self.assertEqual(result(f)['manifest']['accepted'],0)
  f=fixture();f['registry']['entries']={};d=result(f);self.assertEqual(d['manifest']['accepted'],0);self.assertEqual(len(d['quarantine']),128)

 def test_context_model_and_rawhash_mismatch_are_integrity_failures(self):
  f=fixture();f['registry']['entries']['fiction_0']['context_sha256']=h('other')
  with self.assertRaises(m.IntegrityError):result(f)
  f=fixture();cb,eb,rb,samples,proofs,expected=args(f);expected['model_revision']='b'*40
  with self.assertRaises(m.IntegrityError):m.assemble_dataset(cb,eb,rb,samples,proofs,expected)
  f=fixture();f['samples']['fiction_0']['wire_response']+=b' '
  with self.assertRaises(m.IntegrityError):result(f)

 def test_validation_or_protected_context_cannot_enter_training(self):
  for key,value in [('fold','validation'),('training_allowed',False),('protected_context_copy',True)]:
   f=fixture();f['eligibility']['rows'][0][key]=value
   with self.subTest(key=key),self.assertRaises(m.IntegrityError):result(f)

 def test_false_thought_with_correct_final_is_not_a_teacher(self):
  f=fixture();entry=f['registry']['entries']['fiction_0'];cert=json.loads(f['proofs'][entry['certificate_sha256']]);cert['reasoning_review']['contradictory_or_unsupported_intermediate_claims_found']=['false temporal claim']
  value=blob(cert);entry['certificate_sha256']=m.sha(value);f['proofs'][m.sha(value)]=value
  with self.assertRaises(m.IntegrityError):result(f)

 def test_premeasure_and_SDK_message_parity_are_required(self):
  f=fixture();pre=json.loads(f['samples']['fiction_0']['premeasure_response']);pre['tokens'][0]=99;refresh(f,'premeasure_response',pre)
  with self.assertRaises(m.IntegrityError):result(f)
  f=fixture();wire=json.loads(f['samples']['fiction_0']['wire_response']);wire['choices'][0]['message']['content']='different';refresh(f,'wire_response',wire)
  with self.assertRaises(m.IntegrityError):result(f)

 def test_SDK_additive_message_metadata_does_not_change_raw_trajectory(self):
  f=fixture();sdk=json.loads(f['samples']['fiction_0']['sdk_response']);sdk['choices'][0]['message']['tool_calls']=None;refresh(f,'sdk_response',sdk)
  self.assertEqual(result(f)['manifest']['accepted'],1)

 def test_incomplete_execution_record_cannot_be_a_teacher(self):
  for change in [{'status':'intent_conflict'},{'errors':['failed schema']},{'token_accounting_complete':False}]:
   f=fixture();record=json.loads(f['samples']['fiction_0']['sample_record']);record.update(change);refresh(f,'sample_record',record)
   with self.subTest(change=change):self.assertEqual(result(f)['manifest']['accepted'],0)

 def test_cached_provenance_is_preserved_not_relabelled(self):
  f=fixture();f['samples']['fiction_0']['provenance']['new_generation_calls']=1
  with self.assertRaises(m.IntegrityError):result(f)

 def test_fresh_writer_and_no_files_on_integrity_failure(self):
  f=fixture()
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);protected=root/'inputs.json';protected.write_text('fictional')
   out=root/'targets';manifest=m.export_dataset(out,*args(f),protected_paths=[protected])
   self.assertEqual(manifest['cohort_denominator'],128);self.assertEqual(manifest['accepted'],1)
   self.assertEqual(len((out/'train.jsonl').read_text().splitlines()),1)
   with self.assertRaises(m.IntegrityError):m.export_dataset(out,*args(f),protected_paths=[protected])
   f['samples']['fiction_0']['wire_response']+=b'corrupt';bad=root/'bad'
   with self.assertRaises(m.IntegrityError):m.export_dataset(bad,*args(f),protected_paths=[protected])
   self.assertFalse(bad.exists())

if __name__=='__main__':unittest.main()
