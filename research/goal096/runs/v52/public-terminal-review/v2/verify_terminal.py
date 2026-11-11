#!/usr/bin/env python3
"""Local V52 terminal provenance gate. Never score or open the original reference."""
import argparse
from collections import Counter
import hashlib
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tarfile
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
RUNS = HERE.parents[1]
TOOLS = RUNS / 'public-backup-tools'
PUBLIC = RUNS / 'public-tools'
V2 = TOOLS / 'pinned-launch-v2'
NATIVE_REUSE = RUNS / 'public-native/PUBLIC_PREPARATION_REUSE_VERIFICATION.json'
NATIVE_REUSE_SHA = '2d7aeefa073b87e93cd52bb7a15056215b9dc884b2e0d91dfdef57700179b580'
RUN_ID = '76df6424fa8a845d669a971abf727507de324e1b80527cca82a664b2345b9535'
CORE = '26fb38c408392031b542ae30b797e6628abc51c9da02181cb9b5d54b28a51968'
IDENTITY = '136557cc1e66172ef79e6354a0500ef714d1c1926d355e6f155393a024f53468'
HELPERS = 'edb853518df83f325896f1eadfac230d815d114618860c95559274261ed8528a'
SNAPSHOT = 'a3a8016e7e0c3ad572dc517103bc5c9116e7d69464ef5bded5078780fbb7acd2'
RUNNER = '797915e6e467334ddce93229644851c50f3bd156c6e363debb567640ac55a41f'
GUARD = '37771a8566bade4910d1964a6aebc624c37521c0bf41bc6e6e255f4525d4fc67'
READINESS = 'd035f09b76131d042408547ed9662706f331d96404cbd4e316f5df5f484fcfcd'
FREEZE = '190732797ed6a6a6861dde4c443c23b11f61ad4e1e884f3ebbb4996795243df2'
CONFIG = '2878fa5953c482ba17ceb5abd0822c6db037b4a78a5eaf7739a65dfd39544290'
CORPUS = '5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
SCORER = 'dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3'
EVALUATOR = '957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
QUESTIONS = 'b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), default=str, allow_nan=False).encode()).hexdigest()


def terminal_gate(document, pins, *, manifest=False):
    require(document.get('study_id') == pins['run_id'] == RUN_ID
        and document.get('terminal_complete') is True and document.get('process_exited') is True
        and all(type(document.get(k)) is int and document[k] == 1000
                for k in ('completed_cases', 'total_cases')), 'terminal_complete_1000_required')
    require(document.get('pins_sha256') == digest(pins)
        and isinstance(document.get('snapshot_id'), str)
        and re.fullmatch('[0-9a-f]{32}', document['snapshot_id']), 'observer_snapshot_identity')
    if manifest:
        process = document.get('process', {})
        require(type(document.get('trimmed_tail_bytes')) is int and document['trimmed_tail_bytes'] == 0
            and all(type(process.get(k)) is int and process[k] == pins[k]
                    for k in ('pid', 'pgid', 'start_ticks'))
            and process.get('exited') is True and process.get('state') in {'absent', 'Z', 'X'},
            'terminal_process_or_tail')


def evaluation_gate(evaluation):
    counts = {**{k: evaluation.get(k) for k in ('reference_n', 'evaluated_n')},
              'n': evaluation.get('all', {}).get('n')}
    require(evaluation.get('scope') == 'all'
        and all(type(value) is int and value == 1000 for value in counts.values())
        and all(type(evaluation.get(k)) is int and evaluation[k] == 0
                for k in ('missing_outside_scope_ignored', 'missing_predictions_scored_as_abstain')),
        'official_metric_all_1000_scope')


def metrics_gate(metrics, run, config, attempts):
    maximum = max(attempts.values())
    require(type(metrics.get('maximum_records_per_question')) is int
        and metrics['maximum_records_per_question'] == maximum <= 3
        and metrics.get('config') == run['config'] == config
        and type(metrics.get('workers')) is int and metrics['workers'] == run['runtime']['workers'] == 32
        and type(metrics.get('server_max_num_seqs_declared')) is int
        and metrics['server_max_num_seqs_declared'] == 48
        and metrics.get('infrastructure_record_ids') == [], 'terminal_metrics_contract')


def inventory_gate(before, pins, native):
    question_path = pins['metadata']['questions.jsonl']
    split = Path(pins['parent_root']) / 'data/public_test'
    sources = before['source_inputs']
    require(len(sources) == 96 and question_path not in sources
        and question_path == str(split / 'questions.jsonl')
        and before['fixed'].get(question_path) == QUESTIONS
        and all(Path(name).is_relative_to(split) for name in sources), 'source96_plus_separate_question_required')
    actual = {**sources, question_path: QUESTIONS}
    require(len(actual) == 97 and type(native.get('raw_inputs')) is int and native['raw_inputs'] == 97
        and native.get('source_freeze_sha256') == FREEZE, 'native_raw97_identity')
    snapshot = native['snapshot']
    require(all(snapshot[name] == before[name] for name in
        ('source_inputs', 'source', 'prepared_root', 'prepared', 'context_fingerprints'))
        and {**snapshot['source_inputs'], question_path: QUESTIONS} == actual,
        'native_raw_inventory_hash_set_drift')
    return actual


def source_binding(run, before, freeze, pins):
    source = pins['source_root']
    fixed = before['fixed']
    require(run.get('examples') == freeze.get('src/plan/examples.jsonl')
        == fixed.get(source + '/src/plan/examples.jsonl') == CORPUS, 'R0_corpus_binding')
    require(freeze.get('scripts/score_public.py') == fixed.get(source + '/scripts/score_public.py') == SCORER
        and freeze.get('src/evaluator.py') == EVALUATOR, 'unchanged_official_metric')
    require(fixed.get(pins['runner_path']) == RUNNER and fixed.get(pins['guard_path']) == GUARD
        and fixed.get(str(Path(pins['runner_path']).with_name('runner_readiness.py'))) == READINESS,
        'actual_runner_guard_readiness_binding')


def dependencies():
    pinned = {TOOLS / 'core.py': CORE, V2 / 'identity.json': IDENTITY,
        V2 / 'HELPER_PINS.json': HELPERS, V2 / 'snapshot_public.py': SNAPSHOT,
        PUBLIC / 'full_public.py': RUNNER, PUBLIC / 'train_guard.py': GUARD,
        PUBLIC / 'runner_readiness.py': READINESS, NATIVE_REUSE: NATIVE_REUSE_SHA}
    for path, expected in pinned.items():
        require(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)),
                'regular_pinned_dependency')
        require(hashlib.sha256(path.read_bytes()).hexdigest() == expected, 'dependency_changed:' + path.name)
    spec = importlib.util.spec_from_file_location('sealed_v52_terminal_observer_core', TOOLS / 'core.py')
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    pins = json.loads(core.bounded_read(V2 / 'identity.json'))
    helper = json.loads(core.bounded_read(V2 / 'HELPER_PINS.json'))
    require(all(helper[k] == expected for k, expected in (
        ('core_sha256', CORE), ('identity_sha256', IDENTITY), ('snapshot_sha256', SNAPSHOT),
        ('runner_sha256', RUNNER), ('guard_sha256', GUARD))), 'v2_helper_contract')
    return core, pins, pinned


def verify(checkpoint, frozen_root, extracted, output):
    checkpoint, frozen_root, extracted, output = map(Path, (checkpoint, frozen_root, extracted, output))
    core, pins, pinned = dependencies()
    for path in (checkpoint, frozen_root, extracted, output):
        core.no_links(path)
    require(not extracted.exists() and not output.exists(), 'fresh_review_paths_required')
    receipt_bytes = core.bounded_read(checkpoint / 'receipt.json', 1024**2)
    receipt = json.loads(receipt_bytes)
    # Reject live/partial/exited-incomplete checkpoints before any archived body read.
    terminal_gate(receipt, pins)
    require(type(receipt.get('bytes')) is int and 0 < receipt['bytes'] <= core.MAX_ARCHIVE
        and isinstance(receipt.get('sha256'), str) and re.fullmatch('[0-9a-f]{64}', receipt['sha256']),
        'archive_receipt_bound')
    archive = checkpoint / 'checkpoint.tar.xz'
    blob = core.bounded_read(archive, core.MAX_ARCHIVE)
    require(len(blob) == receipt['bytes'] and core.sha(blob) == receipt['sha256'], 'archive_digest')
    with tarfile.open(fileobj=BytesIO(blob), mode='r:xz') as tar:
        members = tar.getmembers()
        expected = core.META | core.SAFE | core.TERMINAL | {'manifest.json'}
        require(len(members) == len(expected) == 16 and {m.name for m in members} == expected
            and all(m.isreg() and 0 <= m.size <= core.MAX_FILE for m in members)
            and sum(m.size for m in members) <= core.MAX_TOTAL, 'exact_terminal_archive_inventory')
        require(tar.getmember('manifest.json').size <= 1024**2, 'manifest_bound')
        snapshot = json.loads(tar.extractfile('manifest.json').read())
        terminal_gate(snapshot, pins, manifest=True)
        require(tar.getmember('questions.jsonl').size <= 4 * 1024**2, 'questions_bound')
        question_bytes = tar.extractfile('questions.jsonl').read()
        require(core.sha(question_bytes) == core.QUESTIONS, 'official_question_bytes')
    del blob
    guards = core.load_guards(PUBLIC / 'train_guard.py')
    questions = guards.project_questions(core.rows(question_bytes))
    require(len(questions) == len({q['id'] for q in questions}) == 1000
        and len({q['business_id'] for q in questions}) == 14, 'official_public_population')
    extracted.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.v52-terminal-', dir=extracted.parent) as temporary:
        verified = Path(temporary) / 'files'
        result = core.verify_archive(archive, receipt, verified, pins, questions, guards)

        def read(name):
            return json.loads(core.bounded_read(verified / name))

        run, before, freeze, metrics, evaluation, launch = map(read, (
            'records.run.json', 'frozen-artifacts.before.json', 'source-freeze.json',
            'metrics.json', 'evaluation.json', 'launch.json'))
        source_binding(run, before, freeze, pins)
        evaluation_gate(evaluation)
        native = json.loads(core.bounded_read(NATIVE_REUSE))
        raw_inventory = inventory_gate(before, pins, native)
        require(len(before['source']) == 59
            and len(before['prepared']) == 56 and len(before['context_fingerprints']) == 14,
            'frozen_inventory_counts')
        attempts = Counter(row['id'] for row in core.rows(core.bounded_read(verified / 'attempt-records.jsonl')))
        maximum = max(attempts.values())
        metrics_gate(metrics, run, read('candidate-config.json'), attempts)
        require(type(launch.get('R0_rows')) is int and launch['R0_rows'] == 238
            and type(launch.get('new_QA_rows')) is int and launch['new_QA_rows'] == 0
            and type(launch.get('optimizer_updates')) is int and launch['optimizer_updates'] == 0,
            'frozen_R0_training_contract')
        require(core.sha(core.bounded_read(frozen_root / 'research/v52-goal/source-freeze.json')) == FREEZE
            and core.sha(core.bounded_read(frozen_root / 'research/v52-goal/candidate-config.json')) == CONFIG,
            'local_frozen_capsule_identity')
        for name, expected_sha in freeze.items():
            require(core.sha(core.bounded_read(frozen_root / name)) == expected_sha,
                    'local_frozen_payload_changed:' + name)
        source_names = {str(path.relative_to(frozen_root)) for path in (frozen_root / 'src').rglob('*')
                        if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc'}
        require(source_names == set(before['source']), 'local_production_source_inventory')
        require(core.sha(core.bounded_read(archive, core.MAX_ARCHIVE)) == receipt['sha256']
            and core.bounded_read(checkpoint / 'receipt.json', 1024**2) == receipt_bytes,
            'checkpoint_changed_during_review')
        for path, expected_sha in pinned.items():
            require(core.sha(core.bounded_read(path)) == expected_sha, 'dependency_changed_during_review')
        file_pins = {name: pin['sha256'] for name, pin in snapshot['files'].items()}
        report = {**result, 'status': 'PASS_terminal_provenance', 'independent_generic_scoring_permitted': True,
            'source_freeze_sha256': FREEZE, 'config_sha256': CONFIG, 'R0_sha256': CORPUS,
            'scorer_sha256': SCORER, 'evaluator_sha256': EVALUATOR, 'observer_identity_sha256': IDENTITY,
            'observer_core_sha256': CORE, 'guard_sha256': GUARD,
            'native_reuse_sha256': NATIVE_REUSE_SHA, 'source_input_files': 96,
            'separately_fixed_question_files': 1, 'total_raw_inventory_files': 97,
            'raw_inventory_sha256': digest(raw_inventory), 'native_raw_inventory_hash_set_agreement': True,
            'checker_sha256': core.sha(core.bounded_read(__file__)),
            'receipt_sha256': core.sha(receipt_bytes), 'terminal_file_pins': file_pins,
            'protected_reference_pins': pins['protected_paths'],
            'journal_records': sum(attempts.values()), 'maximum_records_per_question': maximum,
            'metric_scope': 'all', 'expected_questions': 1000, 'frozen_payload_files': len(freeze),
            'verified_files': str(extracted.resolve()), 'original_reference_files_opened': False,
            'per_question_evaluation_decoded': False, 'score_computed': False,
            'model_calls': 0, 'network_calls': 0,
            'limitations': ['Observer proves pinned process exit/absence, not OS exit code zero.',
                'Checks local frozen capsule and archived before/after provenance; no new remote observation.',
                'Per-question evaluation remains opaque; archived metadata cannot prove actual computation.']}
        verified.rename(extracted)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as stream:
        stream.write(json.dumps(report, indent=2, allow_nan=False) + '\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('checkpoint', 'frozen-root', 'extracted', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.checkpoint, args.frozen_root, args.extracted, args.output), sort_keys=True))
