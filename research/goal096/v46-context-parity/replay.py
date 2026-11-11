"""Replay saved baseline plans against pinned frozen contexts. No inference or references."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False, default=str)


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def file_sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def multiset(values):
    return Counter(encoded(value) for value in values)


def classify(expected, actual, plan, names=None):
    """Strict parity first; diagnostic alias/order classes never count as exact parity."""
    if digest(expected) == digest(actual):
        return 'exact'
    if expected.get('type') != actual.get('type'):
        return 'became_unanswerable' if actual.get('type') == 'unanswerable' else 'answer_type_changed'
    kind = expected['type']
    if kind == 'unanswerable':
        return 'unanswerable_reason_only'
    left, right = expected.get('answer'), actual.get('answer')
    if left == right:
        return 'numeric_representation_only'
    if kind == 'table' and left['columns'] == right['columns'] and multiset(left['rows']) == multiset(right['rows']):
        return 'table_row_order_only'
    if kind == 'list' and multiset(left) == multiset(right):
        return 'list_order_only'
    if names is None:
        return 'value_changed'

    def label(value, role):
        if not isinstance(value, str) or role not in names.pairs:
            return value
        try:
            identities = names.resolve(role, value)
        except (ValueError, TypeError, KeyError):
            return value
        return {'source_role': role, 'identity': identities[0]} if len(identities) == 1 else value

    role = plan.get('by')
    if kind == 'string':
        return 'source_label_only' if label(left, role) == label(right, role) else 'value_changed'
    if kind == 'list' and role:
        left, right = [label(x, role) for x in left], [label(x, role) for x in right]
    elif kind == 'table' and left['columns'] == right['columns'] and role:
        left = [[label(row[0], role), *row[1:]] for row in left['rows']]
        right = [[label(row[0], role), *row[1:]] for row in right['rows']]
    else:
        return 'value_changed'
    if left == right:
        return 'source_label_only'
    return 'source_label_and_order' if multiset(left) == multiset(right) else 'value_changed'


def changed_paths(left, right, prefix=''):
    if isinstance(left, dict) and isinstance(right, dict):
        return [path for key in sorted(set(left) | set(right)) for path in
                changed_paths(left.get(key), right.get(key), prefix + '/' + key)]
    return [] if left == right else [prefix]


def self_test():
    import datetime as dt
    assert classify({'type': 'number', 'answer': 3}, {'type': 'number', 'answer': 4}, {}) == 'value_changed'
    assert classify({'type': 'number', 'answer': 3}, {'type': 'number', 'answer': 3.0}, {}) == 'numeric_representation_only'
    assert classify({'type': 'number', 'answer': 3}, {'type': 'percent', 'answer': 3}, {}) == 'answer_type_changed'
    assert classify({'type': 'number', 'answer': 3}, {'type': 'unanswerable', 'reason': 'absent'}, {}) == 'became_unanswerable'
    assert classify({'type': 'unanswerable', 'reason': 'a'}, {'type': 'unanswerable', 'reason': 'b'}, {}) == 'unanswerable_reason_only'
    assert classify({'type': 'list', 'answer': [1, 2]}, {'type': 'list', 'answer': [2, 1]}, {}) == 'list_order_only'
    a = {'type': 'table', 'answer': {'columns': ['name', 'v'], 'rows': [['a', 1], ['b', 2]]}}
    b = {'type': 'table', 'answer': {'columns': ['name', 'v'], 'rows': [['b', 2], ['a', 1]]}}
    assert classify(a, b, {}) == 'table_row_order_only'
    assert classify(a, a, {}) == 'exact'
    assert classify({'type': 'list', 'answer': [1, 1, 2]}, {'type': 'list', 'answer': [1, 2, 2]}, {}) == 'value_changed'
    assert changed_paths({'caps': {'a': 1}}, {'caps': {'a': 2}}) == ['/caps/a']
    assert digest({'params': [dt.date(2049, 4, 6)]}) == digest({'params': ['2049-04-06']})
    print('11 pure comparison/trace controls passed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--prepared', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    payload, source_root, prepared, out = [p.resolve() for p in (args.payload, args.source_root, args.prepared, args.out)]
    assert not out.exists() and not out.is_relative_to(prepared) and not out.is_relative_to(source_root / 'src')
    assert file_sha(payload / 'manifest.json') == args.manifest_sha256, 'unreviewed payload manifest'
    manifest = json.loads((payload / 'manifest.json').read_text())
    assert manifest['format'] == 1 and manifest['reference_answers_read'] is False
    for name, pin in manifest['files'].items():
        assert Path(name).name == name and file_sha(payload / name) == pin, name
    target = json.loads((payload / 'v46-snapshot.json').read_text())
    baseline = json.loads((payload / 'v45-snapshot.json').read_text())
    profiles = json.loads((payload / 'v45-rendered-profiles.json').read_text())
    cases = [json.loads(line) for line in (payload / 'plans.jsonl').open()]
    assert len(cases) == manifest['cases'] and len({x['case_id'] for x in cases}) == len(cases)
    for case in cases:
        assert digest(case['plan']) == case['plan_sha256'] and digest(case['expected']) == case['expected_sha256']
    source_pins = {source_root / name: pin for name, pin in target['source'].items()}
    prepared_pins = {prepared / name: pin for name, pin in target['prepared'].items()}
    raw_pins = {source_root / 'data/public_test' / name.split('/data/public_test/', 1)[1]: pin
                for name, pin in target['source_inputs'].items()}
    for path, pin in {**source_pins, **prepared_pins, **raw_pins}.items():
        assert file_sha(path) == pin, 'frozen input differs: ' + str(path)

    def no_external_calls(event, unused_args):
        if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system'}:
            raise RuntimeError('read-only replay blocked external call: ' + event)
    sys.addaudithook(no_external_calls)
    assert 'src' not in sys.modules, 'run helper in a fresh Python process'
    sys.path.insert(0, str(source_root))
    import src
    from src.plan.semantic import load_semantic
    from src.plan.names import NameIndex
    from src.plan.engine import evaluate
    from src.plan.periods import load_calendar
    from src.plan.prompt import profile_for_surface
    from src.plan.json_schema import surface_fields, surface_measures
    from src.plan.rules import enabled_measures, enabled_fields, enabled_comparisons
    assert Path(src.__file__).resolve().parent == source_root / 'src', 'wrong runtime source'
    split = source_root / 'data/public_test'
    calendar = load_calendar(str(split / 'calendar.csv'))
    rulebook = (split / 'rulebook.md').read_text()
    contexts, context_report = {}, {}
    for business in sorted(profiles):
        sem = load_semantic(prepared / 'sem', business)
        contexts[business] = sem, NameIndex.from_semantic(sem)
        fields = enabled_fields(rulebook, sem.profile) & surface_fields(sem.profile, True)
        enabled = surface_measures(enabled_measures(rulebook, sem.profile), sem.profile, True)
        profile = profile_for_surface(sem.profile, fields=fields, extended_tools=True)
        if 'delivered_qty' not in enabled and 'capabilities' in profile:
            profile['capabilities'].pop('delivery_lines', None)
        profile['recorded_measures'] = sorted(set(profile.get('measures', [])) & enabled)
        profile['measures'] = sorted(enabled)
        profile['ledger_grain'] = 'ticket' if profile.get('ticket_ledger') else 'order' if sem.no_items else 'order_line'
        profile['comparisons'] = sorted(enabled_comparisons(rulebook))
        context_report[business] = {'rendered_profile_matches_v45': profile == profiles[business],
            'changed_profile_paths': changed_paths(profiles[business], profile), 'status': sem.status,
            'fingerprint_matches_v45': target['context_fingerprints'][business] == baseline['context_fingerprints'][business],
            'capability_states': {k: v.get('status') for k, v in sem.profile.get('capabilities', {}).items()},
            'roles_sha256': digest(sem.roles), 'checks_sha256': digest(sem.checks)}
    out.mkdir(parents=True)
    (out / 'contexts.json').write_text(json.dumps(context_report, ensure_ascii=False, indent=2) + '\n')
    cache, totals, errors = {}, Counter(), 0
    start = time.monotonic()
    with (out / 'results.jsonl').open('w') as stream:
        for case in cases:
            key = (case['business_id'], case['as_of_date'], case['plan_sha256'])
            sem, names = contexts[case['business_id']]
            if key not in cache:
                trace = []
                try:
                    answer = evaluate(case['plan'], sem, names, case['as_of_date'], calendar, trace)
                    cache[key] = {'answer': answer, 'sql_sha256': digest(trace)}
                except Exception as error:
                    cache[key] = {'error_class': type(error).__name__, 'error': str(error), 'sql_sha256': digest(trace)}
                if len(cache) % 50 == 0:
                    print(json.dumps({'unique_executions': len(cache), 'cases_done': sum(totals.values()),
                                      'elapsed_s': round(time.monotonic() - start, 1)}), flush=True)
            result = cache[key]
            row = {k: case[k] for k in ('case_id', 'id', 'origin', 'business_id', 'as_of_date',
                                        'record_line', 'record_line_sha256', 'plan_sha256', 'expected_sha256')}
            row['actual_sql_sha256'] = result['sql_sha256']
            if 'answer' in result:
                row['category'] = classify(case['expected'], result['answer'], case['plan'], names)
                row['actual_sha256'] = digest(result['answer'])
                if row['category'] != 'exact':
                    row.update(expected=case['expected'], actual=result['answer'], plan=case['plan'])
            else:
                errors += 1
                row.update(category='replay_error', **result, expected=case['expected'], plan=case['plan'])
            totals[row['category']] += 1
            stream.write(encoded(row) + '\n')
    for path, pin in {**source_pins, **prepared_pins, **raw_pins}.items():
        assert file_sha(path) == pin, 'frozen input mutated: ' + str(path)
    assert len(cache) == manifest['unique_executions'] and sum(totals.values()) == manifest['cases']
    summary = {'complete': True, 'cases': len(cases), 'unique_executions': len(cache), 'categories': dict(totals),
        'strict_all_equal': totals['exact'] == len(cases), 'replay_errors': errors,
        'all_rendered_profiles_equal': all(x['rendered_profile_matches_v45'] for x in context_report.values()),
        'frozen_source_prepared_and_raw_inputs_unchanged': True, 'elapsed_s': round(time.monotonic() - start, 2),
        'baseline_records_sha256': manifest['baseline_records']['sha256'],
        'payload_manifest_sha256': args.manifest_sha256, 'helper_sha256': file_sha(__file__),
        'output_sha256': {name: file_sha(out / name) for name in ('contexts.json', 'results.jsonl')},
        'model_calls': 0, 'network_calls': 0, 'reference_answers_read': False,
        'scope_limit': 'Covers every saved answered V45 plan sample and direct plan, not every possible query or source fact.'}
    (out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    print('CONTEXT_PARITY=' + encoded(summary), flush=True)


if __name__ == '__main__':
    self_test() if sys.argv[1:] == ['--self-test'] else main()
