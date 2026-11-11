#!/usr/bin/env python3
"""Seal portable text inputs for native replay; no model, GPU, or source rebuilding."""
from datetime import date, timedelta
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def build():
    exporter = module(HERE.parent / 'current-export/export.py', 'sealed_cpu_exporter')
    native = module(HERE / 'worker.py', 'native_bundle_helpers')
    require, sha, digest = exporter.require, exporter.sha, exporter.digest
    inputs = exporter.load_inputs()  # Frozen V48 imports and original certification pins.
    dataset = ROOT / 'local/goal096-current-export/dataset-v1'
    manifest = json.loads((dataset / 'manifest.json').read_text())
    require(sha(dataset / 'manifest.json') == native.CPU_MANIFEST, 'CPU_dataset_pin')
    for name, expected in manifest['files'].items():
        require(sha(dataset / name) == expected, 'CPU_artifact_pin')
    baseline = {r['teacher_id']: r for r in exporter.read_rows(dataset / 'train.jsonl') + exporter.read_rows(dataset / 'validation.jsonl')}
    receipts = {r['teacher_id']: r for r in exporter.read_rows(dataset / 'replay-receipts.jsonl')}
    stage = ROOT / 'local/goal096-native-parity/bundle-v1'
    require(not stage.exists(), 'fresh_bundle_stage')
    stage.mkdir(parents=True)
    def write(name, value):
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n')
    def copy(source, name):
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    copy(HERE / 'worker.py', 'worker.py')
    copy(ROOT / 'research/goal096/finetuning/export_initial_plans.py', 'helpers/export_initial_plans.py')
    copy(ROOT / 'research/goal096/finetuning/pilot_runner/runner.py', 'helpers/runner.py')
    worlds, case_pins = {}, {}
    for row in inputs['synthetic_train'] + inputs['synthetic_validation']:
        world = exporter.helpers.authored_world(row)
        source = ROOT / 'local/goal096-teaching' / row['business_id'] / row['teacher_id'].split(':', 1)[1] / 'base/source'
        exporter.helpers.verify_source_files(row, source)
        case_pins[row['teacher_id']] = {'business_id': row['business_id'], 'physical_file_sha256': row['source_file_pins']}
        if row['business_id'] in worlds:
            require(worlds[row['business_id']]['physical_file_sha256'] == row['source_file_pins'], 'same_world_source_drift')
            continue
        biz = row['business_id']
        worlds[biz] = {'physical_file_sha256': row['source_file_pins'], 'source_bundle_sha256': row['source_bundle_sha256']}
        for name in row['source_file_pins']:
            copy(source / name, 'fictional/' + biz + '/data/' + biz + '/' + name)
        split = stage / 'fictional' / biz
        copy(ROOT / inputs['synthetic_manifest']['policy_path'], 'fictional/' + biz + '/rulebook.md')
        first, last = date.fromisoformat(world['calendar_start']), date.fromisoformat(world['calendar_end'])
        days = [first + timedelta(days=i) for i in range((last-first).days + 1)]
        import pandas as pd
        pd.DataFrame({'date': list(map(str, days)), 'weekday': [d.isoweekday() for d in days],
                      'holiday': [''] * len(days)}).to_csv(split / 'calendar.csv', index=False)
    targets, supplement = [], []
    for split in ('train', 'validation'):
        for teacher in inputs[split]:
            tid = exporter.teacher_id(teacher)
            receipt = receipts[tid]
            if 'teacher_id' in teacher:
                expected = inputs['certificates'][tid]['target_execution_sha256']
            else:
                expected = digest(inputs['dev_receipts'][tid]['native_prediction'])
            if tid in baseline:
                certificates = receipt['source_preflight']
                cpu_decisions = native.gate_decisions(certificates, [], [])
            else:
                # Diagnostic reconstruction only: this never promotes a quarantined loss target.
                from src.plan.pipeline import PlanPipeline
                from src.plan.intent import check_intent
                from src.plan.scope import check_scope
                from src.plan.engine import evaluate
                work = ROOT / 'local/goal096-current-export/native-v1' / teacher['business_id']
                raw = work / 'raw' / (teacher['business_id'] + '.duckdb')
                pipe = PlanPipeline(work / 'split', {teacher['business_id']: raw}, work / 'semantic', None, inputs['pool'])
                sem, names = pipe._sem_names(teacher['business_id'])
                q = exporter.question(teacher)
                messages, response, audit, (_, intent, _, _) = exporter.initial_context(pipe, q, inputs['config'])
                certs = pipe._source_preflight(q)
                findings = check_intent(teacher['plan'], intent, as_of=teacher['as_of_date'], calendar=pipe.cal)
                scope = check_scope(teacher['plan'], teacher['question'], names, deterministic_intent=intent)
                cpu_decisions = native.gate_decisions(certs, findings, scope)
                require(digest(evaluate(teacher['plan'], sem, names, teacher['as_of_date'], pipe.cal)) == expected, 'quarantine_source_execution_drift')
                encoded = exporter.encode_target(exporter.load_tokenizer(), messages, teacher['plan'], 16384)
                direct = pipe._execute_source_plan(q, inputs['config'], intent, certs)
                extra = dict(teacher_id=tid, business_id=teacher['business_id'], split=split,
                    messages=messages, response_format=response, **encoded,
                    provenance={'profile_sha256': digest(sem.profile),
                        'deterministic_branch_replayed_with_result': bool(direct and 'answer' in direct),
                        'retrieved_teacher_ids': exporter.selected_ids([inputs['pool'].rows[a['row_index']] for a in audit], teacher, inputs),
                        'diagnostic_quarantine_context_only': True})
                supplement.append(extra)
            targets.append({**{k: teacher[k] for k in ('business_id', 'question', 'as_of_date', 'plan')},
                'teacher_id': tid, 'split': split, 'cpu_status': receipt['status'],
                'cpu_gate_decisions': cpu_decisions, 'expected_execution_sha256': expected,
                'request_certificate_sha256': baseline.get(tid, {}).get('provenance', {}).get('request_certificate_sha256')})
    for name, values in [('targets.jsonl', targets), ('CPU-quarantine-context.jsonl', supplement),
                         ('reserved-validation-contexts.jsonl', [{k:r[k] for k in ('business_id','question','as_of_date')} for r in inputs['reserved']])]:
        (stage / name).write_text(''.join(json.dumps(v, ensure_ascii=False, default=str)+'\n' for v in values))
    write('controls.json', dict(source_freeze_sha256=native.FREEZE, cpu_dataset_manifest_sha256=native.CPU_MANIFEST,
        retrieval_pool_sha256=native.POOL, model_revision=native.REVISION, tokenizer=exporter.TOKENIZER_PINS,
        config=manifest['config'], config_sha256=manifest['config_sha256'], source_files=inputs['source'],
        DEV_sources=inputs['dev_provenance']['businesses'], DEV_policy_sha256=inputs['dev_provenance']['policy_sha256'],
        DEV_calendar_sha256=inputs['dev_provenance']['calendar_sha256'], fictional_sources=worlds,
        fictional_case_bindings=case_pins, pipeline_validation_denominator=94,
        original_certification_inputs={'DEV_summary_sha256': exporter.data_gate.DEV_SUMMARY_SHA,
                                      'synthetic_manifest_sha256': exporter.data_gate.SYNTHETIC_MANIFEST_SHA}))
    files = {p.relative_to(stage).as_posix(): sha(p) for p in sorted(stage.rglob('*')) if p.is_file()}
    write('manifest.json', dict(kind='V48_native_CPU_replay_inputs_no_training', files=files,
        targets=247, train=153, pipeline_validation=94, CPU_loss_validation=93,
        fictional_worlds=6, fictional_case_sources=24, binary_caches_included=False,
        source_freeze_sha256=native.FREEZE, builder_sha256=sha(Path(__file__)), model_calls=0, optimizer_steps=0))
    archive = stage.parent / ('native-parity-v48-' + sha(stage / 'manifest.json')[:12] + '.tar.xz')
    require(not archive.exists(), 'fresh_bundle_archive')
    with tarfile.open(archive, 'w:xz', preset=6) as tar:
        for path in sorted(stage.rglob('*')):
            if path.is_file():
                data = path.read_bytes()
                member = tarfile.TarInfo(path.relative_to(stage).as_posix())
                member.size, member.mode, member.mtime = len(data), 0o600, 0
                tar.addfile(member, io.BytesIO(data))
    with tarfile.open(archive) as tar:
        seen = set()
        for member in tar:
            require(member.isfile() and member.name not in seen and '..' not in Path(member.name).parts, 'safe_regular_bundle')
            data = tar.extractfile(member).read()
            require(hashlib.sha256(data).hexdigest() == sha(stage / member.name), 'archive_payload_pin')
            seen.add(member.name)
    receipt = dict(status='portable_native_replay_bundle_verified', stage=str(stage.relative_to(ROOT)),
        archive=str(archive.relative_to(ROOT)), archive_sha256=sha(archive), archive_bytes=archive.stat().st_size,
        bundle_manifest_sha256=sha(stage / 'manifest.json'), worker_sha256=sha(HERE / 'worker.py'),
        targets=247, source_contexts=26, model_calls=0, optimizer_steps=0, native_runtime_executed=False,
        files=files)
    (HERE / 'BUNDLE_RECEIPT.json').write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps({k:v for k,v in receipt.items() if k!='files'}, indent=2))


if __name__ == '__main__':
    build()
