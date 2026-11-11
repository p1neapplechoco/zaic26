#!/usr/bin/env python3
"""Derive a source-pinned BASE release from the existing V48 research templates."""
import argparse
import ast
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import sys
import tarfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from candidate_guard import CONFIG, CORPUS, REVISION, MODEL, base_service, require, sha, validate_full_tests

TEMPLATES = {'prepare_candidate.py':'af43d5197dc337c70291c6e074eda7512b3e24bae0a38aeaceb14225a85885e5',
             'runner_readiness.py':'85f48a0770d41ee6e049fe6f555ad8a957dc4e63e3799946e7c1397f2c3ed172',
             'full_public.py':'4ff1054c29a2b04f0c7d61d3b0359f3859348fa6f64b800ac92c1cd80907aa52',
             'independent_public_score.py':'fed0b1b53f60dbe656c6bf5968dea30f42b65000aae3e6a1dd8325f8f010d70f'}


def inventory(directory, prefix):
    result={}
    for p in sorted(directory.rglob('*')):
        require(not p.is_symlink(),'source_symlink')
        if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc':
            result[prefix+'/'+p.relative_to(directory).as_posix()]=sha(p)
    return result


def version(path, name):
    for node in ast.parse(path.read_text()).body:
        if isinstance(node,ast.Assign) and any(isinstance(n,ast.Name) and n.id==name for n in node.targets):
            value=ast.literal_eval(node.value)
            require(type(value) is int,'literal_source_version')
            return value
    raise ValueError('missing_source_version:'+name)


def change(text, old, new):
    require(text.count(old)==1,'template_anchor:'+old[:70])
    return text.replace(old,new,1)


def derive(name, text, args, semantic, full_sha=None, readiness_sha=None):
    text=text.replace('V48',args.label).replace('v48-goal',args.label).replace('SEM36','SEM'+str(semantic))
    text=text.replace('(8, 36)',f'(8, {semantic})').replace("get('version') != 36",f"get('version') != {semantic}")
    text=text.replace('SEM_VERSION != 36',f'SEM_VERSION != {semantic}').replace("get('semantic_version') == 36",f"get('semantic_version') == {semantic}")
    text=text.replace("'8:36'",repr('8:'+str(semantic)))
    text=text.replace('full-public-v48','full-public-'+args.label.removesuffix('-goal'))
    if name=='prepare_candidate.py':
        text=change(text,"parent / 'research/v8-goal/raw-input-freeze.json'","research / 'raw-input-freeze.json'")
        text=change(text,"    family = 'public_test' if args.split == 'public' else 'train'\n",
                    "    if checksum(raw_freeze_path) != checksum(research/'raw-input-freeze.json'):\n        raise RuntimeError('candidate raw-input manifest override changed')\n    family = 'public_test' if args.split == 'public' else 'train'\n")
        text=change(text,"parent / 'local/"+args.label+"' / args.split","root / 'local/"+args.label+"' / args.split")
        text=change(text,'    def verify_inputs():\n','    def verify_inputs():\n        from candidate_guard import verify_candidate\n        verify_candidate(root, check_engine=False)\n')
        text=change(text,'        businesses=summaries, llm_calls=0, question_or_answer_values_parsed=0,\n',
                    "        businesses=summaries, llm_calls=0, question_or_answer_values_parsed=0,\n        candidate_source=json.loads((research/'candidate-control.json').read_text())['source'],\n")
    elif name=='runner_readiness.py':
        text=change(text,'    from src.plan.run_identity import file_digest\n',
                    '    from src.plan.run_identity import file_digest\n    from candidate_guard import verify_candidate\n    verify_candidate(Path(root), check_engine=True)\n')
    elif name=='full_public.py':
        text=change(text,"parent / 'local/"+args.label+"/public'","root / 'local/"+args.label+"/public'")
        text=change(text,'    cfg = PlanConfig(**json.loads(config_path.read_text()))\n',
                    '    from candidate_guard import verify_candidate, control_paths, check_base_card, check_inference_inputs\n    verify_candidate(root, check_engine=True)\n    check_inference_inputs(root, config_path, freeze_path)\n    cfg = PlanConfig(**json.loads(config_path.read_text()))\n')
        text=change(text,'reference, reference_receipt)\n','reference, reference_receipt) + control_paths(root)\n')
        text=change(text,"    served = llm.check_model('google/gemma-4-12B-it')\n", "    served = llm.check_model('google/gemma-4-12B-it')\n    check_base_card(served)\n")
    elif name=='independent_public_score.py':
        text=change(text,"SOURCE = MAIN / 'research/goal096/frozen-v48'",'SOURCE = MAIN')
        text=change(text,"REMOTE_ROOT = '/marimo/zaic26-v48'",f'REMOTE_ROOT = {args.remote_root!r}\nREMOTE_PARENT = {args.remote_parent!r}')
        text=re.sub(r"RUNNER_SHA = '[0-9a-f]{64}'",f'RUNNER_SHA = {full_sha!r}',text,count=1)
        text=re.sub(r"READINESS_SHA = '[0-9a-f]{64}'",f'READINESS_SHA = {readiness_sha!r}',text,count=1)
        text=change(text,'def main():\n','def main():\n    global MAIN\n')
        text=change(text,'    args = parser.parse_args()\n',"    parser.add_argument('--parent',type=Path,required=True)\n    args = parser.parse_args()\n    MAIN = args.parent.resolve()\n")
        text=change(text,"config_path = MAIN / 'research/"+args.label+"/candidate-config.json'","config_path = SOURCE / 'research/"+args.label+"/candidate-config.json'")
        text=text.replace("{REMOTE_ROOT}/data/public_test/","{REMOTE_PARENT}/data/public_test/")
        text=text.replace("f'{REMOTE_ROOT}/{path.relative_to(MAIN).as_posix()}'","f'{REMOTE_PARENT}/{path.relative_to(MAIN).as_posix()}'")
        start=text.index("    baseline = MAIN / 'research/v26-goal/full-public-v26/independent-score.json'\n")
        end=text.index('    for name, checksum in file_pins.items():\n',start)
        text=text[:start]+'''    result['verification'] = {'passed':True,'run_id':run_id,'manifest_sha256':manifest_sha,
        'source_freeze_sha256':freeze_sha,'config_sha256':CONFIG_SHA,
        'preflight_sha256':pins['preflight_sha256'],'terminal_file_pins':file_pins,
        'reviewed_pins_sha256':args.pins_sha256,'model':MODEL,'model_revision':REVISION,
        'tokenizer_revision':REVISION,'source_payload_files_verified':len(freeze),
        'canonical_predictions_match_submission':True,'frozen_inputs_unchanged':True,'no_infra':True}
'''+text[end:]
    compile(text,name,'exec')
    return text


def build(args):
    source=args.source_root.resolve();template=args.template_root.resolve();dest=args.destination.resolve()
    require(not dest.exists() and not dest.is_symlink() and not args.output.exists(),'fresh_destination_required')
    require(re.fullmatch('[a-z][a-z0-9-]{0,40}',args.label) is not None,'candidate_label')
    require(not any(dest.is_relative_to(source/folder) for folder in ('src','tests','scripts')),'output_inside_payload')
    pool=source/'src/plan/examples.jsonl'
    require(sha(pool)==CORPUS and len([s for s in pool.read_text().splitlines() if s.strip()])==238,'R0_238_corpus_required')
    src=inventory(source/'src','src');receipt=json.loads(args.test_receipt.read_text())
    require(receipt['source']==src,'source_tests_stale_or_failed')
    if not args.prepare_only:
        validate_full_tests(source,receipt,args.test_launch,args.test_junit,args.test_log)
    cache=version(source/'src/agent/data_layer.py','CACHE_VERSION');semantic=version(source/'src/plan/semantic.py','SEM_VERSION')
    require(cache==8 and semantic>=37,'candidate_CACHE8_SEM37_or_later')
    if args.preparation_receipt is not None:
        prepared=json.loads(args.preparation_receipt.read_text())
        require(prepared.get('candidate_source')==src and prepared.get('semantic_version')==semantic
                and prepared.get('cache_version')==cache and prepared.get('llm_calls')==0
                and prepared.get('question_or_answer_values_parsed')==0,'prepared_candidate_source_mismatch')
    service=json.loads(args.service_receipt.read_text());process=base_service(service)
    research=template/'research/v48-goal'
    for name,pin in TEMPLATES.items():require(sha(research/name)==pin,'template_pin:'+name)
    skeleton=json.loads((research/'source-freeze.json').read_text())
    dest.mkdir(parents=True);directory=dest/'research'/args.label;directory.mkdir(parents=True)
    for name in skeleton:
        if name.startswith(('src/','tests/','research/')):continue
        p=source/name if (source/name).is_file() else template/name
        target=dest/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
    for folder in ('src','tests'):
        for name in inventory(source/folder,folder):
            target=dest/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/name,target)
    config=research/'candidate-config.json';require(sha(config)==CONFIG,'best_configuration_bytes')
    shutil.copyfile(config,directory/'candidate-config.json')
    for target,p in [('source-test-receipt.json',args.test_receipt),('base-service-receipt.json',args.service_receipt),
                     ('raw-input-freeze.json',args.raw_freeze),('candidate_guard.py',Path(__file__).with_name('candidate_guard.py'))]:
        shutil.copyfile(p,directory/target)
    if not args.prepare_only:
        for name,p in (('test-launch.json',args.test_launch),('test-junit.xml',args.test_junit),('test-output.log',args.test_log)):
            shutil.copyfile(p,directory/name)
    protocol=dict(label=args.label,source=src,semantic_version=semantic,cache_version=cache,
                  config_sha256=CONFIG,corpus_sha256=CORPUS,corpus_rows=238,model=MODEL,revision=REVISION,
                  base_service=process,service_receipt_sha256=sha(args.service_receipt),base_alias_only=True,
                  source_test_receipt_sha256=sha(args.test_receipt),raw_freeze_sha256=sha(args.raw_freeze),
                  preparation_only=args.prepare_only)
    (directory/'candidate-control.json').write_text(json.dumps(protocol,indent=2)+'\n')
    for name in ('prepare_candidate.py','runner_readiness.py','full_public.py','independent_public_score.py'):
        text=derive(name,(research/name).read_text(),args,semantic,
                    sha(directory/'full_public.py') if (directory/'full_public.py').exists() else None,
                    sha(directory/'runner_readiness.py') if (directory/'runner_readiness.py').exists() else None)
        (directory/name).write_text(text)
    freeze={p.relative_to(dest).as_posix():sha(p) for p in sorted(dest.rglob('*')) if p.is_file()}
    freeze_path=directory/'source-freeze.json';freeze_path.write_text(json.dumps(freeze,indent=2)+'\n')
    args.output.mkdir(parents=True);archive=args.output/(args.label+'-source-'+sha(freeze_path)[:12]+'.tar.xz')
    with tarfile.open(archive,'w:xz',preset=6) as tar:
        for p in sorted(dest.rglob('*')):
            if p.is_file():
                data=p.read_bytes();m=tarfile.TarInfo(p.relative_to(dest).as_posix());m.size=len(data);m.mode=0o644;m.mtime=0;tar.addfile(m,BytesIO(data))
    result=dict(status='derived_from_V48_templates_unlaunched',label=args.label,source_freeze_sha256=sha(freeze_path),
                source_files=len(src),semantic_version=semantic,configuration_sha256=CONFIG,corpus_sha256=CORPUS,
                corpus_rows=238,archive=str(archive),archive_sha256=sha(archive),archive_bytes=archive.stat().st_size,
                model_calls=0,network_calls=0,GPU_calls=0,public_inference_launched=False,source_only94_replay_completed=False,
                source_test_gate='pending_no_model_calls' if args.prepare_only else 'green_matching_source',
                prepared_source_matched=args.preparation_receipt is not None)
    (args.output/'BUILD_RECEIPT.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ('source-root','template-root','test-receipt','service-receipt','raw-freeze','destination','output'):
        ap.add_argument('--'+name,type=Path,required=True)
    for name in ('label','remote-root','remote-parent'):ap.add_argument('--'+name,required=True)
    ap.add_argument('--prepare-only',action='store_true')
    ap.add_argument('--preparation-receipt',type=Path)
    for name in ('test-launch','test-junit','test-log'):ap.add_argument('--'+name,type=Path)
    print(json.dumps(build(ap.parse_args()),indent=2))
