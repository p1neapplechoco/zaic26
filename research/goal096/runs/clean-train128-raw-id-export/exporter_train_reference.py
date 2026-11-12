"""Separate raw-ID exporter with honest, externally attested TRAIN-reference supervision."""
from collections import Counter
import hashlib,json
from pathlib import Path

IDENTITY_KEYS={'pipeline_source_sha256','source_preparation_sha256','collection_config_sha256','retrieval_view_sha256',
 'model_alias','model_revision','model_identity_receipt_sha256','vocab_size'}
ARTIFACTS=('original_request','premeasure_response','wire_response','sdk_response','sample_record')
REFERENCE_TIER='semantic_source_binding_plus_TRAIN_reference'

class IntegrityError(ValueError):pass
class FormatError(ValueError):pass

def require(ok,message):
 if not ok:raise IntegrityError(message)

def format_require(ok,message):
 if not ok:raise FormatError(message)

def sha(value):return hashlib.sha256(value).hexdigest()
def canonical(value):return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def read_blob(value):
 require(type(value) is bytes,'artifact_bytes_required')
 return json.loads(value)

def hex64(value):return isinstance(value,str) and len(value)==64 and all(c in '0123456789abcdef' for c in value)

def typed_ids(value,vocab):
 format_require(isinstance(value,list) and bool(value) and all(type(x) is int and 0<=x<vocab for x in value),'typed_token_IDs')
 return value


def validate_provenance(value,historical):
 require(isinstance(value,dict) and hex64(value.get('original_acquisition_receipt_sha256')),'acquisition_identity')
 representation=value.get('record_representation')
 require(representation in {'original_live','cached_response_replay'},'record_representation')
 require(type(value.get('original_acquisition_returncode')) is int and value['original_acquisition_returncode'] in {0,1},'original_returncode')
 require(value.get('usage_origin')=='original_live_response','usage_origin')
 if representation=='cached_response_replay':
  require(value.get('timing_origin')=='fresh_offline_replay' and value.get('new_generation_calls')==0
   and value.get('quorum_contribution')==0 and value.get('original_python_SDK_instance_restored') is False
   and value.get('replay_returncode')==0,'cached_replay_is_not_new_acquisition')
 else:
  require(value['original_acquisition_returncode']==0 and value.get('timing_origin')=='original_live'
   and value.get('new_generation_calls')==1,'complete_original_acquisition')
 require(not historical or value['original_acquisition_receipt_sha256'],'historical_acquisition_identity')


def validate_certificate_evidence(cert,case,training_reference_sha256):
 if cert.get('evidence_tier')==REFERENCE_TIER:
  require(hex64(training_reference_sha256),'training_reference_identity')
  require(cert.get('labels_used') is True and cert.get('independent_raw_recalculation') is False
   and cert.get('replay_matches_independent_result') is not True
   and cert.get('labels_references_other_QA_or_scoring_used',True) is True
   and cert.get('context_sha256')==case['context_sha256'] and cert.get('full_scope_reviewed') is True
   and cert.get('full_thought_supported') is True and cert.get('source_pins_unchanged') is True
   and cert.get('reference_scope')=='selected_TRAIN_cohort_only' and cert.get('reference_sha256')==training_reference_sha256
   and cert.get('comparison_after_all_acquisition_terminal') is True and cert.get('typed_reference_match') is True,
   'TRAIN_reference_certificate')
  return dict(evidence_tier=REFERENCE_TIER,labels_used=True,independent_raw_recalculation=False,
   training_reference_sha256=training_reference_sha256,reference_scope='selected_TRAIN_cohort_only',
   comparison_after_all_acquisition_terminal=True,typed_reference_match=True)
 require(cert.get('evidence_tier','independent_raw_recalculation')=='independent_raw_recalculation'
  and cert.get('labels_used',False) is False,'raw_evidence_declarations')
 require(cert.get('protected_inputs_unchanged') is True and cert.get('labels_references_other_QA_or_scoring_used') is False
  and cert.get('replay_matches_independent_result') is True,'independent_source_evidence')
 return dict(evidence_tier='independent_raw_recalculation',labels_used=False)


def validate_case(case,sample,entry,proofs,identity,max_length,*,training_reference_sha256=None):
 require(entry.get('full_scope_reviewed') is True,'source_full_scope_not_attested')
 require(entry['business_id']==case['business_id'] and entry['question_sha256']==case['question_sha256']
  and entry['context_sha256']==case['context_sha256'],'source_certificate_context')
 for artifact in ARTIFACTS:
  require(type(sample.get(artifact)) is bytes and sha(sample[artifact])==entry[artifact+'_sha256'],'artifact_pin:'+artifact)
 for key in ('certificate_sha256','source_proof_sha256','certifier_sha256'):
  require(hex64(entry.get(key)),'proof_fingerprint:'+key)
 for key in ('certificate_sha256','source_proof_sha256'):
  require(entry[key] in proofs and sha(proofs[entry[key]])==entry[key],'proof_blob:'+key)
 cert=read_blob(proofs[entry['certificate_sha256']])
 require(cert.get('case')==case['id'] and cert.get('business')==case['business_id']
  and cert.get('frozen_question_identity_sha256')==case['question_sha256'],'certificate_question_binding')
 evidence=validate_certificate_evidence(cert,case,training_reference_sha256)
 require(isinstance(cert.get('reasoning_review'),dict) and cert['reasoning_review'].get('contradictory_or_unsupported_intermediate_claims_found')==[], 'reasoning_scope_not_supported')
 require(sample.get('provenance')==entry.get('provenance'),'acquisition_provenance_binding')
 validate_provenance(sample['provenance'],case['already_run_historical_context'])
 original=read_blob(sample['original_request']);pre=read_blob(sample['premeasure_response'])
 sdk=read_blob(sample['sdk_response']);wire=read_blob(sample['wire_response'])
 require(original.get('model')==sdk.get('model')==wire.get('model')==identity['model_alias'],'model_alias_binding')
 require(type(original.get('max_tokens')) is int and original['max_tokens']>0,'completion_budget')
 require(isinstance(original.get('extra_body',{}).get('chat_template_kwargs',{}).get('enable_thinking'),bool),'thinking_mode_bound')
 prompt=typed_ids(sdk.get('prompt_token_ids'),identity['vocab_size']);expected=typed_ids(pre.get('tokens'),identity['vocab_size'])
 require(prompt==wire.get('prompt_token_ids')==expected and type(pre.get('count')) is int and pre['count']==len(prompt),'full_premeasured_prompt_identity')
 require(type(pre.get('max_model_len')) is int and len(prompt)+original['max_tokens']<=pre['max_model_len'],'served_context_budget')
 require(sdk.get('prompt_text')==wire.get('prompt_text') and isinstance(sdk.get('prompt_text'),str),'raw_prompt_text_parity')
 format_require(isinstance(sdk.get('choices'),list) and isinstance(wire.get('choices'),list) and len(sdk['choices'])==len(wire['choices'])==1,'single_completion')
 choice,raw=sdk['choices'][0],wire['choices'][0]
 require(choice.get('token_ids')==raw.get('token_ids')
  and choice.get('finish_reason')==raw.get('finish_reason') and choice.get('stop_reason')==raw.get('stop_reason'),'raw_SDK_completion_parity')
 message=choice['message'];raw_message=raw['message'];content=message.get('content');reasoning=message.get('reasoning') or message.get('reasoning_content') or ''
 require(message.get('role')==raw_message.get('role')=='assistant' and content==raw_message.get('content')
  and reasoning==(raw_message.get('reasoning') or raw_message.get('reasoning_content') or ''),'raw_SDK_generated_text_parity')
 require(isinstance(content,str) and isinstance(reasoning,str),'raw_response_text_types')
 require(cert.get('model_content_sha256')==sha(content.encode()) and cert.get('model_reasoning_sha256')==sha(reasoning.encode())
  and cert.get('model_plan_sha256')==sha(canonical(sample['plan'])),'certified_model_content_reasoning_plan')
 tail=typed_ids(choice.get('token_ids'),identity['vocab_size'])
 format_require(choice.get('finish_reason')=='stop' and type(choice.get('stop_reason')) is int and choice['stop_reason']==106,'complete_terminal_stop')
 format_require(tail[-1]==106 and tail.count(106)==1,'terminal106_exactly_once_no_append')
 format_require(len(tail)<=original['max_tokens'],'original_completion_budget')
 for response in (sdk,wire):
  usage=response.get('usage') or {}
  format_require(type(usage.get('prompt_tokens')) is int and type(usage.get('completion_tokens')) is int
   and usage['prompt_tokens']==len(prompt) and usage['completion_tokens']==len(tail),'usage_ID_count_parity')
 record=read_blob(sample['sample_record']);attempts=record.get('attempts')
 format_require(record.get('status')=='answered' and record.get('errors')==[] and record.get('plans')==[sample['plan']]
  and record.get('token_accounting_complete') is True and record.get('scope_findings')==[]
  and isinstance(record.get('intent_findings'),list) and not any(f.get('state')=='contradiction' for f in record['intent_findings']), 'complete_supported_execution_record')
 format_require(type(record.get('i')) is int and record['i']==0 and record.get('seed')==original.get('seed')
  and isinstance(attempts,list) and len(attempts)==1 and attempts[0].get('mode')=='initial'
  and attempts[0].get('attempt_index')==attempts[0].get('sample_index')==0,'initial_sample_only')
 format_require(record.get('completion_tokens')==attempts[0].get('completion_tokens')==len(tail)
  and attempts[0].get('prompt_tokens')==len(prompt) and attempts[0].get('seed')==original.get('seed'),'record_raw_usage_and_seed')
 format_require(len(prompt)+len(tail)<=max_length,'overlength_no_truncation')
 p=len(prompt);sequence=prompt+tail
 return dict(teacher_id=case['id'],business_id=case['business_id'],split='train',input_ids=sequence,
  attention_mask=[1]*len(sequence),labels=[-100]*p+tail,loss_positions=list(range(p,len(sequence))),prompt_tokens=p,target_tokens=len(tail),
  provenance={key:entry[key] for key in ['certificate_sha256','source_proof_sha256','certifier_sha256',*[n+'_sha256' for n in ARTIFACTS]]}
   |{'question_sha256':case['question_sha256'],'context_sha256':case['context_sha256'],'acquisition':sample['provenance']}|evidence)


def assemble_dataset(cohort_blob,eligibility_blob,registry_blob,samples,proofs,expected,*,max_length=16384):
 require(type(max_length) is int and max_length==16384,'fixed16K_no_truncation_contract')
 for name,blob in [('cohort',cohort_blob),('eligibility',eligibility_blob),('registry',registry_blob)]:
  require(type(blob) is bytes and sha(blob)==expected[name+'_sha256'],'externally_pinned_'+name)
 require(IDENTITY_KEYS<=set(expected) and all(hex64(expected[k]) for k in IDENTITY_KEYS if k.endswith('_sha256'))
  and isinstance(expected['model_revision'],str) and len(expected['model_revision'])==40
  and type(expected['vocab_size']) is int and expected['vocab_size']>106,'complete_expected_identity')
 cohort=read_blob(cohort_blob);eligibility=read_blob(eligibility_blob);registry=read_blob(registry_blob)
 require(registry.get('version')==1 and registry.get('identity')=={k:expected[k] for k in IDENTITY_KEYS},'registry_full_identity_model_revision_scope')
 cases=cohort['selected_rows'];require(len(cases)==len({c['id'] for c in cases})==128,'fixed128_denominator')
 require(len(Counter(c['business_id'] for c in cases))==16 and set(Counter(c['business_id'] for c in cases).values())=={8},'fixed16x8_cohort')
 require(all(type(c['already_run_historical_context']) is bool for c in cases)
  and sum(c['already_run_historical_context'] is True for c in cases)==1,'historical_context_once')
 meta={c['id']:c for c in eligibility['rows']};require(len(meta)==len(eligibility['rows']),'eligibility_ID_uniqueness')
 ids={c['id'] for c in cases};require(set(samples)<=ids and set(registry['entries'])<=ids,'foreign_sample_or_certificate')
 accepted=[];quarantine=[];acquisitions=set()
 for case in cases:
  require(case['fold']=='train' and case['id'] in meta,'cohort_TRAIN_only');m=meta[case['id']]
  require(m.get('fold')=='train' and m.get('training_allowed') is True and not m.get('protected_ID') and not m.get('protected_context_copy')
   and all(m.get(k)==case[k] for k in ('business_id','question_sha256','context_sha256')),'clean_context_eligibility')
  entry=registry['entries'].get(case['id'])
  reason='source_unresolved'
  if entry and entry.get('decision')=='certified':
   if entry.get('full_scope_reviewed') is not True:reason='source_scope_unresolved'
   else:
    require(case['id'] in samples,'certified_acquisition_missing')
    try:row=validate_case(case,samples[case['id']],entry,proofs,registry['identity'],max_length,
     training_reference_sha256=expected.get('training_reference_sha256'))
    except FormatError as error:reason='format:'+str(error)
    else:
     acquisition=row['provenance']['acquisition']['original_acquisition_receipt_sha256']
     require(acquisition not in acquisitions,'duplicate_original_acquisition_in_targets');acquisitions.add(acquisition)
     accepted.append(row);continue
  elif entry:
   require(entry.get('decision') in {'unresolved','rejected'},'unknown_registry_decision');reason='source_'+entry['decision']
  quarantine.append(dict(id=case['id'],business_id=case['business_id'],reason=reason))
 counts={b:sum(r['business_id']==b for r in accepted) for b in sorted({c['business_id'] for c in cases})}
 return dict(rows=accepted,quarantine=quarantine,manifest=dict(status='RAW_ID_DATASET_ASSEMBLED_NOT_TRAINED',cohort_denominator=128,
  accepted=len(accepted),quarantined=len(quarantine),accepted_per_business=counts,identity=registry['identity'],registry_sha256=expected['registry_sha256'],
  cohort_sha256=expected['cohort_sha256'],eligibility_sha256=expected['eligibility_sha256'],max_length=max_length,objective='whole_raw_continuation',
  full_prompt_masked=True,truncation=False,retokenization=False,appended_terminal_tokens=0,training_steps=0,
  accepted_by_evidence_tier=dict(Counter(r['provenance']['evidence_tier'] for r in accepted)),
  labels_used=any(r['provenance']['labels_used'] for r in accepted)))


def export_dataset(destination,cohort_blob,eligibility_blob,registry_blob,samples,proofs,expected,*,protected_paths,max_length=16384):
 """Validate everything before creating fresh output. Real inputs require separate review/authorization."""
 destination=Path(destination).absolute();protected=[Path(p).resolve() for p in protected_paths]
 require(protected and not destination.exists() and not any(p.is_symlink() for p in [destination,*destination.parents]),'fresh_output_and_explicit_input_protection')
 target=destination.resolve();require(not any(target==p or target.is_relative_to(p) or p.is_relative_to(target) for p in protected),'disjoint_output_inputs')
 data=assemble_dataset(cohort_blob,eligibility_blob,registry_blob,samples,proofs,expected,max_length=max_length)
 train=''.join(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n' for r in data['rows'])
 quarantine=json.dumps(data['quarantine'],ensure_ascii=False,allow_nan=False,indent=2)+'\n'
 manifest=dict(data['manifest'],files={'train.jsonl':sha(train.encode()),'quarantine.json':sha(quarantine.encode())})
 final=json.dumps(manifest,ensure_ascii=False,allow_nan=False,indent=2)+'\n'
 destination.mkdir(parents=True);(destination/'train.jsonl').write_text(train);(destination/'quarantine.json').write_text(quarantine)
 (destination/'manifest.json').write_text(final)
 return manifest
