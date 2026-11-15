"""Compare closed, reference-blind source coverage; this measures no answer quality."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
COHORTS = {'train100': 100, 'public1000': 1000}
ARMS = ('baseline', 'candidate')
FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL_SHA = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
HELPERS = {'protocol.py': 'd770450cc1671e805586bc74bcf23aa1621921777ccd4c44edea2cc7d93501c1',
           'run_study.py': '2b064282288c8c7598e8c5f1844aeb0ebe1a6fd9bf0d3c7f32c74e7d71c45466'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def without_latency(value):
    if isinstance(value, dict):
        return {k: without_latency(v) for k, v in value.items() if k != 'latency_s'}
    if isinstance(value, list):
        return [without_latency(v) for v in value]
    return value


def proofs(contract):
    fields = (contract or {}).get('fields', {})
    result = []
    statistic, period = fields.get('statistic', {}), fields.get('period', {})
    if statistic.get('state') == 'known' and statistic.get('value') == 'period_total':
        result.append('statistic.period_total')
    if period.get('rolling_request') is True:
        result.append('period.inclusive_rolling_days')
    return result


def fixed_pin(fixed, suffix, expected):
    matches = [pin for name, pin in fixed.items() if name.endswith('/' + suffix)]
    require(matches == [expected], 'fixed runtime/protocol pin differs: ' + suffix)


def validate_row(row):
    q = row['question_metadata']
    require(set(q) == {'id', 'business_id', 'question', 'as_of_date'}
            and all(isinstance(v, str) and v.strip() for v in q.values())
            and row['id'] == q['id'] and row['business_id'] == q['business_id'], 'question metadata differs')
    require(row['question_sha256'] == digest(q) and row['contract_sha256'] == digest(row['contract']),
            'question/contract hash differs')
    require(row['new_proof_names'] == proofs(row['contract']), 'advertised new proofs differ from contract')
    request = row['request']
    if row['outcome'] == 'planner_request':
        require(isinstance(request, dict) and set(request) == {'messages', 'kwargs'}
                and isinstance(request['messages'], list) and isinstance(request['kwargs'], dict)
                and 'native_result' not in row, 'planner request capture differs')
        expected = (digest(request), digest(request['messages']), digest(request['kwargs'].get('response_format')))
    else:
        require(row['outcome'] in {'source_verified', 'source_plan', 'guarded', 'native_no_request'}
                and request is None and isinstance(row.get('native_result'), dict), 'native outcome differs')
        result = row['native_result']
        if row['outcome'] in {'source_verified', 'source_plan'}:
            require(result.get('status') == row['outcome'] and result.get('prediction') is not None,
                    'direct source result is missing')
        if row['outcome'] == 'source_plan':
            require(result.get('intent') == row['contract'] and isinstance(result.get('source_plan'), dict)
                    and result['source_plan'].get('answer') == result['prediction'], 'direct source plan is not bound')
        expected = (None, None, None)
    require((row['request_sha256'], row['messages_sha256'], row['schema_sha256']) == expected,
            'captured request/schema hash differs')


def load_run(directory, cohort, arm, expected_config):
    manifest = read(directory / 'study.json')
    require(manifest['status'] == 'COMPLETE' and manifest['mode'] == 'coverage'
            and manifest['cohort_complete'] is True and manifest['inputs_unchanged'] is True
            and not manifest.get('error') and not manifest.get('snapshot_error')
            and not manifest['infrastructure_ids'], 'coverage run is incomplete or failed')
    require(type(manifest['model_calls']) is int and type(manifest['network_calls']) is int
            and manifest['model_calls'] == manifest['network_calls'] == 0
            and manifest['reference_blind'] is True and manifest['preparation_performed'] is False,
            'coverage performed model/network calls or preparation')
    require(manifest['source_kind'] == arm and manifest['source_file_count'] == (58 if arm == 'baseline' else 60)
            and manifest['source_freeze_sha256'] == FREEZE_SHA and manifest['config_sha256'] == CONFIG_SHA
            and manifest['config'] == expected_config and manifest['example_pool_sha256'] == POOL_SHA
            and manifest['example_pool_rows'] == 238, 'source/config/R0 pins differ')
    before = manifest['protected_before']
    require(before == manifest['protected_after'] and len(before['source']) == manifest['source_file_count'],
            'protected native snapshots differ')
    fixed = before['fixed']
    for suffix, pin in [('research/v45-goal/source-freeze.json', FREEZE_SHA),
                        ('research/v45-goal/candidate-config.json', CONFIG_SHA),
                        ('native_arm.py', read(HERE / 'NATIVE_COVERAGE_CODE.json')['runtime/native_arm.py']),
                        *[(name, pin) for name, pin in HELPERS.items()]]:
        fixed_pin(fixed, suffix, pin)
    prepared = manifest['prepared_metadata']
    require(prepared['cache_version'] == 8 and prepared['semantic_version'] == 36,
            'prepared CACHE8/SEM36 pins differ')
    require(manifest['files_sha256'] == {'coverage.jsonl': sha(directory / 'coverage.jsonl')},
            'coverage journal hash differs')
    rows = [json.loads(line) for line in (directory / 'coverage.jsonl').read_text().splitlines()]
    ids = [row['id'] for row in rows]
    require(manifest['question_count'] == COHORTS[cohort] == len(rows) == len(set(ids))
            and ids == manifest['question_ids'], 'full coverage cohort differs')
    require(manifest['questions_sha256'] == before['split']['questions.jsonl'], 'question input pin differs')
    businesses = sorted({row['business_id'] for row in rows})
    require(businesses == manifest['business_ids'] == sorted(prepared['businesses']), 'business closure differs')
    for row in rows:
        validate_row(row)
        require(arm != 'baseline' or not row['new_proof_names'], 'baseline has new proofs')
    require(manifest['outcome_counts'] == dict(Counter(row['outcome'] for row in rows))
            and manifest['new_proof_counts'] == dict(Counter(p for row in rows for p in row['new_proof_names'])),
            'coverage outcome/proof totals differ')
    return manifest, rows


def compare(root):
    root = Path(root).resolve()
    closed, launch, state = (read(root / name) for name in ('worker-exit.json', 'worker-launch.json', 'state.json'))
    require(type(closed.get('returncode')) is int and closed['returncode'] == 0
            and type(closed.get('pid')) is int and closed['pid'] > 0 and closed['pid'] == launch.get('pid')
            and launch.get('credential_environment_present') is False, 'actual worker exit is not verified')
    require(state.get('phase') == 'COMPLETE' and state.get('model_calls') == 0
            and state.get('code_pins_unchanged') is True, 'coverage worker is incomplete')
    exits = read(root / 'arm-exits.json')
    keys = {f'{cohort}-{arm}' for cohort in COHORTS for arm in ARMS}
    require(set(exits) == keys and all(type(e.get('returncode')) is int and e['returncode'] == 0
            and type(e.get('pid')) is int and e['pid'] > 0 for e in exits.values()), 'actual arm exit differs')
    config_path = HERE.parent / 'v45-goal/candidate-config.json'
    require(sha(config_path) == CONFIG_SHA, 'local original configuration pin differs')
    config = read(config_path)
    cohorts, source_identities, files = {}, {}, {}
    for cohort in COHORTS:
        runs = {arm: load_run(root / 'runs' / f'{cohort}-{arm}', cohort, arm, config) for arm in ARMS}
        baseline, candidate = (runs[arm][0] for arm in ARMS)
        for key in ('split_root', 'prepared_root', 'prepared_metadata', 'question_ids', 'questions_sha256', 'business_ids', 'workers'):
            require(baseline[key] == candidate[key], 'paired shared input/configuration differs: ' + key)
        for key in ('split', 'prepared'):
            require(baseline['protected_before'][key] == candidate['protected_before'][key], 'paired input hashes differ: ' + key)
        for arm, (manifest, _) in runs.items():
            identity = (manifest['source_root'], manifest['protected_before']['source'], manifest['protected_before']['fixed'])
            require(arm not in source_identities or source_identities[arm] == identity, 'source/runtime differs across cohorts')
            source_identities[arm] = identity
            for name in ('study.json', 'coverage.jsonl'):
                relative = f'runs/{cohort}-{arm}/{name}'
                files[relative] = sha(root / relative)
        cases, consumed, unconsumed, unchanged = [], [], [], 0
        for a, b in zip(runs['baseline'][1], runs['candidate'][1]):
            require(a['question_metadata'] == b['question_metadata'], 'paired question metadata differs')
            if a['request'] is not None and b['request'] is not None:
                require(a['schema_sha256'] == b['schema_sha256'], 'paired request schema differs')
                require(a['request']['kwargs'] == b['request']['kwargs'], 'paired planner generation differs')
            native_changed = without_latency(a.get('native_result')) != without_latency(b.get('native_result'))
            changes = {key: a[key] != b[key] for key in ('contract', 'candidate_hints', 'selected_examples', 'example_audit', 'request', 'outcome')}
            if not b['new_proof_names']:
                require(not any(changes.values()) and not native_changed, 'unexplained coverage drift without new proof: ' + b['id'])
                unchanged += 1
                continue
            exposure = None
            if b['outcome'] == 'planner_request' and changes['request']:
                exposure = 'changed_planner_request'
            elif b['outcome'] == 'source_plan' and native_changed:
                exposure = 'changed_direct_source_result'
            (consumed if exposure else unconsumed).append(b['id'])
            cases.append({'id': b['id'], 'business_id': b['business_id'], 'new_proof_names': b['new_proof_names'],
                          'changes': changes, 'native_result_changed': native_changed,
                          'baseline_outcome': a['outcome'], 'candidate_outcome': b['outcome'], 'exposure': exposure})
        cohorts[cohort] = {'question_count': COHORTS[cohort], 'unchanged_without_new_proof': unchanged,
                          'new_proof_count': len(cases), 'new_proof_counts': candidate['new_proof_counts'],
                          'consumed_exposure_count': len(consumed), 'consumed_exposure_ids': consumed,
                          'unconsumed_proof_ids': unconsumed, 'cases': cases}
    return {'status': 'PASS_SOURCE_ONLY_PAIRED_COVERAGE', 'model_calls': 0, 'network_calls': 0,
            'cohorts': cohorts, 'consumed_exposure_count': sum(c['consumed_exposure_count'] for c in cohorts.values()),
            'input_files_sha256': files,
            'coverage_code_pins_sha256': sha(HERE / 'NATIVE_COVERAGE_CODE.json'),
            'limits': ['Source-only request/execution coverage does not measure answer accuracy.',
                       'Proofs precomputed before source absence verification count only when actually consumed.',
                       'External source/raw/prepared immutability is evidenced by the native before/after snapshots.']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    print(json.dumps(compare(parser.parse_args().root), ensure_ascii=False, indent=2, allow_nan=False))
