#!/usr/bin/env python3
"""Compare pinned completed public score metadata; never decode answer bodies."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
OLD = ROOT / 'research/goal096/runs/v45/full-public-v45'
NEW = HERE.parent / 'public-terminal-review/v2'
FILES = NEW / 'verified-terminal-files'
TELEMETRY = HERE.parent / 'public-telemetry/TELEMETRY.json'
REFERENCE = '39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'
RECEIPT = 'a1da4ba3a83aa474da5cff7dbb6da819761f426743e31e22d82da24af6535c45'
QUESTIONS = 'b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
EVALUATOR = '957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
SCORER = 'dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3'
FIXED = {
    ROOT / 'research/goal096/V45_VERIFICATION.json': 'f39ec694c9863dd37402dce85e2a5c5a9830ff46310e7ac85ec33f37025b04db',
    OLD / 'independent-score.json': '7a17eb27fafe4a8a71374e162420d7eb0386c6a7c701327434389c456415de59',
    NEW / 'terminal-provenance.json': '6d6fb87c3e528610c83edef600385f8742cc49c2f49cc26d0e166df37d8e4bdd',
    NEW / 'independent-official-score.json': '8361d25111a54309c91c1d3df5f26c458d3c6f50178c6838adcc85332a0c2b65',
    NEW / 'independent-official-summary.json': '91fae0642dd7e66105d3853a311baf2a4906c1b4b100a9983201311915f7d20b',
    TELEMETRY: '1545a1ab08a126e10b2abb44bb5086b1f060334c66d41e0ab92c9c1d52126e7d',
}
CASE_KEYS = {'id', 'business_id', 'reference_type', 'prediction_type', 'score', 'missing_prediction'}
STATES = ('C', 'W', 'A')
STATE = {1: 'C', -1: 'W', 0: 'A'}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    require(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)), 'regular_input_required')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def score_projection(data):
    """Project the sealed scorer's two-space pretty JSON; nested answer bytes stay opaque."""
    start, end = b'\n  "details": [\n', b'\n  "metadata": {'
    require(data.count(start) == data.count(end) == 1, 'sealed_score_format')
    head, rest = data.split(start)
    middle, tail = rest.split(end)
    require(head.rstrip().endswith(b',') and middle.rstrip().endswith(b'],'), 'score_array_framing')
    summary = json.loads(head.rstrip()[:-1] + b'\n}')
    summary.update(json.loads(b'{\n  "metadata": {' + tail))
    cases, current = [], None
    for line in middle.splitlines():
        if line == b'    {':
            require(current is None, 'detail_object_start')
            current = {}
        elif line in (b'    },', b'    }'):
            require(current is not None and set(current) == CASE_KEYS, 'detail_metadata_inventory')
            cases.append(current)
            current = None
        elif line.startswith(b'      "'):
            match = re.fullmatch(rb'      "([^"\\]+)": (.*?)(?:,)?', line)
            require(match is not None and current is not None, 'detail_metadata_field')
            key = match[1].decode('ascii')
            if key in CASE_KEYS:
                require(key not in current, 'duplicate_detail_metadata')
                current[key] = json.loads(match[2])
            else:
                require(key in {'prediction', 'reference'}, 'unexpected_detail_field')
                # Never pass either opaque value, or its nested lines, to a JSON decoder.
        elif current is None:
            require(line == b'  ],' or not line.strip(), 'detail_outer_framing')
    require(current is None, 'unfinished_detail_object')
    return summary, cases


def metrics(scores):
    counts = Counter(scores)
    return {'n': len(scores), 'correct': counts[1], 'wrong': counts[-1], 'abstain': counts[0],
            'PA': round(sum(scores) / len(scores), 6)}


def paired(rows):
    matrix = {old: {new: 0 for new in STATES} for old in STATES}
    for row in rows:
        matrix[STATE[row['V45_score']]][STATE[row['V52_score']]] += 1
    return {'n': len(rows), 'V45': metrics([r['V45_score'] for r in rows]),
        'V52': metrics([r['V52_score'] for r in rows]), 'transition_matrix': matrix,
        'signed_point_delta': sum(r['delta'] for r in rows),
        'signed_point_gains': sum(r['delta'] for r in rows if r['delta'] > 0),
        'signed_point_losses': sum(r['delta'] for r in rows if r['delta'] < 0),
        'changed_cases': sum(r['delta'] != 0 for r in rows),
        'improved_cases': sum(r['delta'] > 0 for r in rows), 'regressed_cases': sum(r['delta'] < 0 for r in rows)}


def self_check():
    fixture = (b'{\n  "all": {"n": 1},\n  "details": [\n    {\n'
        b'      "id": "fictional",\n      "business_id": "invented",\n'
        b'      "reference_type": "number",\n      "prediction_type": "number",\n'
        b'      "score": 1,\n      "missing_prediction": false,\n'
        b'      "prediction": {\n        OPAQUE_NON_JSON_PREDICTION\n      },\n'
        b'      "reference": {\n        OPAQUE_NON_JSON_REFERENCE\n      }\n'
        b'    }\n  ],\n  "metadata": {"fictional": true}\n}\n')
    summary, cases = score_projection(fixture)
    require(summary['all']['n'] == 1 and cases[0]['score'] == 1, 'opaque_projection_self_check')
    try:
        score_projection(fixture.replace(b'      "score": 1,', b'      "score": 1,\n      "score": 1,'))
    except ValueError:
        pass
    else:
        raise AssertionError('duplicate score accepted')
    rows = [{'V45_score': old, 'V52_score': new, 'delta': new - old}
            for old, new in ((1, -1), (-1, 1), (0, 1))]
    check = paired(rows)
    require(check['signed_point_delta'] == 1 and check['transition_matrix']['C']['W'] == 1,
            'paired_arithmetic_self_check')


def build():
    self_check()
    inputs = dict(FIXED)

    def read(path, expected):
        require(sha(path) == expected, 'input_pin_changed:' + str(path.relative_to(ROOT)))
        inputs[path] = expected
        return path.read_bytes()

    root45 = json.loads(read(ROOT / 'research/goal096/V45_VERIFICATION.json', FIXED[ROOT / 'research/goal096/V45_VERIFICATION.json']))
    proof52 = json.loads(read(NEW / 'terminal-provenance.json', FIXED[NEW / 'terminal-provenance.json']))
    require(root45['status'] == 'full_public_independently_verified' and root45['verification']['passed'] is True,
            'accepted_V45_verification')
    require(proof52['status'] == 'PASS_terminal_provenance' and proof52['terminal_complete'] is True
        and proof52['process_exited'] is True and proof52['completed_cases'] == proof52['total_cases'] == 1000
        and proof52['checker_sha256'] == '54c94294463df4c220b9510c8e4927f6832679828f651382151490f4784141e2',
        'accepted_V52_terminal_provenance')
    old_summary, old_cases = score_projection(read(OLD / 'independent-score.json', root45['independent_score_sha256']))
    new_summary, new_cases = score_projection(read(NEW / 'independent-official-score.json', FIXED[NEW / 'independent-official-score.json']))
    require(new_summary == json.loads(read(NEW / 'independent-official-summary.json', FIXED[NEW / 'independent-official-summary.json'])),
            'independent_V52_summary_drift')
    proofs = (root45['verification']['terminal_file_pins'], proof52['terminal_file_pins'])
    before, runs = [], []
    for directory, proof, summary, cases in zip((OLD, FILES), proofs, (old_summary, new_summary), (old_cases, new_cases)):
        require(summary['scope'] == 'all' and summary['reference_n'] == summary['evaluated_n'] == 1000
            and summary['missing_outside_scope_ignored'] == summary['missing_predictions_scored_as_abstain'] == 0,
            'complete_all1000_score_scope')
        meta = summary['metadata']
        require(meta['reference']['sha256'] == REFERENCE and meta['questions']['sha256'] == QUESTIONS
            and meta['prediction']['sha256'] == proof['submission.jsonl']
            and meta['leaderboard_receipt']['sha256'] == RECEIPT
            and meta['leaderboard_receipt_sha256_matches_reference'] is True
            and meta['scorer'] == 'src.evaluator.score_single_prediction', 'shared_owner_reference_and_scoring_inputs')
        read(directory / 'submission.jsonl', proof['submission.jsonl'])  # Hash only; no prediction decoder.
        auto = json.loads(read(directory / 'evaluation.json', proof['evaluation.json']))
        require(all(auto[k] == summary[k] for k in ('scope', 'reference_n', 'evaluated_n', 'all', 'by_business', 'by_type')),
                'automatic_and_independent_metric_aggregates')
        require(auto['metadata']['reference']['sha256'] == REFERENCE
            and auto['metadata']['questions']['sha256'] == QUESTIONS
            and auto['metadata']['prediction']['sha256'] == proof['submission.jsonl'], 'automatic_input_provenance')
        oracle = json.loads(read(directory / 'evaluation-oracle-freeze.json', proof['evaluation-oracle-freeze.json']))
        require(oracle['unchanged'] is True and oracle['before'] == oracle['after']
            and {Path(name).name: value for name, value in oracle['before'].items()}
                == {'submission.jsonl': REFERENCE, 'leaderboard-result.json': RECEIPT}, 'owner_reference_oracle_freeze')
        before.append(json.loads(read(directory / 'frozen-artifacts.before.json', proof['frozen-artifacts.before.json'])))
        runs.append(json.loads(read(directory / 'records.run.json', proof['records.run.json'])))
        require(len(cases) == len({r['id'] for r in cases}) == 1000
            and all(type(r['score']) is int and r['score'] in STATE and r['missing_prediction'] is False for r in cases),
            'unique_complete_case_score_metadata')
        require(metrics([r['score'] for r in cases]) == summary['all'], 'case_score_aggregate_drift')
        for field, aggregate in (('business_id', 'by_business'), ('reference_type', 'by_type')):
            require({key: metrics([r['score'] for r in cases if r[field] == key]) for key in {r[field] for r in cases}}
                == summary[aggregate], 'case_score_group_aggregate_drift')
    question_data = read(FILES / 'questions.jsonl', QUESTIONS)
    header = re.compile(rb'^\s*\{\s*"id"\s*:\s*"([^"\\]+)"\s*,\s*"business_id"\s*:\s*"([^"\\]+)"\s*,\s*"question"\s*:')
    identities = []
    for raw in question_data.splitlines():
        match = header.match(raw)
        require(match is not None, 'official_question_metadata_header')
        identities.append(tuple(part.decode('ascii') for part in match.groups()))
    official = dict(identities)
    require(len(official) == len(identities) == 1000 and len(set(official.values())) == 14, 'official_question_ID_population')
    old, new = ({r['id']: r for r in cases} for cases in (old_cases, new_cases))
    require(set(old) == set(new) == set(official), 'paired_exact_all1000_IDs')
    exposure = json.loads(read(TELEMETRY, FIXED[TELEMETRY]))['exposure_by_question']
    require(set(exposure) == set(official) and all(value is None or type(value) is bool for value in exposure.values())
        and Counter(exposure.values()) == {True: 692, False: 243, None: 65}, 'advice_exposure_IDs_and_counts')
    pairs = []
    for qid in sorted(official):
        a, b = old[qid], new[qid]
        require(a['business_id'] == b['business_id'] == official[qid]
            and a['reference_type'] == b['reference_type'], 'paired_business_or_reference_type_drift')
        pairs.append({'id': qid, 'business_id': a['business_id'], 'reference_type': a['reference_type'],
            'V45_score': a['score'], 'V52_score': b['score'], 'delta': b['score'] - a['score'],
            'V52_advice_exposure': exposure[qid]})
    for capsule in (ROOT / 'research/goal096/frozen-v45', ROOT / 'research/goal096/candidate-v52-test-fixed'):
        read(capsule / 'src/evaluator.py', EVALUATOR)
        read(capsule / 'scripts/score_public.py', SCORER)
    result = paired(pairs)
    require(result['V45'] == root45['all'] and result['V52'] == new_summary['all']
        and result['signed_point_delta'] == -3, 'expected_completed_run_totals')
    source_names = set(before[0]['source']) | set(before[1]['source'])
    changed_source = sorted(name for name in source_names if before[0]['source'].get(name) != before[1]['source'].get(name))
    require(set(before[0]['prepared']) == set(before[1]['prepared']), 'prepared_inventory_names_changed')
    changed_prepared = sorted(name for name in before[0]['prepared']
        if before[0]['prepared'][name] != before[1]['prepared'][name])

    def raw_hashes(snapshot):
        return {name.split('/data/public_test/', 1)[1]: value for name, value in snapshot['source_inputs'].items()}

    config_diff = {key: {'V45': runs[0]['config'].get(key), 'V52': runs[1]['config'].get(key)}
        for key in set(runs[0]['config']) | set(runs[1]['config']) if runs[0]['config'].get(key) != runs[1]['config'].get(key)}
    comparison = {**result, 'status': 'completed_all1000_case_score_comparison', 'PA_delta': -0.003,
        'V45_run_id': root45['run_id'], 'V52_run_id': proof52['study_id'],
        'by_business': {key: paired([r for r in pairs if r['business_id'] == key]) for key in sorted(set(official.values()))},
        'by_type': {key: paired([r for r in pairs if r['reference_type'] == key]) for key in sorted({r['reference_type'] for r in pairs})},
        'changed_case_scores': [r for r in pairs if r['delta']], 'all_case_score_pairs_sha256': digest(pairs),
        'advice_exposure': {'telemetry_sha256': FIXED[TELEMETRY],
            'definition': 'Validated untrusted-advice paragraph/marker/payload in stored sample.messages; not per-attempt call coverage.',
            'groups': {label: paired([r for r in pairs if r['V52_advice_exposure'] is value])
                for label, value in (('advice_present', True), ('planner_messages_without_advice', False), ('no_planner_samples', None))},
            'causal_effect_established': False,
            'limits': 'Groups are defined by V52 observed message exposure, not randomized assignment. Null means no planner samples, not an unexposed planner call.'},
        'unchanged_cases': sum(not r['delta'] for r in pairs),
        'input_provenance': {'reference_sha256': REFERENCE, 'questions_sha256': QUESTIONS,
            'V45_submission_sha256': root45['submission_sha256'], 'V52_submission_sha256': proofs[1]['submission.jsonl'],
            'evaluator_sha256': EVALUATOR, 'scorer_sha256': SCORER, 'owner_reference_same': True,
            'original_reference_files_opened': False, 'prediction_or_reference_answer_bodies_decoded': False,
            'question_texts_decoded': False, 'case_scores_recomputed_from_answers': False},
        'comparability': {'workers': {'V45': runs[0]['runtime']['workers'], 'V52': runs[1]['runtime']['workers']},
            'server_capacity': [r['full_public']['server_max_num_seqs_declared'] for r in runs],
            'infra_retry_passes': [r['full_public']['infra_retry_passes'] for r in runs],
            'config_diff': config_diff, 'changed_source_files': changed_source,
            'prepared_hashes_changed': len(changed_prepared), 'prepared_files_each': [len(b['prepared']) for b in before],
            'context_fingerprints_equal': before[0]['context_fingerprints'] == before[1]['context_fingerprints'],
            'raw_input_hashes_equal_after_path_normalization': raw_hashes(before[0]) == raw_hashes(before[1]),
            'causal_effect_established': False,
            'limits': 'Separate invocations; batching/timing, prepared bytes, source and advice configuration differ. Both used 32 workers. No repeat-run variance estimate.'},
        'decision': 'V45 remains the selected best .931; V52 measured .928 and does not meet .96.'}
    for path, expected in inputs.items():
        require(sha(path) == expected, 'input_changed_during_comparison')
    require(sum(group['n'] for group in comparison['advice_exposure']['groups'].values()) == 1000
        and sum(group['signed_point_delta'] for group in comparison['advice_exposure']['groups'].values()) == -3,
        'exposure_partition_reconciliation')
    verification = {'status': 'PASS_metadata_and_case_scores_only', 'script_sha256': sha(Path(__file__).resolve()),
        'input_pins': {str(p.relative_to(ROOT)): expected for p, expected in sorted(inputs.items())},
        'case_score_rows_each': 1000, 'unique_shared_official_IDs': 1000, 'businesses': 14,
        'all_aggregate_and_grouped_score_counts_match': True, 'same_authorized_owner_reference': True,
        'advice_exposure_counts': {'advice_present': 692, 'planner_messages_without_advice': 243, 'no_planner_samples': 65},
        'projection_self_checks': 'opaque invalid fictional bodies skipped; duplicate case field rejected; paired arithmetic verified',
        'original_reference_files_opened': False, 'prediction_or_reference_bodies_decoded': False,
        'question_texts_decoded': False, 'fresh_score_or_inference_computed': False,
        'production_source_edits': 0, 'model_calls': 0, 'remote_calls': 0,
        'limitation': 'Reference hashes checked through accepted root/score/oracle receipts; original reference bytes were not reopened.'}
    return comparison, verification


def report(c):
    lines = ['# V52 versus accepted V45: completed public1000', '',
        'V52 scored **947 correct, 19 wrong, 34 abstain; PA .928**. V45 remains **948 correct, 17 wrong, 35 abstain; PA .931**. The observed difference is **−3 signed points / −.003 PA**; V45 remains selected and the .96 goal is unmet.', '',
        'Rows are V45; columns are V52. C = correct, W = wrong, A = abstain.', '',
        '| V45 → V52 | C | W | A |', '|---|---:|---:|---:|']
    for old in STATES:
        row = c['transition_matrix'][old]
        lines.append(f'| {old} | {row["C"]} | {row["W"]} | {row["A"]} |')
    lines += ['', f'{c["changed_cases"]} case scores changed: {c["improved_cases"]} improved, {c["regressed_cases"]} regressed; {c["unchanged_cases"]} unchanged. Gains contributed +{c["signed_point_gains"]} signed points; losses contributed {c["signed_point_losses"]}. Exact changed IDs and score transitions are in COMPARISON.json; no question text or answer bodies are included.', '',
        '| Business | V45 C/W/A | V52 C/W/A | Δ signed points |', '|---|---|---|---:|']
    for key, row in c['by_business'].items():
        a, b = row['V45'], row['V52']
        lines.append(f'| {key} | {a["correct"]}/{a["wrong"]}/{a["abstain"]} | {b["correct"]}/{b["wrong"]}/{b["abstain"]} | {row["signed_point_delta"]:+d} |')
    lines += ['', '| Reference type | V45 C/W/A | V52 C/W/A | Δ signed points |', '|---|---|---|---:|']
    for key, row in c['by_type'].items():
        a, b = row['V45'], row['V52']
        lines.append(f'| {key} | {a["correct"]}/{a["wrong"]}/{a["abstain"]} | {b["correct"]}/{b["wrong"]}/{b["abstain"]} | {row["signed_point_delta"]:+d} |')
    lines += ['', '| V52 stored-message exposure | n | Changed scores | Improved | Regressed | Δ signed points |',
              '|---|---:|---:|---:|---:|---:|']
    for label, row in c['advice_exposure']['groups'].items():
        lines.append(f'| {label} | {row["n"]} | {row["changed_cases"]} | {row["improved_cases"]} | {row["regressed_cases"]} | {row["signed_point_delta"]:+d} |')
    lines += ['', 'Exposure comes from the pinned TELEMETRY.json ID-to-true/false/null map. It describes stored planner messages; null means no planner samples. This observational grouping does not isolate advice effects, establish semantic correctness, or establish exposure separately for every repair attempt.']
    lines += ['', 'Both independent score files cover exactly the same 1000 official IDs and use the same authorized owner reference 39928db3… and question file b33ae585…. Submission hashes match accepted terminal proofs; scorer dd1baae6… and evaluator 957c99df… are unchanged. Automatic and independent aggregate, business and type results match for each run.', '',
        'This is an observed comparison, not an isolated causal effect of model advice. Both used 32 workers, capacity 48 and infra retries 2. The config changes intent_source from deterministic to model; model_intent.py, pipeline.py and schema.py differ. Raw-input hashes and context fingerprints match, while 32/56 prepared-file hashes differ. Timing, batching and separate invocation state remain uncontrolled; there are no repeat runs to estimate run variance.', '',
        'These are repository metric results against the same owner-authorized reference; official accepted alias sets remain unavailable. No predictions, reference answers or question texts were decoded for this comparison, and no new score, inference, production change or remote call was made.']
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-existing', action='store_true')
    args = parser.parse_args()
    comparison, verification = build()
    outputs = {'COMPARISON.json': json.dumps(comparison, indent=2, allow_nan=False) + '\n',
        'VERIFICATION.json': json.dumps(verification, indent=2, allow_nan=False) + '\n', 'REPORT.md': report(comparison)}
    if not args.check_existing:
        require(all(not (HERE / name).exists() and not (HERE / name).is_symlink() for name in outputs), 'fresh_report_paths_required')
    for name, value in outputs.items():
        path = HERE / name
        if args.check_existing:
            require(path.read_text() == value, 'comparison_not_reproducible:' + name)
        else:
            with path.open('x') as stream:
                stream.write(value)
    print(json.dumps({key: comparison[key] for key in ('status', 'V45', 'V52', 'transition_matrix', 'signed_point_delta', 'changed_cases')}))
