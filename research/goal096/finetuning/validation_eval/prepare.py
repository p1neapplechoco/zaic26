#!/usr/bin/env python3
"""Freeze question-only validation inputs; bind a completed native source export."""
import argparse
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
spec = importlib.util.spec_from_file_location('paired_validation', HERE / 'evaluate.py')
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


def freeze_questions():
    target_path = ROOT / 'local/goal096-native-parity/bundle-v1/targets.jsonl'
    controls = json.loads(target_path.with_name('controls.json').read_text())
    ev.require(controls['source_freeze_sha256'] == ev.FREEZE, 'V48_question_source')
    targets = [r for r in ev.read(target_path) if r['split'] == 'validation']
    questions = [{'id':r['teacher_id'], **{k:r[k] for k in ('business_id','question','as_of_date')}} for r in targets]
    ev.require(len(questions) == len({q['id'] for q in questions}) == 94, 'all94_questions')
    partitions = {r['question_id']:r['partition'] for r in ev.read(ROOT / 'research/goal096/dev-certification/accepted-validation.jsonl')}
    ev.require(not (HERE / 'questions.jsonl').exists(), 'fresh_question_freeze')
    ev.write_rows(HERE / 'questions.jsonl', questions)
    ev.write(HERE / 'questions.meta.json', dict(n=94, DEV=88, fictional=6,
        source_freeze_sha256=ev.FREEZE, questions_sha256=ev.sha(HERE / 'questions.jsonl'),
        question_ids=[q['id'] for q in questions],
        partitions={q['id']:partitions.get(q['id'],'synthetic_validation') for q in questions},
        allowed_businesses=sorted({q['business_id'] for q in questions}),
        loss_quarantined_question_ids=[r['teacher_id'] for r in targets if r['cpu_status']=='quarantine'],
        source_native_bundle_manifest_sha256='466f18d4bda006891a21b8662c58e5b3f510b6a8aeada68214c77292bac1c9ca',
        questions_contain_only=['id','business_id','question','as_of_date'], model_calls=0))
    return {'questions':94,'questions_sha256':ev.sha(HERE/'questions.jsonl'),'meta_sha256':ev.sha(HERE/'questions.meta.json')}


def build(args):
    ev.require(not args.output.exists(), 'fresh_evaluation_inputs')
    source, bundle, work, dataset = args.source_root.resolve(), args.native_bundle.resolve(), args.native_work.resolve(), args.native_dataset.resolve()
    ev.frozen_config(source)
    native = ev.pinned(args.native_receipt,args.native_receipt_sha256)
    expected = {'status':'native_context_export_verified','source_freeze_sha256':ev.FREEZE,
        'model_revision':ev.REVISION,'retrieval_pool_sha256':ev.POOL,'all_247_targets_terminal':True,
        'source_typed_execution_matches':247,'request_source_gate_decisions_match_CPU':True,
        'quarantine_unchanged':True,'teacher_loss_counts':{'train':153,'validation':93},
        'pipeline_validation_denominator':94,'native_export_rows_roundtrip_verified':True,
        'input_pins_unchanged':True,'derivation':'explicit_native_reexport'}
    for key,value in expected.items():
        ev.require(native.get(key)==value,'native_preparation_gate:'+key)
    ev.require(native['native_runtime']['duckdb']=='1.5.4','native_DuckDB1.5.4')
    controls=json.loads((bundle/'controls.json').read_text())
    ev.require(ev.sha(bundle/'manifest.json')==native['bundle_manifest_sha256'],'native_source_bundle_pin')
    ev.require(ev.sha(dataset/'manifest.json')==native['dataset_manifest_sha256'],'native_dataset_manifest_pin')
    manifest=json.loads((dataset/'manifest.json').read_text())  # Hash metadata only; no validation plans/answers.
    ev.require(manifest['source_files']==controls['source_files'],'native_source58')
    ev.check_model_files(args.model_root.resolve())
    questions=ev.read(HERE/'questions.jsonl');meta=json.loads((HERE/'questions.meta.json').read_text())
    ev.require(ev.sha(HERE/'questions.jsonl')==meta['questions_sha256'] and len(questions)==94,'question_only_freeze')
    ev.require(all(set(q)=={'id','business_id','question','as_of_date'} for q in questions),'no_reference_fields_in_questions')
    ev.require(ev.sha(dataset/'retrieval.train.jsonl')==ev.POOL,'same153_pool')
    pool=ev.read(dataset/'retrieval.train.jsonl')
    context=lambda r:(r['business_id'],r['question'],r['as_of_date'])
    ev.require(len(pool)==153 and not {context(q) for q in questions}&{context(r) for r in pool},'validation_demonstration_leak')
    fixed={str(source/name):pin for name,pin in controls['source_files'].items()}
    for parent in (bundle,work,dataset,args.dev_split.resolve()):
        for path in parent.rglob('*'):
            ev.require(not path.is_symlink(),'immutable_input_symlink')
            if path.is_file():
                ev.require(path.suffix!='.wal' and not path.name.endswith('.tmp'),'changing_native_inputs')
                fixed[str(path.resolve())]=ev.sha(path)
    for path in [source/'research/v48-goal/source-freeze.json',source/'research/v48-goal/candidate-config.json',
                 args.native_receipt.resolve(),HERE/'questions.jsonl',HERE/'questions.meta.json',HERE/'evaluate.py',HERE/'prepare.py']:
        fixed[str(path.resolve())]=ev.sha(path)
    for name,pin in ev.MODEL_FILES.items():
        fixed[str(args.model_root.resolve()/name)]=pin
    inputs=dict(format=1,source_root=str(source),source_freeze_sha256=ev.FREEZE,model_revision=ev.REVISION,
        config_sha256=ev.CONFIG,retrieval_pool_sha256=ev.POOL,model_root=str(args.model_root.resolve()),
        native_bundle=str(bundle),native_work=str(work),native_dataset=str(dataset),
        dev_split=str(args.dev_split.resolve()),native_receipt=str(args.native_receipt.resolve()),
        native_receipt_sha256=args.native_receipt_sha256,dataset_manifest_sha256=native['dataset_manifest_sha256'],
        questions=str(HERE/'questions.jsonl'),question_meta=str(HERE/'questions.meta.json'),
        validation_businesses=meta['allowed_businesses'],DEV_businesses=sorted(controls['DEV_sources']),
        fictional_businesses=sorted(controls['fictional_sources']),fixed_files=fixed,
        reference_contents_parsed=False,parameter_updates=0)
    ev.snapshot(inputs)
    ev.write(args.output,inputs)
    return {'status':'frozen94_native_evaluation_inputs','inputs_sha256':ev.sha(args.output),'questions':94,
            'validation_answers_or_plans_parsed':False,'model_calls':0}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--freeze-questions',action='store_true')
    for name in ['source-root','native-bundle','native-work','native-dataset','dev-split','native-receipt','model-root','output']:
        parser.add_argument('--'+name,type=Path)
    parser.add_argument('--native-receipt-sha256')
    args=parser.parse_args()
    if args.freeze_questions:
        result=freeze_questions()
    else:
        ev.require(all(getattr(args,n) is not None for n in ['source_root','native_bundle','native_work','native_dataset','dev_split','native_receipt','native_receipt_sha256','model_root','output']),'all_native_inputs_required')
        result=build(args)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
