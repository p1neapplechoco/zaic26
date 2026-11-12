"""Offline paired VAL394 scoring, only after both private terminal bundles close."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import tarfile
import types

EVALUATOR='957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
SPANS='2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05'
REFERENCE='0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
PARENT_SCORER='f32d9150b749106f835ffa13d3e997bc081e084d7d3a08eb748dcc421d9b16cd'
DRIVER='9a0ac5d0fb09b41786236bad40fe02af2cde66d8acaf2ddccecef613da30df9b'
DERIVER='b7222f5388ab0a536933f9d8136318943794045ce74f3eed19f82181369cb59e'
MODEL_FILES={'chat_template.jinja':'ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4','config.json':'478c46e8d2c52d5c2d85bf67e3b3e8c90e7c9d91086cee27e3c267907e936bd9','generation_config.json':'a8349d9bd64cc5841297fcb5002f0fdc4749c473c8f1b10ea337f9ce4ee7014e','processor_config.json':'6b938e76555b3e9946890770e1abcd442a4718f34041a58e8139dc8ad34545c9','tokenizer.json':'9788bdb6a021b3170357cd3587b5d622b1177561ad3c5bf43d73728fd71aeacb','tokenizer_config.json':'a62f4e85a47c0c136edaaa3a4f591fd6783717299a9def47e5ad03a49f6a5eb9','model.safetensors':'5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d'}
COMMON={'source_freeze_sha256':'20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c','config_sha256':'9ee86dbaefe04aa7e8cc28765182afb18a6ad66e7b859564d7423c708a22479c','view_sha256':'7ecbff0d1ceedf26ac76414a5b186eca5d9a8fad1211f5e3ef0519ec829e2d68','manifest_sha256':'ade3ea066a6c7f2473d477bdb90d40a2e6eae4d617c84919617c18858d56477c','capture_sha256':'14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d','questions_sha256':'355567232b5f1ead1ecfec378f27239200ba5bc2545550aa87a7bd0804fc2f0a'}
TERMINAL='TERMINAL_VAL394_PAIRED_ARM_INFERENCE'
CRITICAL_MEMBERS={'PINS.json','infer.py','runtime.py','controller.py','serialization.py','source/source-freeze.json','source/MANIFEST.json','source/STUDY_CONFIG.json'}|{'out/'+mode+'/'+name for mode in ('inference','preflight') for name in ('RUN.json','RESULT.json')}|{'control/'+mode+'/'+name for mode in ('inference','preflight') for name in ('DISPATCH.json','launch.json','terminal.json','stdout','stderr')}|{'out/inference/records.jsonl'}


def require(ok,message):
    if not ok:raise ValueError(message)
def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def read(path):return json.loads(Path(path).read_bytes())
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
def load(path,pin,name):
    require(sha(path)==pin,'unchanged source pin');m=types.ModuleType(name);m.__file__=str(path)
    exec(compile(Path(path).read_bytes(),str(path),'exec'),m.__dict__);return m
def regular(path):require(Path(path).is_file() and not Path(path).is_symlink(),'regular immutable input')


def output_guard(output,inputs):
    protected=[p.resolve().parent if p.is_file() else p.resolve() for p in inputs]
    require(not output.exists() and all(not output.resolve().is_relative_to(p) and not p.is_relative_to(output.resolve()) for p in protected),'fresh scoring output disjoint from protected input directories')


def download_metadata(v):
    require(v.get('status')=='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE' and v.get('repo_private') is True
        and v.get('completed')==v.get('selected_denominator')==394 and v.get('partial_tail_bytes')==0
        and type(v.get('regular_members')) is int and v['regular_members']>0,'fresh private complete394 download proof required')


def required_members(checkpoint):
    require(CRITICAL_MEMBERS<=set(checkpoint['member_pins']),'all critical metadata belongs to reopened archive')


def protected_closure(value,inference):
    require(value['unchanged'] is True and value['before_sha256']==value['after_sha256'] and value['protected_files']==522
        and value['source_origins_verified'] is True and value['blocked_API_attempts']==[] and value['question_payloads_decoded']==394
        and value['training_question_payloads_decoded']==value['reference_payloads_decoded']==0
        and value['SDK_max_retries']==(2 if inference else None),'full source/data/selected-validation scope closure')


def process_closure(root,mode,terminal,pins_pin,runtime_pin,expected_child=None,preflight_pin=None):
    control=root/'control'/mode;launch=read(control/'launch.json');dispatch=read(control/'DISPATCH.json')
    require(terminal['status']=='PASS' and terminal['mode']==mode and type(terminal['returncode']) is int and terminal['returncode']==0
        and terminal['timed_out'] is False and terminal['unchanged'] is True and terminal['actual_process']==launch
        and (expected_child is None or expected_child==launch) and terminal['pins_sha256']==pins_pin
        and terminal['service_before']==terminal['service_after']==launch['service_before'],'actual matching successful child/service')
    require(all(type(launch[k]) is int and launch[k]>0 for k in ('pid','pgid','start_ticks')) and all(type(launch['parent'][k]) is int and launch['parent'][k]>0 for k in ('pid','pgid','start_ticks')),'actual child and parent birth identities')
    require(launch['argv']==dispatch['argv'] and launch['argv'][-4:]==['--mode',mode,'--runtime-sha256',runtime_pin]
        and dispatch['mode']==mode and dispatch['retry_permitted'] is False and dispatch['pins_sha256']==pins_pin
        and dispatch['preflight_sha256']==preflight_pin,'same reviewed dispatch/no retry')
    require(terminal['result_sha256']==sha(root/'out'/mode/'RESULT.json') and all(terminal[n+'_sha256']==sha(control/n) for n in ('stdout','stderr')),'actual result/stdout/stderr closure')


def verified_download(root,proof_path,proof_pin):
    regular(proof_path);require(sha(proof_path)==proof_pin,'actual force-download receipt pin');proof=read(proof_path);download_metadata(proof)
    require({'CHECKPOINT.json','ARTIFACT_MANIFEST.json','val394-complete-prefix.tar.gz'}<=set(proof['files']),'all critical downloaded artifact pins')
    protected={proof_path:proof_pin}
    for name,pin in proof['files'].items():
        require(Path(name).name==name,'plain download filename');path=proof_path.parent/name;regular(path)
        require(path.stat().st_size==pin['bytes'] and sha(path)==pin['sha256'],'downloaded bytes/size');protected[path]=pin['sha256']
    checkpoint=read(proof_path.parent/'CHECKPOINT.json');archive=proof_path.parent/'val394-complete-prefix.tar.gz'
    require(all(checkpoint.get(k) is True for k in ('final_processes_ended','final_journal_complete','inference_controller_PASS'))
        and checkpoint['completed']==checkpoint['selected_denominator']==394 and checkpoint['pending']==checkpoint['unfinished_tail_bytes_excluded']==0,'complete successful paired terminal checkpoint')
    expected=checkpoint['member_pins']
    with tarfile.open(archive,'r:*') as tar:
        members=tar.getmembers();require(len(members)==len(expected)==proof['regular_members'] and len({m.name for m in members})==len(members),'dynamic regular-member inventory')
        for member in members:
            require(member.isfile() and not Path(member.name).is_absolute() and '..' not in Path(member.name).parts and member.name in expected,'safe regular terminal member')
            pin=expected[member.name];require(member.size==pin['bytes'],'terminal member size')
            with tar.extractfile(member) as stream:require(hashlib.file_digest(stream,'sha256').hexdigest()==pin['sha256'],'reopened terminal member hash')
            local=root/member.name;regular(local);require(local.stat().st_size==pin['bytes'] and sha(local)==pin['sha256'],'same extracted member bytes');protected[local]=pin['sha256']
    return checkpoint,protected


def arm_metadata(root,arm,checkpoint):
    required_members(checkpoint)
    run=read(root/'out/inference/RUN.json');result=read(root/'out/inference/RESULT.json');terminal=read(root/'control/inference/terminal.json');pins=read(root/'PINS.json')
    identity=run['identity'];require(identity['arm']==arm and checkpoint['arm']==arm and checkpoint['model_alias']==identity['model_alias']
        and checkpoint['expected_terminal_status']==TERMINAL and all(identity.get(k)==v for k,v in COMMON.items()),'fresh requested arm/common input identity')
    require(result['status']==TERMINAL and result['completed']==result['selected']==394 and result['run_id']==run['run_id']==checkpoint['run_id']
        and result['protected_closure']['unchanged'] is True,'actual generic paired terminal result')
    process_closure(root,'inference',terminal,sha(root/'PINS.json'),pins['files']['runtime.py'],checkpoint['actual_child'],checkpoint['preflight_sha256'])
    protected_closure(result['protected_closure'],True)
    require(sha(root/'PINS.json')==checkpoint['pins_sha256'] and set(pins['files'])=={'infer.py','runtime.py','controller.py','serialization.py'}
        and all(sha(root/n)==pin for n,pin in pins['files'].items()) and identity['runtime_sha256']==pins['files']['runtime.py'] and identity['driver_sha256']==pins['files']['infer.py'],'reviewed per-arm code pins')
    pre=read(root/'out/preflight/RESULT.json');pc=read(root/'control/preflight/terminal.json')
    process_closure(root,'preflight',pc,sha(root/'PINS.json'),pins['files']['runtime.py'])
    protected_closure(pre['protected_closure'],False)
    require(read(root/'out/preflight/RUN.json')['identity']==identity and pc['service_before']==terminal['service_before'],'same preflight/inference input, code and serving process')
    require(sha(root/'out/preflight/RESULT.json')==checkpoint['preflight_sha256'] and pre['status']=='PREFLIGHT_SOURCE_ONLY_PASS'
        and pre['generation_calls']==0 and pre['protected_closure']['unchanged'] is True and pc['status']=='PASS'
        and type(pc['returncode']) is int and pc['returncode']==0 and pc['pins_sha256']==sha(root/'PINS.json') and pc['result_sha256']==sha(root/'out/preflight/RESULT.json'),'matching zero-generation preflight')
    for name,key in [('source/source-freeze.json','source_freeze_sha256'),('source/MANIFEST.json','manifest_sha256'),('source/STUDY_CONFIG.json','config_sha256')]:require(sha(root/name)==COMMON[key],'exact archived source/config/metadata')
    cfg=read(root/'source/STUDY_CONFIG.json');require((cfg['n_samples'],cfg['max_repairs'],cfg['temperature'],cfg['thinking'],cfg['max_tokens'])==(3,2,.6,True,4096) and run['workers']==16,'unchanged generation settings')
    metadata={r['id']:r for r in read(root/'source/MANIFEST.json')['rows'] if r['fold']=='validation'}
    require(len(metadata)==394 and sum(bool(r.get('protected_ID')) for r in metadata.values())==22
        and {r['business_id'] for r in metadata.values()}=={'biz_112','biz_113','biz_127','biz_130'},'full394 and all22 protected contexts')
    require(sha(root/'out/inference/records.jsonl')==result['records_sha256']==checkpoint['complete_prefix_sha256'],'closed complete journal')
    return dict(run=run,service=terminal['service_before'],binding_sha256=pins['binding_sha256'],metadata=metadata,result=result)


def pair_identity(base,adapter):
    b,a=base['run'],adapter['run'];bi,ai=b['identity'],a['identity']
    require(bi.get('arm')=='base' and ai.get('arm')=='adapter' and b['run_id']!=a['run_id'] and bi['model_alias']!=ai['model_alias'],'two distinct fresh arms/aliases/runs')
    require(all(bi.get(k)==ai.get(k)==v for k,v in COMMON.items()) and base['service']==adapter['service'] and base['binding_sha256']==adapter['binding_sha256'],'same common inputs,serving process and reviewed pair binding')
    require(isinstance(base['binding_sha256'],str) and len(base['binding_sha256'])==64 and all(c in '0123456789abcdef' for c in base['binding_sha256']),'actual shared pair binding hash')


def journal_rows(root,arm,meta):
    path=root/'out/inference/records.jsonl';raw=path.read_bytes();require(raw.endswith(b'\n'),'complete newline journal')
    rows=[json.loads(line) for line in raw.splitlines()];wanted=meta['metadata'];require(len(rows)==len({r['id'] for r in rows})==394 and {r['id'] for r in rows}==set(wanted),'no missing/extra/duplicate394 context')
    for row in rows:
        q={k:row[k] for k in ('id','business_id','question','as_of_date')};expected=wanted[row['id']]
        require(row['run_id']==meta['run']['run_id'] and row['arm']==arm and row['data_version']=='8:36'
            and row['business_id']==expected['business_id'] and row['question_sha256']==digest(q)==expected['question_sha256'],'original full question/run/arm identity')
    return rows


def initial_requests(rows,captures,driver):
    counts=dict(model_contexts=0,model_initial_requests=0,source_paths_no_generation=0,inference_errors_without_saved_initials=0)
    for row in rows:
        captured=captures[row['id']]
        if row['status']=='inference_error':
            require(row.get('prediction') is None and row.get('samples')==[] and 'initial_request_parity' not in row,'preserved failed-context route without invented parity')
            counts['inference_errors_without_saved_initials']+=1;continue
        samples=row.get('samples',[]);require(len(samples)==len({s['i'] for s in samples})<=3,'unique bounded initial samples')
        parity=driver.initial_parity(row,captured)
        require(parity==row['initial_request_parity'],'saved frozen initial-request parity matches actual attempts')
        if samples:counts['model_contexts']+=1;counts['model_initial_requests']+=len(samples)
        else:counts['source_paths_no_generation']+=1
    return counts


def pair_proofs(binding_path,binding_pin,map_path,map_pin,metas,deriver_path,parent):
    regular(binding_path);regular(map_path)
    require(sha(binding_path)==binding_pin and sha(map_path)==map_pin,'actual pair binding and explicit relocation pins')
    b=read(binding_path);require(b.get('status')=='ACTUAL_PAIR_BINDING','no pending pair proof')
    d=load(deriver_path,DERIVER,'reviewed_pair_deriver');d.validate_binding(b)
    mapping=read(map_path);require(mapping and all(Path(k).is_absolute() and Path(v).is_absolute() for k,v in mapping.items()),'explicit absolute native-to-local proof relocation')
    protected={binding_path:binding_pin,map_path:map_pin,deriver_path:DERIVER}
    def relocate(path):
        p=Path(path);local=Path(mapping[str(p)]) if str(p) in mapping else p
        require(str(p) in mapping or str(p) in mapping.values(),'proof reads restricted to explicit relocation entries')
        return local
    def checked_sha(path):
        p=relocate(path);regular(p);pin=sha(p);protected[p]=pin;return pin
    # Reuse the reviewed proof logic without changing original native values/argv.
    d.Path=relocate;d.sha=checked_sha;proofs=d.verify_proofs(b)
    identity=Path(mapping[b['adapter_root']])/'adapter_identity.json';regular(identity);protected[identity]=sha(identity)
    service_receipt=read(Path(mapping[b['service_receipt']]))
    model_native=Path(b['service_receipt']).with_name('MODEL_AND_ADAPTER_BEFORE_SERVICE.json')
    require(checked_sha(model_native)==service_receipt['model_and_adapter_proof_sha256'],'actual before-service model/adapter proof chain')
    model_proof=read(relocate(model_native));adapter_identity=read(identity)
    require(model_proof['status']=='PINNED_BASE_AND_FINAL_ADAPTER_VERIFIED_BEFORE_SHARED_SERVICE' and model_proof['checkpoint_sha256']==b['checkpoint_sha256']
        and model_proof['training_complete_sha256']==b['training_complete_sha256'] and model_proof['identity']==adapter_identity['identity']
        and {n:p['sha256'] for n,p in model_proof['model_files'].items()}==MODEL_FILES and model_proof['model_files']['model.safetensors']['bytes']==23919549408,'same pinned seven-file base and final adapter producer')
    require(model_proof['adapter_files']==adapter_identity['files']|{'adapter_identity.json':sha(identity)}
        and all(checked_sha(str(Path(b['adapter_root'])/n))==pin for n,pin in model_proof['adapter_files'].items()),'same exact before-service adapter inventory')
    proofs['model_and_adapter_before_service_sha256']=service_receipt['model_and_adapter_proof_sha256']
    for arm,m in metas.items():
        require(m['binding_sha256']==binding_pin and m['run']['identity']['model_alias']==b[arm+'_alias'],'same actual requested binding/alias')
        service=m['service'];receipt=read(Path(mapping[b['service_receipt']]))
        require(service['receipt_sha256']==b['service_sha256'] and all(service[k]==receipt[k] for k in ('pid','pgid','start_ticks'))
            and service['argv_sha256']==hashlib.sha256(('\0'.join(receipt['argv'])+'\0').encode()).hexdigest(),'same actual serving process/argv and model proof')
    # Derivation needs ordinary source paths; proof verification above remains held.
    d=load(deriver_path,DERIVER,'reviewed_pair_deriver_for_source')
    for name,pin in d.PINS.items():regular(parent/name);require(sha(parent/name)==pin,'reviewed parent generation source');protected[parent/name]=pin
    return b,d,proofs,protected


def scoped_labels(lines,wanted,sp):
    labels={};headers=0
    for line in lines:
        qid=sp.value(line,'id');headers+=1
        if qid in wanted:
            require(qid not in labels,'unique selected label');labels[qid]=json.loads(line)
    require(set(labels)==wanted and headers==3000,'all394 selected reference bodies and3000 headers')
    return labels,dict(reference_headers=headers,selected_reference_bodies=len(labels),outside_validation_reference_bodies=0)


def metrics(scores):
    require(scores and all(type(s) is int and s in {-1,0,1} for s in scores),'official integer grades only')
    return dict(n=len(scores),correct=scores.count(1),wrong=scores.count(-1),abstain=scores.count(0),PA=sum(scores)/len(scores))


def summarize(base,adapter):
    require(len(base)==len(adapter)==394 and set(base)==set(adapter),'fixed paired394 denominator')
    require(all(base[k]['business_id']==adapter[k]['business_id'] for k in base),'paired business identity')
    bm=metrics([r['grade'] for r in base.values()]);am=metrics([r['grade'] for r in adapter.values()]);names={1:'C',-1:'W',0:'A'}
    transitions={a+'->'+b:0 for a in 'CWA' for b in 'CWA'};changed=[]
    for qid in sorted(base):
        b,a=base[qid]['grade'],adapter[qid]['grade'];transitions[names[b]+'->'+names[a]]+=1
        if b!=a:changed.append(dict(id=qid,business_id=base[qid]['business_id'],base_grade=b,adapter_grade=a))
    businesses={}
    for biz in sorted({r['business_id'] for r in base.values()}):
        b=metrics([r['grade'] for r in base.values() if r['business_id']==biz]);a=metrics([r['grade'] for r in adapter.values() if r['business_id']==biz])
        businesses[biz]=dict(base=b,adapter=a,delta_signed=(a['correct']-a['wrong'])-(b['correct']-b['wrong']),delta_PA=a['PA']-b['PA'])
    return dict(base=bm,adapter=am,delta_PA=am['PA']-bm['PA'],transitions=transitions,by_business=businesses,changed=changed)


def main(a):
    inputs=[a.base_root,a.adapter_root,a.base_verification.parent,a.adapter_verification.parent,a.reference,a.evaluator,a.spans,a.capture,a.pair_binding,a.proof_map,a.deriver,a.parent]
    output_guard(a.output,inputs)
    protected={};metas={};journals={}
    for arm in ('base','adapter'):
        root=getattr(a,arm+'_root');checkpoint,pins=verified_download(root,getattr(a,arm+'_verification'),getattr(a,arm+'_verification_sha256'));protected.update(pins);metas[arm]=arm_metadata(root,arm,checkpoint)
    pair_identity(metas['base'],metas['adapter']);require(metas['base']['metadata']==metas['adapter']['metadata'],'same exact394 metadata/protected IDs')
    binding,deriver,proofs,pins=pair_proofs(a.pair_binding,a.pair_binding_sha256,a.proof_map,a.proof_map_sha256,metas,a.deriver,a.parent);protected.update(pins)
    for arm in metas:
        for name,text in deriver.derive(a.parent,binding,arm).items():require((getattr(a,arm+'_root')/name).read_bytes()==text.encode(),'exact reviewed per-arm source derivation')
    regular(a.capture);require(sha(a.capture)==COMMON['capture_sha256'],'same frozen full initial capture metadata');protected[a.capture]=COMMON['capture_sha256']
    captures={r['id']:r for r in read(a.capture)['rows'] if r['id'] in metas['base']['metadata']}
    require(len(captures)==394 and all(r['fold']=='validation' and r['route']=='captured_initial_transport' and r['question_sha256']==metas['base']['metadata'][qid]['question_sha256'] for qid,r in captures.items()),'all394 pinned validation capture metadata')
    driver=load(a.parent/'infer.py',DRIVER,'reviewed_initial_parity');parity={}
    for arm in metas:journals[arm]=journal_rows(getattr(a,arm+'_root'),arm,metas[arm])
    for arm in metas:parity[arm]=initial_requests(journals[arm],captures,driver)
    # Proof files may live outside the downloaded arm roots; protect them too.
    output_guard(a.output,inputs+list(protected))
    # Neither actual reference body is opened until both terminal arms pass above.
    ev=load(a.evaluator,EVALUATOR,'official_eval');sp=load(a.spans,SPANS,'scoped_spans');require(sha(a.reference)==REFERENCE,'unchanged TRAIN reference')
    protected.update({a.evaluator:EVALUATOR,a.spans:SPANS,a.reference:REFERENCE})
    with a.reference.open() as stream:labels,scope=scoped_labels(stream,set(metas['base']['metadata']),sp)
    grades={arm:{r['id']:dict(business_id=r['business_id'],grade=ev.score_single_prediction(r.get('prediction'),labels[r['id']])) for r in rows} for arm,rows in journals.items()}
    report=dict(status='FRESH_PAIRED_FULL_PIPELINE_VAL394_SCORED_AFTER_BOTH_VERIFIED_TERMINALS',**summarize(grades['base'],grades['adapter']),reference_scope=scope,protected_validation_IDs=22,excluded_contexts=0,common_inputs=COMMON,
        arms={arm:dict(run_id=m['run']['run_id'],model_alias=m['run']['identity']['model_alias'],runtime_sha256=m['run']['identity']['runtime_sha256'],driver_sha256=m['run']['identity']['driver_sha256']) for arm,m in metas.items()},
        initial_request_parity=parity,actual_pair_proofs=proofs,pair_binding_sha256=a.pair_binding_sha256,
        evidence={str(p):pin for p,pin in protected.items()},reference_sha256=REFERENCE,evaluator_sha256=EVALUATOR,parent_algorithm_source_sha256=PARENT_SCORER,scoring_code_sha256=sha(__file__),new_generation_or_training_calls=0,public_or_full_TRAIN_accuracy=False)
    require(all(sha(p)==pin for p,pin in protected.items()),'all scoring inputs unchanged')
    a.output.mkdir(parents=True)
    with (a.output/'SCORING.json').open('x') as stream:json.dump(report,stream,indent=2);stream.write('\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('base-root','adapter-root','base-verification','adapter-verification','reference','evaluator','spans','output','capture','pair-binding','proof-map','deriver','parent'):p.add_argument('--'+n,type=Path,required=True)
    for n in ('base-verification-sha256','adapter-verification-sha256','pair-binding-sha256','proof-map-sha256'):p.add_argument('--'+n,required=True)
    main(p.parse_args())
