"""Freeze one verified source58 hint realization for both unchanged source arms.

This artifact contains source hints and question metadata only. It is valid for
the two complete, hash-bound cohorts; it provides no fallback for new questions.
"""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re

COHORTS = {'train100': 100, 'public1000': 1000}
ARMS = ('baseline', 'candidate')
REPO = 'pineapplechoco/zaic26-molab-outputs'
PREFIX = 'experiments/v45-request-contract/2026-11-15/resume-coverage-v1/checkpoints/'
BASELINE_FREEZE = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CANDIDATE_FREEZE = 'c4079899d1007386fd444b3db775cda85722b6df01888261a0d712f4a734bffe'
CANDIDATE_MANIFEST = '987c620fabf8ea54e7b0ffc02b102819c27ea2da216105e3c90a671b7268bd0f'
CONFIG = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
# Canonical source maps from the pinned original freeze and CANDIDATE, without src/.
SOURCE_DIGESTS = {
    'baseline': 'f0ccc6e95243b3f937b4e895bdee774ce856c345445ba23c7bf4cc529fdc47ee',
    'candidate': 'f63f260122cbaa0f1acc481aad0e1786209d66473145c5e69a9b4e54ba81cf48'}
RUNTIME = {
    'runtime/native_arm.py': 'be75f5ee7467b301a25ac90069bd3de995af48230b31efa5a696870abe724d9c',
    'runtime/support/protocol.py': 'd770450cc1671e805586bc74bcf23aa1621921777ccd4c44edea2cc7d93501c1',
    'runtime/support/run_study.py': '2b064282288c8c7598e8c5f1844aeb0ebe1a6fd9bf0d3c7f32c74e7d71c45466'}
FIXED = {**RUNTIME, 'source/original-freeze': BASELINE_FREEZE, 'source/config': CONFIG}
EXTRA_FIXED = {'source/candidate-freeze': CANDIDATE_FREEZE, 'source/candidate-manifest': CANDIDATE_MANIFEST}
SUFFIXES = {'research/v45-goal/source-freeze.json': 'source/original-freeze',
    'research/v45-goal/candidate-config.json': 'source/config',
    'source-freeze.json': 'source/candidate-freeze', 'candidate.json': 'source/candidate-manifest',
    'native_arm.py': 'runtime/native_arm.py', 'protocol.py': 'runtime/support/protocol.py',
    'run_study.py': 'runtime/support/run_study.py'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def parse(blob):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, 'duplicate JSON key')
            value[key] = item
        return value

    def finite(token):
        value = float(token)
        require(math.isfinite(value), 'nonfinite JSON number')
        return value

    value = json.loads(blob, object_pairs_hook=unique, parse_float=finite, parse_constant=finite)
    require(isinstance(value, dict), 'JSON object required')
    return value


def pin(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def pins(value):
    require(isinstance(value, dict) and bool(value) and all(isinstance(k, str) and k and pin(v)
            for k, v in value.items()), 'invalid hash map')
    return value


def parent(value):
    require(isinstance(value, dict) and set(value) == {
        'repo_id', 'revision', 'path_in_repo', 'archive_sha256', 'checkpoint_sha256'}, 'parent shape differs')
    path = value['path_in_repo']
    require(value['repo_id'] == REPO and isinstance(value['revision'], str)
        and re.fullmatch('[0-9a-f]{40}', value['revision']) is not None
        and isinstance(path, str) and path.startswith(PREFIX) and path.endswith('.tar.gz')
        and '\\' not in path and all(p not in {'', '.', '..'} for p in path.split('/'))
        and pin(value['archive_sha256']) and pin(value['checkpoint_sha256']), 'invalid parent locator')


def question(value):
    require(isinstance(value, dict) and set(value) == {'id', 'business_id', 'question', 'as_of_date'}
        and all(isinstance(v, str) and v.strip() for v in value.values()), 'question metadata differs')


def hints(value):
    require(isinstance(value, list) and len(value) <= 8, 'hint list differs')
    names = []
    for row in value:
        require(isinstance(row, dict) and set(row) == {'value', 'score', 'where'}
            and isinstance(row['value'], str) and row['value'].strip()
            and type(row['score']) in (int, float) and math.isfinite(row['score'])
            and 0 <= row['score'] <= 1 and isinstance(row['where'], list)
            and len(row['where']) <= 3 and all(isinstance(c, str) and c.strip() for c in row['where'])
            and row['where'] == sorted(set(row['where'])), 'invalid source hint')
        names.append(row['value'])
    require(len(names) == len(set(names)), 'duplicate hint literal')


def fixed(value, arm):
    pins(value)
    result = {}
    for name, checksum in value.items():
        role = name if name in FIXED or name in EXTRA_FIXED else next((role for suffix, role in SUFFIXES.items()
            if name == suffix or name.endswith('/' + suffix)), None)
        require(role is not None and role not in result, 'unknown or duplicate fixed role')
        result[role] = checksum
    require(result == {**FIXED, **(EXTRA_FIXED if arm == 'candidate' else {})}, 'original fixed pins differ')
    return result


def sources(value):
    require(isinstance(value, dict) and set(value) == set(ARMS), 'source arms differ')
    for arm in ARMS:
        require(sha(encoded(pins(value[arm]))) == SOURCE_DIGESTS[arm], 'frozen source map differs')


def check_artifact(data):
    require(set(data) == {'format', 'parent', 'verified_audit_sha256', 'sources', 'cohorts'}
        and type(data['format']) is int and data['format'] == 1
        and pin(data['verified_audit_sha256']), 'artifact shape differs')
    parent(data['parent'])
    sources(data['sources'])
    require(isinstance(data['cohorts'], dict) and set(data['cohorts']) == set(COHORTS), 'cohort inventory differs')
    all_ids = set()
    for name, count in COHORTS.items():
        cohort = data['cohorts'][name]
        require(isinstance(cohort, dict) and set(cohort) == {'fixed', 'split', 'prepared', 'questions_sha256',
            'question_ids', 'business_ids', 'parent_files_sha256', 'rows'}, 'cohort shape differs')
        require(isinstance(cohort['fixed'], dict) and set(cohort['fixed']) == set(ARMS)
            and isinstance(cohort['parent_files_sha256'], dict)
            and set(cohort['parent_files_sha256']) == set(ARMS), 'cohort fixed or parent arms differ')
        for arm in ARMS:
            fixed(cohort['fixed'][arm], arm)
            pins(cohort['parent_files_sha256'][arm])
            require(set(cohort['parent_files_sha256'][arm]) == {'study.json', 'coverage.jsonl'},
                    'parent journal binding differs')
        pins(cohort['split']); pins(cohort['prepared'])
        require(cohort['questions_sha256'] == cohort['split'].get('questions.jsonl'), 'raw question pin differs')
        rows = cohort['rows']
        require(isinstance(rows, list) and len(rows) == count, 'full cohort rows required')
        for row in rows:
            require(isinstance(row, dict) and set(row) == {'question_metadata', 'candidate_hints'}, 'hint row shape differs')
            question(row['question_metadata']); hints(row['candidate_hints'])
        ids = [row['question_metadata']['id'] for row in rows]
        businesses = sorted({row['question_metadata']['business_id'] for row in rows})
        require(ids == cohort['question_ids'] and len(set(ids)) == count and not all_ids.intersection(ids)
            and businesses == cohort['business_ids'], 'question inventory differs')
        all_ids.update(ids)


class MatchedHints:
    def __init__(self, data):
        self._data = deepcopy(data)
        self._rows = {row['question_metadata']['id']: (cohort, row)
            for cohort, value in self._data['cohorts'].items() for row in value['rows']}
        self._validated = set()

    def validate(self, source_kind, snapshot, questions, cohort):
        require(source_kind in ARMS and cohort in COHORTS, 'unknown source arm or cohort')
        require(isinstance(snapshot, dict) and set(snapshot) == {'source', 'split', 'prepared', 'fixed'},
                'snapshot shape differs')
        bound = self._data['cohorts'][cohort]
        require(snapshot['source'] == self._data['sources'][source_kind]
            and snapshot['split'] == bound['split'] and snapshot['prepared'] == bound['prepared']
            and fixed(snapshot['fixed'], source_kind) == bound['fixed'][source_kind], 'source or input snapshot differs')
        require(isinstance(questions, list) and questions == [row['question_metadata'] for row in bound['rows']],
                'full question metadata differs')
        self._validated.add(cohort)

    def hints(self, q):
        question(q)
        match = self._rows.get(q['id'])
        require(match is not None and match[0] in self._validated and match[1]['question_metadata'] == q,
                'question is foreign, changed or not validated')
        return deepcopy(match[1]['candidate_hints'])


def load(path, expected_sha):
    blob = Path(path).read_bytes()
    require(pin(expected_sha) and sha(blob) == expected_sha, 'matched hint artifact hash differs')
    data = parse(blob)
    check_artifact(data)
    return MatchedHints(data)


def build(coverage_root, verified_audit_path, output):
    """Create a fresh read-only artifact; return its SHA256 after full validation."""
    root = Path(coverage_root)
    audit_blob = Path(verified_audit_path).read_bytes()
    audit = parse(audit_blob)
    counts = {f'{c}-{a}': n for c, n in COHORTS.items() for a in ARMS}
    require(audit.get('status') == 'VERIFIED_TERMINAL_SOURCE_ARCHIVE'
        and audit.get('questions_completed') == counts and audit.get('actual_worker_exit_recorded') is True
        and audit.get('phase') == 'COMPLETE' and type(audit.get('model_calls')) is int
        and audit['model_calls'] == 0 and audit.get('code_pins_unchanged') is True
        and audit.get('source_file_counts') == {'baseline': 58, 'candidate': 60}, 'verified terminal audit required')
    locator = {key: audit.get(key) for key in ('repo_id', 'revision', 'path_in_repo', 'archive_sha256', 'checkpoint_sha256')}
    parent(locator)
    files = pins(audit.get('files_sha256'))
    expected = {'baseline_freeze_sha256': BASELINE_FREEZE, 'candidate_freeze_sha256': CANDIDATE_FREEZE,
                'candidate_manifest_sha256': CANDIDATE_MANIFEST, 'configuration_sha256': CONFIG}
    require(all(audit.get(k) == v for k, v in expected.items()), 'verified source lineage differs')
    required_files = {**RUNTIME, 'CANDIDATE.json': CANDIDATE_MANIFEST,
        'baseline-source/research/v45-goal/source-freeze.json': BASELINE_FREEZE,
        'source/research/v45-goal/source-freeze.json': BASELINE_FREEZE,
        'baseline-source/research/v45-goal/candidate-config.json': CONFIG,
        'source/research/v45-goal/candidate-config.json': CONFIG,
        'source/source-freeze.json': CANDIDATE_FREEZE, 'source/candidate.json': CANDIDATE_MANIFEST}
    require(all(files.get(k) == v for k, v in required_files.items()), 'verified runtime/source pins differ')
    source_maps = {arm: {name.removeprefix(prefix): checksum for name, checksum in files.items()
        if name.startswith(prefix)} for arm, prefix in (('baseline', 'baseline-source/src/'), ('candidate', 'source/src/'))}
    sources(source_maps)

    def member(relative):
        blob = (root / relative).read_bytes()
        require(sha(blob) == files.get('coverage-v1/' + relative), 'verified archive member hash differs')
        return blob

    launch, closed, state, exits = [parse(member(name + '.json')) for name in
                                  ('worker-launch', 'worker-exit', 'state', 'arm-exits')]
    require(type(closed.get('returncode')) is int and closed['returncode'] == 0
        and type(closed.get('pid')) is int and closed['pid'] > 0 and closed['pid'] == launch.get('pid')
        and launch.get('credential_environment_present') is False
        and launch.get('network') == 'private loopback-only namespace'
        and closed == audit.get('worker_exit')
        and {k: launch.get(k) for k in ('pid', 'credential_environment_present', 'network')} == audit.get('worker_launch')
        and state.get('phase') == 'COMPLETE' and type(state.get('model_calls')) is int
        and state['model_calls'] == 0 and state.get('code_pins_unchanged') is True
        and exits == audit.get('arm_exits') and set(exits) == set(counts)
        and all(type(e.get('returncode')) is int and e['returncode'] == 0
                and type(e.get('pid')) is int and e['pid'] > 0 for e in exits.values()), 'actual terminal exits differ')
    finish = parse(member('worker-finish.json')).get('wall_s')
    require(type(finish) in (int, float) and math.isfinite(finish) and finish >= 0
        and parse(member('read-only-inputs.json')).get('network_interfaces') == ['lo'], 'worker closure differs')
    data = {'format': 1, 'parent': locator, 'verified_audit_sha256': sha(audit_blob),
            'sources': source_maps, 'cohorts': {}}
    for cohort, count in COHORTS.items():
        manifests, metadata, rows = {}, {}, {}
        for arm in ARMS:
            relative = f'runs/{cohort}-{arm}/'
            manifest = manifests[arm] = parse(member(relative + 'study.json'))
            journal = member(relative + 'coverage.jsonl')
            require(journal.endswith(b'\n') and all(line.strip() for line in journal.splitlines()), 'incomplete coverage journal')
            rows[arm] = [parse(line) for line in journal.splitlines()]
            require(manifest.get('status') == 'COMPLETE' and manifest.get('mode') == 'coverage'
                and manifest.get('cohort_complete') is True and manifest.get('inputs_unchanged') is True
                and not manifest.get('error') and not manifest.get('snapshot_error')
                and manifest.get('infrastructure_ids') == [] and manifest.get('reference_blind') is True
                and manifest.get('preparation_performed') is False
                and all(type(manifest.get(k)) is int and manifest[k] == 0 for k in ('model_calls', 'network_calls'))
                and manifest.get('source_kind') == arm and manifest.get('source_file_count') == len(source_maps[arm])
                and manifest.get('source_freeze_sha256') == BASELINE_FREEZE and manifest.get('config_sha256') == CONFIG
                and manifest.get('example_pool_sha256') == POOL and manifest.get('example_pool_rows') == 238
                and manifest.get('files_sha256') == {'coverage.jsonl': sha(journal)}, 'complete original coverage arm required')
            snapshot = manifest.get('protected_before')
            require(snapshot == manifest.get('protected_after') and isinstance(snapshot, dict)
                and set(snapshot) == {'source', 'split', 'prepared', 'fixed'}
                and snapshot['source'] == source_maps[arm]
                and snapshot['split'] == audit.get('raw_sha256', {}).get(cohort)
                and snapshot['prepared'] == audit.get('prepared_sha256', {}).get(cohort), 'protected input snapshot differs')
            fixed(snapshot['fixed'], arm)
            questions = [r.get('question_metadata') for r in rows[arm]]
            for row, q in zip(rows[arm], questions):
                question(q)
                require(row.get('id') == q['id'] and row.get('business_id') == q['business_id']
                    and row.get('question_sha256') == sha(json.dumps(q, sort_keys=True, ensure_ascii=False).encode()),
                    'parent question metadata hash differs')
            ids = [q['id'] for q in questions]
            businesses = sorted({q['business_id'] for q in questions})
            require(len(ids) == len(set(ids)) == count and manifest.get('question_count') == count
                and manifest.get('question_ids') == ids and manifest.get('business_ids') == businesses
                and manifest.get('questions_sha256') == snapshot['split'].get('questions.jsonl'), 'complete parent question inventory differs')
            meta = metadata[arm] = manifest.get('prepared_metadata', {})
            require(meta.get('cache_version') == 8 and meta.get('semantic_version') == 36
                and sorted(meta.get('businesses', {})) == businesses, 'prepared metadata differs')
            for business, entry in meta['businesses'].items():
                paths = {'db': f'db/{business}.duckdb', 'cache_metadata': f'db/{business}.meta.json',
                    'semantic_db': f'sem/{business}.sem.duckdb', 'semantic_metadata': f'sem/{business}.semantic.json'}
                fingerprint = entry.get('cache_metadata', {}).get('fingerprint')
                require(entry.get('files_sha256') == {role: snapshot['prepared'].get(p) for role, p in paths.items()}
                    and isinstance(fingerprint, list) and fingerprint and fingerprint[0] == 8
                    and entry.get('semantic_metadata', {}).get('version') == 36
                    and entry.get('semantic_metadata', {}).get('status') == 'ok', 'prepared business metadata differs')
        a, b = (manifests[arm] for arm in ARMS)
        require(all(a.get(k) == b.get(k) for k in ('config', 'workers', 'question_ids', 'questions_sha256', 'business_ids'))
            and metadata['baseline'] == metadata['candidate']
            and [r['question_metadata'] for r in rows['baseline']] == [r['question_metadata'] for r in rows['candidate']],
            'paired parent inputs differ')
        snapshot = a['protected_before']
        data['cohorts'][cohort] = {'fixed': {arm: fixed(manifests[arm]['protected_before']['fixed'], arm) for arm in ARMS},
            'split': snapshot['split'], 'prepared': snapshot['prepared'], 'questions_sha256': a['questions_sha256'],
            'question_ids': a['question_ids'], 'business_ids': a['business_ids'],
            'parent_files_sha256': {arm: {name: files[f'coverage-v1/runs/{cohort}-{arm}/{name}']
                for name in ('study.json', 'coverage.jsonl')} for arm in ARMS},
            'rows': [{'question_metadata': row['question_metadata'], 'candidate_hints': row.get('candidate_hints')}
                     for row in rows['baseline']]}
    check_artifact(data)
    blob = encoded(data) + b'\n'
    with Path(output).open('xb') as stream:
        stream.write(blob)
    Path(output).chmod(0o444)
    return sha(blob)
