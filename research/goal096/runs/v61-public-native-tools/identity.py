"""V61 cold-preparation and fresh base-only service identity replacements only."""

def binding_shape(b):
 require(b.get('status')=='ACTUAL_PUBLIC_SOURCE_INFERENCE_ONLY_BINDING' and b.get('source_experiment')=='V61','actual reviewed V61 binding required')
 require(b.get('source_freeze_sha256')==SOURCE and all(is_sha(b.get(k)) for k in ('full_gate_sha256','preparation_sha256','service_sha256')),'actual V61 source/full/cold/service pins')
 require(all(b.get(k)==v for k,v in dict(config_sha256=CONFIG,corpus_sha256=CORPUS,question_sha256=QUESTIONS,raw_manifest_sha256=RAW,selected_model=MODEL).items()),'selected public config/R0/questions/base alias')
 require(all(isinstance(b.get(k),str) and Path(b[k]).is_absolute() for k in ('source_root','split','work','out')) and isinstance(b.get('proofs'),dict),'explicit native roots/proofs')
 roots=[Path(b[k]).resolve() for k in ('source_root','split','work','out')]
 require(all(not x.is_relative_to(y) and not y.is_relative_to(x) for i,x in enumerate(roots) for y in roots[i+1:]),'separate source/raw/cache/output roots')

def check_service(receipt,cards):
 argv=receipt['argv'];require(all(type(receipt[k]) is int and receipt[k]>0 for k in ('pid','pgid','start_ticks')),'actual service identity')
 require(argv[0]=='/marimo/zaic26-evaluation-venv/bin/python' and argv[argv.index('serve')+1]==MODEL_ROOT,'current dedicated local-base service')
 def flag(k):
  require(argv.count(k)==1 and argv.index(k)+1<len(argv),'unique serving flag');return argv[argv.index(k)+1]
 expected={'--served-model-name':MODEL,'--revision':REVISION,'--tokenizer-revision':REVISION,'--dtype':'bfloat16','--max-model-len':'32768','--max-num-seqs':'48','--port':'8000'}
 forbidden={'--enable-lora','--lora-modules','--max-loras','--max-lora-rank','--lora-dtype','--quantization'}
 require(all(flag(k)==v for k,v in expected.items()) and '--enable-prefix-caching' in argv and not forbidden&set(argv),'same base serving policy without adapters')
 rows=cards['data'];require(len(rows)==1 and all(rows[0].get(k)==v for k,v in dict(id=MODEL,root=MODEL_ROOT,parent=None,max_model_len=32768).items()),'exact one base artifact/card')

def check_preparation(source,deps,preparation,dependency_proof,full_gate):
 require(source==SOURCE and len(deps)==27 and deps==preparation['preparation_dependencies']==dependency_proof,'all27 fresh actual preparation dependencies')
 require((preparation['source_freeze_sha256'],preparation['source_archive_sha256'],preparation['full_gate_sha256'],preparation['config_sha256'],preparation['cache_version'],preparation['semantic_version'])==(SOURCE,CAPSULE,full_gate,CONFIG,8,38),'same V61 native cold preparation identity')
 require(preparation['status']=='native_public_sources_prepared_no_inference' and preparation['cold'] is True and preparation['old_cache_adopted'] is False
  and preparation['source_before_after_unchanged'] is True and preparation['raw_before_after_unchanged'] is True
  and preparation['preparation_llm_calls']==preparation['model_calls']==preparation['question_payloads_decoded']==preparation['reference_files_opened']==0
  and preparation['metadata_cards_supplied'] is False,'fresh source-only preparation; no adoption or relabel')

def check_model(proof):
 require(proof['status']=='PINNED_BASE_VERIFIED_BEFORE_BASE_ONLY_SERVICE' and proof['revision']==REVISION and proof['model_root']==MODEL_ROOT and proof['selected_adapter'] is False,'actual pinned base-only model proof')
 require({n:v['sha256'] for n,v in proof['model_files'].items()}==MODEL_FILES and all(type(v['bytes']) is int and v['bytes']>0 for v in proof['model_files'].values()),'exact official seven base model filenames and hashes')
