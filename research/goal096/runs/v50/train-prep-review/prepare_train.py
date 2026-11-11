#!/usr/bin/env python3
"""Candidate-independent raw TRAIN restore projection; model-free selected-source prep."""
import argparse
from collections import Counter
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

RESTORE_TEMPLATE_SHA='b972854bceba66324788a03ec3bbdeff03d22d95544a4d4831906bf526f8b346'
OFFICIAL_ZIP_SHA='c1adbc654a301c30e4cf20b55d301381025f49db1162d88322b552d7472fea01'
R0_SHA='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
CONFIG_SHA='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
sys.dont_write_bytecode=True


def require(v,reason):
    if not v:raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def rows(path):return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]


def exposure(questions,bank,splits):
    context=lambda q:tuple(q[k] for k in ('business_id','question','as_of_date'))
    contexts={context(q) for q in bank};texts={q['question'] for q in bank}
    def count(qs):return {'questions':len(qs),'exact_context':sum(context(q) in contexts for q in qs),
        'exact_text':sum(q['question'] in texts for q in qs),
        'other_business_exact_text_available':sum(any(e['question']==q['question'] and e['business_id']!=q['business_id'] for e in bank) for q in qs)}
    return {'all':count(questions),'dev':count([q for q in questions if q['business_id'] in splits['dev']]),
        'holdout':count([q for q in questions if q['business_id'] in splits['holdout']]),
        'bank_rows':len(bank),'bank_unique_contexts':len(contexts),'bank_unique_texts':len(texts),
        'bank_businesses':len({q['business_id'] for q in bank}),'optimizer_updates':0,
        'actual_selected_demonstrations_measured':False,
        'meaning':'Fixed demonstration-bank membership is not optimizer training. Own-business examples are excluded; selected exposure requires runtime audits.'}


def project_raw(split,raw,splits):
    businesses=sorted(splits['dev']+splits['holdout']);files={}
    for name,pin in raw.items():
        if name in {'questions.jsonl','answers.jsonl'}:continue
        parts=Path(name).parts
        require(name in {'calendar.csv','rulebook.md'} or len(parts)==3 and parts[0]=='data' and parts[1] in businesses,
                'raw_source_allowlist')
        p=split/name;require(p.is_file() and not p.is_symlink() and sha(p)==pin,'raw_source_pin')
        files[name]={'sha256':pin,'bytes':p.stat().st_size}
    return {'format':1,'split':'train','businesses':businesses,'files':files,
        'business_roles':{'DEV':splits['dev'],'HOLDOUT':splits['holdout']},
        'official_archive_sha256':OFFICIAL_ZIP_SHA,'QA_payloads_selected':0,
        'QA_roles':{'questions':{'sha256':raw['questions.jsonl'],'role':'question-only runtime input; not restored by this helper'},
                    'answers':{'sha256':raw['answers.jsonl'],'role':'external evaluation-only gold; not restored or decoded by this helper'}}}


def derive_restorer(path):
    require(sha(path)==RESTORE_TEMPLATE_SHA,'reviewed_raw_restorer_template')
    text=Path(path).read_text().replace('DEV','TRAIN')
    text=text.replace('QA_or_holdout_payloads_opened','QA_payloads_opened')
    old='    archive_before = sha(archive)\n';require(text.count(old)==1,'restorer_archive_anchor')
    text=text.replace(old,old+"    require(archive_before == manifest['official_archive_sha256'], 'official archive SHA mismatch')\n")
    old="'businesses': manifest['businesses'], 'canonicalized_names': canonicalized,"
    require(text.count(old)==1,'restorer_role_anchor')
    text=text.replace(old,old+"\n                'business_roles': manifest['business_roles'],")
    text=text.replace('Never open or parse excluded QA/HOLDOUT payloads.','Never open or parse excluded QA payloads; selected HOLDOUT raw sources are allowed.')
    compile(text,'restore_train_sources.py','exec')
    return text


def generate(args):
    require(not args.output.exists(),'fresh_helper_output')
    raw=json.loads(args.raw_freeze.read_text())['train'];splits=json.loads(args.splits.read_text())
    manifest=project_raw(args.split,raw,splits)
    require(len(manifest['businesses'])==30 and len(manifest['files'])==160,'TRAIN30_raw160')
    questions=rows(args.split/'questions.jsonl');bank=rows(args.examples)
    require(sha(args.examples)==R0_SHA and len(bank)==238,'fixed_R0_238')
    stats=exposure(questions,bank,splits)
    require(stats['all']['questions']==3000 and stats['dev']['questions']==1897 and stats['holdout']['questions']==1103,'TRAIN3000_partition')
    args.output.mkdir(parents=True)
    for name,value in [('raw30-manifest.json',manifest),('EXPOSURE.json',stats)]:
        (args.output/name).write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n')
    (args.output/'restore_train_sources.py').write_text(derive_restorer(args.restore_template))
    result={'status':'raw_only_helpers_generated_no_restore_or_preparation_launched','source_files':160,
        'raw_source_bytes':sum(p['bytes'] for p in manifest['files'].values()),'DEV_businesses':20,'HOLDOUT_businesses':10,
        'answer_payloads_opened':0,'question_payloads_decoded_for_overlap':1,'model_calls':0,
        'files':{p.name:{'bytes':p.stat().st_size,'sha256':sha(p)} for p in args.output.iterdir() if p.is_file()}}
    (args.output/'HELPER_PINS.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def prepare(args):
    require(sha(args.manifest)==args.manifest_sha256,'raw_manifest_pin')
    manifest=json.loads(args.manifest.read_text());split=args.split.resolve();root=args.root.resolve();research=root/'research'/args.label
    require(len(manifest['files'])==160 and len(manifest['businesses'])==30,'TRAIN30_raw160')
    require(not (split/'questions.jsonl').exists() and not (split/'answers.jsonl').exists(),'source_only_preparation_no_QA_files')
    freeze=research/'source-freeze.json';require(sha(freeze)==args.freeze_sha256,'selected_candidate_freeze')
    pins=json.loads(freeze.read_text());require(all(sha(root/n)==pin for n,pin in pins.items()),'selected_payload_changed')
    require(sha(root/'src/plan/examples.jsonl')==R0_SHA and sha(research/'candidate-config.json')==CONFIG_SHA,'selected_R0_config')
    def verify():
        actual={p.relative_to(split).as_posix():sha(p) for p in split.rglob('*') if p.is_file()}
        require(actual=={n:p['sha256'] for n,p in manifest['files'].items()},'all_raw_only_split_bytes')
    verify();require(not args.work.exists() and not args.output.exists(),'fresh_native_preparation')
    require(importlib.metadata.version('duckdb')=='1.5.4','native_DuckDB1.5.4_required')
    os.environ.update(CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1');sys.path.insert(0,str(root))
    import src
    from src.agent.data_layer import CACHE_VERSION
    from src.plan.semantic import SEM_VERSION,load_semantic
    from src.plan.submit import prepare as stock_prepare
    require(Path(src.__file__).resolve().parent==root/'src' and CACHE_VERSION==8 and SEM_VERSION==args.semantic_version,'selected_source_versions')
    databases,failed=stock_prepare(split,manifest['businesses'],args.work,llm=None)
    require(not any((args.work/'metadata').rglob('*.json')),'no_metadata_model_cards')
    contexts={b:{'raw_db':sha(raw),'raw_meta':sha(raw.with_suffix('.meta.json')),
                 'semantic_db':sha(args.work/'sem'/(b+'.sem.duckdb')),'semantic_json':sha(args.work/'sem'/(b+'.semantic.json')),
                 'status':load_semantic(args.work/'sem',b).status} for b,raw in databases.items()}
    prepared_files={p.relative_to(args.work).as_posix():sha(p) for folder in ('db','sem','metadata')
                    for p in (args.work/folder).rglob('*') if p.is_file()}
    bridge={'source':args.freeze_sha256,'config':CONFIG_SHA,'raw_freeze':args.manifest_sha256,
            'businesses':manifest['businesses'],'preparation_llm_calls':0,'metadata_cards_supplied':False,
            'databases':{b:str(p) for b,p in databases.items()},'failed':failed,'prepared_files':prepared_files,
            'scope':'V38 source-only preparation schema bridge; selected source/version still requires derived TRAIN runner pins.'}
    verify();require(all(sha(root/n)==pin for n,pin in pins.items()),'selected_payload_changed_during_preparation')
    result={'status':'selected_source_only_TRAIN30_prepared_no_inference','source_freeze_sha256':args.freeze_sha256,
        'cache_version':8,'semantic_version':SEM_VERSION,'raw_manifest_sha256':args.manifest_sha256,
        'business_roles':manifest['business_roles'],'ready_businesses':len(databases),'failed':failed,'contexts':contexts,
        'QA_payloads_opened':0,'metadata_model_calls':0,'model_calls':0,'questions_or_answers_decoded':0,'inference_launched':False}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2)+'\n')
    (args.work/'preparation.json').write_text(json.dumps(bridge,indent=2)+'\n')
    require(not failed and len(databases)==30,'TRAIN30_preparation_incomplete_receipt_saved')
    return result


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest='mode',required=True)
    gen=sub.add_parser('generate')
    for n in ('split','raw-freeze','splits','examples','restore-template','output'):gen.add_argument('--'+n,type=Path,required=True)
    prep=sub.add_parser('prepare')
    for n in ('root','split','manifest','work','output'):prep.add_argument('--'+n,type=Path,required=True)
    for n in ('label','freeze-sha256','manifest-sha256'):prep.add_argument('--'+n,required=True)
    prep.add_argument('--semantic-version',type=int,choices=(36,37),required=True)
    a=ap.parse_args();print(json.dumps(generate(a) if a.mode=='generate' else prepare(a),indent=2))
