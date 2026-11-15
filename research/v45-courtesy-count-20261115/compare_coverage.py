"""Label-blind full-cohort coverage for the isolated courtesy source58 delta."""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import date
import hashlib
import importlib.util
import json
import math
from pathlib import Path, PurePosixPath
import re

COHORTS = {'train100': (100, 10, 70, 40), 'public1000': (1000, 14, 97, 56)}
ARMS = ('baseline', 'candidate')
CANDIDATE_SHA = 'f763d8c700c0b63e12a541a6ac803c8035b4cf66e91fb60d676c214d3e3ca181'
FREEZE_SHA = '41eafb4c3ab7f0aea1e1d838b5f6e2dd3a0a00ff2ffa8a21b7b9f54549dddb9f'
PINS = {
    'runtime/native_arm.py': 'be75f5ee7467b301a25ac90069bd3de995af48230b31efa5a696870abe724d9c',
    'runtime/matched_arm.py': 'd36739b9e73458f56a2a687ad1f368946b30355796af8d129726a18fabffc73e',
    'runtime/matched_hints.py': '9cd96ac647e668d68a335dfc775f8e4d8a51e9808612cb096ec73f3297ba1924',
    'runtime/native_control.py': '2600057ac4c715eef97b8f4efc9ebb90544beafa8111e5b43e08f7afb723cf2c',
    'runtime/original_compare_coverage.py': 'a258d118230e8542ac5ef2cbeaa89e1fadd29ecd1064917beffc4ffa93bf03c8',
    'runtime/support/protocol.py': 'd770450cc1671e805586bc74bcf23aa1621921777ccd4c44edea2cc7d93501c1',
    'runtime/support/run_study.py': '2b064282288c8c7598e8c5f1844aeb0ebe1a6fd9bf0d3c7f32c74e7d71c45466',
    'trace_compare.py': '32133f31f73e6e52cc708f628718f1ccb469eeb998b7fd0328709b6bd74ff239',
    'CANDIDATE.json': CANDIDATE_SHA,
}
CONTEXT = {'INPUTS.json', 'context/MATCHED_HINTS.json', 'context/ORIGIN_AUDIT.json', 'context/ORIGIN_COMPARISON.json'}
CONTROLS = ('runtime/matched_arm.py', 'runtime/matched_hints.py', 'runtime/native_control.py',
            'context/MATCHED_HINTS.json', 'CANDIDATE.json')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate JSON key')
            result[key] = value
        return result
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique)


def member(root, name):
    require(isinstance(name, str) and name and '\\' not in name and '\x00' not in name
            and not PurePosixPath(name).is_absolute() and PurePosixPath(name).as_posix() == name
            and all(part not in {'', '.', '..'} for part in name.split('/')), 'unsafe CODE/member path')
    path = root
    for part in PurePosixPath(name).parts:
        path = path / part
        require(not path.is_symlink(), 'CODE/member symlink forbidden')
    require(path.resolve().is_relative_to(root), 'CODE/member escapes root')
    return path


def verify_code(root):
    code = read(member(root, 'CODE.json'))
    require(isinstance(code, dict) and PINS.keys() | CONTEXT <= code.keys(), 'CODE inventory incomplete')
    require(all(code.get(name) == pin for name, pin in PINS.items()), 'approved runtime/candidate CODE pin differs')
    for name, pin in code.items():
        require(isinstance(pin, str) and re.fullmatch('[0-9a-f]{64}', pin), 'invalid CODE pin')
        path = member(root, name)
        require(path.is_file() and sha(path) == pin, 'CODE file hash differs: ' + name)
    return code, sha(root / 'CODE.json')


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def closed(root):
    launch, exit_row, state, exits = (read(root / (n + '.json')) for n in
                                     ('worker-launch', 'worker-exit', 'state', 'arm-exits'))
    require(type(exit_row.get('returncode')) is int and exit_row['returncode'] == 0
            and type(exit_row.get('pid')) is int and exit_row['pid'] > 0
            and type(launch.get('pid')) is int and launch['pid'] == exit_row['pid']
            and launch.get('credential_environment_present') is False
            and launch.get('network') == 'private loopback-only namespace', 'actual worker exit/launch differs')
    require(state.get('phase') == 'COMPLETE' and type(state.get('model_calls')) is int
            and state['model_calls'] == 0 and state.get('code_pins_unchanged') is True, 'coverage worker incomplete')
    expected = {f'{c}-{a}' for c in COHORTS for a in ARMS}
    require(set(exits) == expected and all(type(e.get('returncode')) is int and e['returncode'] == 0
            and type(e.get('pid')) is int and e['pid'] > 0 for e in exits.values()), 'actual arm exit differs')
    wall = read(root / 'worker-finish.json').get('wall_s')
    require(type(wall) in (int, float) and math.isfinite(wall) and wall >= 0
            and read(root / 'read-only-inputs.json').get('network_interfaces') == ['lo'], 'worker finish/network differs')


def proof_values(q):
    return {'measure': 'debt_left', 'period': {'kind': 'until', 'date': q['as_of_date']},
            'grouping': 'customer', 'output': {'type': 'number', 'output': 'count'}, 'predicates': []}


def validate_exposure(a, b, prepared, trace):
    q = b['question_metadata']; fields = b['contract']['fields']; values = proof_values(q)
    require(q['question'].casefold().startswith('cho hỏi ') and date.fromisoformat(q['as_of_date']).isoformat() == q['as_of_date']
            and b['new_proof_names'] == ['courtesy.debt_count'] and a['new_proof_names'] == []
            and b['contract'].get('origin') == 'deterministic' and b['contract'].get('version') == 1
            and not a['contract']['fields'].get('predicates', {}).get('debt_snapshot_cutoff'), 'courtesy proof provenance differs')
    require(set(a['contract']) == set(b['contract']) and set(a['contract']['fields']) == set(fields)
            and all(a['contract']['fields'][k] == fields[k] for k in fields if k not in values), 'unrelated contract changed')
    evidence = fields['predicates'].get('evidence')
    require(isinstance(evidence, list) and len(evidence) > 1 and evidence[0] == {
        'source': 'question', 'start': 0, 'end': len(q['question']), 'text': q['question']}, 'courtesy question evidence differs')
    bindings = prepared['businesses'][q['business_id']]['semantic_metadata'].get('profile', {}).get('source_bindings', [])
    for item in evidence[1:]:
        match = re.fullmatch(r'/source_bindings/(\d+)', item.get('pointer', ''))
        require(item.get('source') == 'semantic' and match is not None and int(match[1]) < len(bindings)
                and item.get('source_id') in bindings[int(match[1])].get('source_identities', []), 'courtesy semantic evidence differs')
    for key, value in values.items():
        expected = {'state': 'known', 'value': value, 'evidence': evidence}
        if key == 'predicates': expected.update(exact=True, debt_snapshot_cutoff=q['as_of_date'])
        require(fields[key] == expected, 'courtesy typed count proof differs')
    allowed = {'contract', 'contract_sha256', 'new_proof_names', 'request', 'request_sha256', 'messages_sha256',
               'schema_sha256', 'outcome', 'selected_examples', 'example_audit', 'native_result'}
    require(set(b) == set(a) | {'native_result'} and all(a[k] == b[k] for k in set(a) - allowed)
            and a['outcome'] == 'planner_request' and b['outcome'] == 'source_plan'
            and b['request'] is None and b['selected_examples'] == b['example_audit'] == [], 'courtesy proof was not consumed directly')
    result = b['native_result']; direct = result.get('source_plan')
    desired = {'type': 'number', 'measure': 'debt_left', 'period': values['period'], 'where': [],
               'by': 'customer', 'pick': {'output': 'count'}}
    require(all(result.get(k) == v for k, v in q.items()) and result.get('status') == 'source_plan'
            and result.get('intent') == b['contract'] and result.get('samples') == [] and result.get('entities') == []
            and type(direct) is dict and set(direct) == {'plan', 'answer', 'sql'} and direct['plan'] == desired
            and direct['answer'] == result.get('prediction'), 'courtesy direct count plan/answer differs')
    sql = direct['sql']
    require(type(sql) is list and sql and all(trace._complete_rows(t) for t in sql), 'complete courtesy SQL trace required')
    groups = sql[-1]
    require(trace._unordered_query(groups['sql']) and groups['sql'].lstrip().startswith('SELECT ckey AS k,')
            and groups['params'] and all(p == q['as_of_date'] for p in groups['params']), 'courtesy customer group trace differs')
    rows = groups['rows']
    require(all(len(r) == 2 and type(r[0]) is str and r[0] and type(r[1]) in (int, float)
                and math.isfinite(r[1]) and r[1] > 0 for r in rows)
            and len({r[0] for r in rows}) == len(rows), 'courtesy customer group rows differ')
    require(direct['answer'] == {'type': 'number', 'answer': len(rows)}
            and type(direct['answer']['answer']) is int, 'courtesy prediction is not the executed group count')


def compare(study):
    root = Path(study).resolve(); code, code_sha = verify_code(root)
    legacy = module(root / 'runtime/original_compare_coverage.py', '_courtesy_original_comparison')
    native = module(root / 'runtime/native_arm.py', '_courtesy_original_native')
    control = module(root / 'runtime/native_control.py', '_courtesy_native_control')
    hints = module(root / 'runtime/matched_hints.py', '_courtesy_original_hints')
    trace = module(root / 'trace_compare.py', '_courtesy_direct_trace')
    inputs = read(root / 'INPUTS.json'); parent = Path(inputs['parent_study']).resolve()
    source = Path(inputs['baseline_source']).resolve()
    require(inputs.get('candidate_manifest_sha256') == CANDIDATE_SHA
            and inputs.get('candidate_freeze_sha256') == FREEZE_SHA
            and sha(root / 'source/source-freeze.json') == FREEZE_SHA
            and set(inputs['datasets']) == set(COHORTS), 'pure source58 input lineage differs')
    checked = {arm: control.validate_source(native, source, root / 'CANDIDATE.json', CANDIDATE_SHA, selected)
               for arm, selected in (('baseline', source), ('candidate', root / 'source'))}
    require(all(checked[a]['kind'] == a and checked[a]['source_file_count'] == 58 for a in ARMS), 'actual source58 identity differs')
    config = checked['baseline']['config']
    artifact = hints.parse((root / 'context/MATCHED_HINTS.json').read_bytes())
    frozen = hints.load(root / 'context/MATCHED_HINTS.json', code['context/MATCHED_HINTS.json'])
    audit, origin = (hints.parse((root / name).read_bytes()) for name in ('context/ORIGIN_AUDIT.json', 'context/ORIGIN_COMPARISON.json'))
    require(audit.get('status') == 'VERIFIED_TERMINAL_SOURCE_ARCHIVE' and audit.get('phase') == 'COMPLETE'
            and audit.get('actual_worker_exit_recorded') is True
            and type(audit.get('model_calls')) is int and audit['model_calls'] == 0
            and audit.get('code_pins_unchanged') is True and audit.get('source_file_counts') == {'baseline': 58, 'candidate': 60}
            and audit.get('questions_completed') == {f'{c}-{a}': n[0] for c, n in COHORTS.items() for a in ARMS}
            and sha(parent / 'CODE.json') == audit.get('code_receipt_sha256'), 'verified origin source audit differs')
    require(origin.get('status') == 'PASS_SOURCE_ONLY_PAIRED_COVERAGE'
            and all(type(origin.get(k)) is int and origin[k] == 0 for k in ('model_calls', 'network_calls'))
            and set(origin.get('cohorts', {})) == set(COHORTS)
            and all(origin['cohorts'][c].get('question_count') == n[0] for c, n in COHORTS.items())
            and origin.get('coverage_code_pins_sha256') == audit['code_receipt_sha256']
            and origin.get('matched_input_control', {}).get('parent_baseline_reproduction_counts') == {c: n[0] for c, n in COHORTS.items()}
            and origin['matched_input_control'].get('matched_hints_sha256') == code['context/MATCHED_HINTS.json']
            and audit.get('matched_context', {}).get('hint_sha256') == code['context/MATCHED_HINTS.json']
            and audit['matched_context'].get('matched_hints_sha256') == PINS['runtime/matched_hints.py'], 'verified origin comparison/hint binding differs')
    parent_files = hints.pins(audit['files_sha256'])
    expected_origin = {f'runs/{c}-{a}/{n}': parent_files.get(f'coverage-v1/runs/{c}-{a}/{n}')
                       for c in COHORTS for a in ARMS for n in ('study.json', 'coverage.jsonl')}
    require(origin.get('input_files_sha256') == expected_origin, 'origin coverage journal/comparison binding differs')
    for name, pin in expected_origin.items():
        path = member(parent, 'coverage-v1/' + name)
        require(path.is_file() and sha(path) == pin, 'verified parent journal hash differs: ' + name)
    closed(root / 'coverage-v1')
    def normalized(row):
        value = deepcopy(row)
        if 'native_result' in value:
            value['native_result'] = legacy.without_latency(trace.normalize_native_result(value['native_result']))
        return value
    cohorts, files, reproduced = {}, {}, {}
    for cohort, (count, businesses, raw_count, prepared_count) in COHORTS.items():
        ds = inputs['datasets'][cohort]; split, prepared = Path(ds['split']).resolve(), Path(ds['prepared']).resolve()
        require((ds['questions'], ds['businesses'], ds['raw_files'], ds['prepared_files']) ==
                (count, businesses, raw_count, prepared_count) and sha(ds['receipt']) == ds['receipt_sha256'] == parent_files.get(f'receipts/{cohort}.json'), 'original input receipt differs')
        receipt = hints.parse(Path(ds['receipt']).read_bytes())
        require(receipt.get('returncode') == 0 and receipt.get('reference_content_copied') is False
                and receipt.get('prior_predictions_copied') is False, 'blind original input restoration required')
        raw, cache = native.input_tree(split), native.input_tree(prepared, exclude_locks=True)
        require(raw == receipt['split_sha256'] == audit['raw_sha256'][cohort] and len(raw) == raw_count
                and cache == receipt['baseline_prepared_sha256'] == audit['prepared_sha256'][cohort] and len(cache) == prepared_count, 'raw/prepared input hashes differ')
        questions = [hints.parse(line) for line in (split / 'questions.jsonl').read_bytes().splitlines()]
        require(len(questions) == count and len({q['id'] for q in questions}) == count
                and len({q['business_id'] for q in questions}) == businesses
                and all(set(q) == {'id', 'business_id', 'question', 'as_of_date'} and all(type(v) is str and v.strip() for v in q.values()) for q in questions), 'full original question metadata differs')
        require(not {q['business_id'] for q in questions} & {r['business_id'] for r in checked['baseline']['pool_rows']}, 'receiving businesses overlap original R0')
        metadata = native.prepared_inputs(prepared, sorted({q['business_id'] for q in questions}))
        original_fixed = {str(source / 'research/v45-goal/source-freeze.json'): native.FREEZE_SHA,
            str(source / 'research/v45-goal/candidate-config.json'): native.CONFIG_SHA,
            **{str(root / n): PINS[n] for n in ('runtime/native_arm.py', 'runtime/support/protocol.py', 'runtime/support/run_study.py')}}
        frozen.validate('baseline', {'source': checked['baseline']['source_files'], 'split': raw, 'prepared': cache, 'fixed': original_fixed}, questions, cohort)
        runs = {}
        for arm in ARMS:
            directory = root / f'coverage-v1/runs/{cohort}-{arm}'; manifest = read(directory / 'study.json')
            rows = [hints.parse(line) for line in (directory / 'coverage.jsonl').read_bytes().splitlines()]
            selected = source if arm == 'baseline' else root / 'source'
            fixed = {str(selected / 'research/v45-goal/source-freeze.json'): native.FREEZE_SHA,
                str(selected / 'research/v45-goal/candidate-config.json'): native.CONFIG_SHA,
                **{str(root / n): PINS[n] for n in ('runtime/native_arm.py', 'runtime/support/protocol.py', 'runtime/support/run_study.py')},
                **{str(root / n): code[n] for n in CONTROLS},
                str(source / 'research/v45-goal/source-freeze.json'): native.FREEZE_SHA}
            if arm == 'candidate': fixed.update({str(selected / 'source-freeze.json'): FREEZE_SHA, str(selected / 'candidate.json'): CANDIDATE_SHA})
            snapshot = {'source': checked[arm]['source_files'], 'split': raw, 'prepared': cache, 'fixed': fixed}
            require(manifest.get('status') == 'COMPLETE' and manifest.get('mode') == 'coverage'
                    and manifest.get('cohort_complete') is True and manifest.get('inputs_unchanged') is True
                    and manifest.get('infrastructure_ids') == [] and not manifest.get('error') and not manifest.get('snapshot_error')
                    and all(type(manifest.get(k)) is int and manifest[k] == 0 for k in ('model_calls', 'network_calls'))
                    and manifest.get('reference_blind') is True and manifest.get('preparation_performed') is False
                    and manifest.get('source_kind') == arm and manifest.get('source_file_count') == 58
                    and manifest.get('source_root') == str(selected) and manifest.get('split_root') == str(split)
                    and manifest.get('prepared_root') == str(prepared)
                    and type(manifest.get('workers')) is int and manifest['workers'] == 1
                    and manifest.get('source_freeze_sha256') == native.FREEZE_SHA and manifest.get('config_sha256') == native.CONFIG_SHA
                    and manifest.get('config') == config and manifest.get('example_pool_sha256') == native.POOL_SHA
                    and manifest.get('example_pool_rows') == 238 and manifest.get('prepared_metadata') == metadata
                    and manifest.get('protected_before') == manifest.get('protected_after') == snapshot, 'complete pinned native arm/snapshot differs')
            ids = [q['id'] for q in questions]
            require(len(rows) == manifest.get('question_count') == count and manifest.get('question_ids') == ids
                    and [r['question_metadata'] for r in rows] == questions and [r['id'] for r in rows] == ids
                    and manifest.get('business_ids') == sorted({q['business_id'] for q in questions})
                    and manifest.get('questions_sha256') == raw['questions.jsonl']
                    and manifest.get('files_sha256') == {'coverage.jsonl': sha(directory / 'coverage.jsonl')}, 'full arm question/journal binding differs')
            for row in rows:
                require(not legacy.proofs(row['contract']), 'foreign request proof forbidden')
                clone = deepcopy(row); clone['new_proof_names'] = []; legacy.validate_row(clone)
                require(row['candidate_hints'] == frozen.hints(row['question_metadata']), 'shared source hint realization differs')
                require(row['new_proof_names'] in ([], ['courtesy.debt_count']) and (arm == 'candidate' or not row['new_proof_names']), 'courtesy proof annotation differs')
            require(manifest.get('outcome_counts') == dict(Counter(r['outcome'] for r in rows))
                    and manifest.get('new_proof_counts') == dict(Counter(p for r in rows for p in r['new_proof_names'])), 'arm outcome/proof totals differ')
            runs[arm] = rows
            for name in ('study.json', 'coverage.jsonl'): files[f'runs/{cohort}-{arm}/{name}'] = sha(directory / name)
        old = [hints.parse(line) for line in (parent / f'coverage-v1/runs/{cohort}-baseline/coverage.jsonl').read_bytes().splitlines()]
        require(len(old) == count and all(normalized(a) == normalized(b) for a, b in zip(old, runs['baseline'])), 'full archived baseline reproduction differs')
        reproduced[cohort] = count; cases = []; unchanged = 0
        for a, b in zip(runs['baseline'], runs['candidate']):
            if not b['new_proof_names']:
                require(normalized(a) == normalized(b), 'unexplained unproved request/native drift: ' + b['id'])
                unchanged += 1
            else:
                validate_exposure(a, b, metadata, trace)
                cases.append({'id': b['id'], 'business_id': b['business_id'], 'new_proof_names': b['new_proof_names'],
                    'baseline_outcome': a['outcome'], 'candidate_outcome': b['outcome'], 'exposure': 'changed_direct_source_result'})
        cohorts[cohort] = {'question_count': count, 'unchanged_without_new_proof': unchanged, 'new_proof_count': len(cases),
            'consumed_exposure_count': len(cases), 'consumed_exposure_ids': [c['id'] for c in cases], 'cases': cases}
    require(cohorts['train100']['consumed_exposure_count'] > 0, 'TRAIN consumed courtesy proof is required for continuation')
    require(verify_code(root) == (code, code_sha), 'CODE changed during comparison')
    return {'status': 'PASS_SOURCE_ONLY_PAIRED_COVERAGE', 'model_calls': 0, 'network_calls': 0, 'cohorts': cohorts,
        'consumed_exposure_count': sum(c['consumed_exposure_count'] for c in cohorts.values()),
        'baseline_reproduction_counts': reproduced, 'source_file_counts': dict.fromkeys(ARMS, 58),
        'input_files_sha256': files, 'code_files_sha256': code, 'code_receipt_sha256': code_sha, 'inputs_sha256': code['INPUTS.json'],
        'candidate_manifest_sha256': CANDIDATE_SHA, 'candidate_freeze_sha256': FREEZE_SHA,
        'shared_hints_sha256': code['context/MATCHED_HINTS.json'], 'origin_audit_sha256': code['context/ORIGIN_AUDIT.json'],
        'origin_comparison_sha256': code['context/ORIGIN_COMPARISON.json'], 'trace_helper_sha256': PINS['trace_compare.py'],
        'comparison_sha256': sha(Path(__file__)), 'hint_dependency_source_kind': 'baseline',
        'source_snapshots_preserved': True,
        'limits': ['Source-only execution/request coverage measures no answer quality.',
            'Conditional on the same frozen source58-derived hint realization; original labels and model replies are not inputs.',
            'Only existing latency policy and complete unordered direct source_plan SQL trace row order are normalized.',
            'The only admitted source58 change is the approved courtesy debt-count proof; PUBLIC exposure need not be positive.']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    print(json.dumps(compare(parser.parse_args().study), ensure_ascii=False, indent=2, allow_nan=False))
