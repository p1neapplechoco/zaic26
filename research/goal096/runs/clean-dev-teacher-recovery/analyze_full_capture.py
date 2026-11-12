"""Offline metadata/opaque-request closure only; never decodes a request or imports src."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
WORKER = '43ce6dcd36fea4665d469215708377a360d441801dd3a2fbb2a12c2386bf780b'
MANIFEST = 'ade3ea066a6c7f2473d477bdb90d40a2e6eae4d617c84919617c18858d56477c'
CAPTURE = '14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d'
PROCESS = {'pid': 22414, 'pgid': 22413, 'start_ticks': 3276174}


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    require(path.is_file() and not path.is_symlink(), 'regular evidence file required')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def analyze(actual):
    capture = actual/'out/full/CAPTURE.json'
    manifest = HERE/'frozen-inputs-v1/MANIFEST.json'
    worker = HERE/'capture_inputs.py'
    require(sha(capture) == CAPTURE and sha(manifest) == MANIFEST and sha(worker) == WORKER, 'exact full/manifest/worker pins')
    paths = {'capture': capture, 'manifest': manifest, 'held_worker': worker,
             'launch': actual/'full-launch.json', 'result': actual/'full-result.json'}
    before = {k: sha(p) for k, p in paths.items()}
    data, source = read(capture), read(manifest)
    launch, result = read(paths['launch']), read(paths['result'])
    require(all(result[k] == v for k, v in launch.items()) and all(launch[k] == v for k, v in PROCESS.items()), 'actual child/birth binding')
    require(type(result['returncode']) is int and result['returncode'] == 0 and result['output_sha256'] == CAPTURE,
            'actual successful exit/output binding')
    require(launch['worker_sha256'] == data['worker_sha256'] == WORKER
            and launch['argv'][-2:] == ['--mode', 'full'], 'actual held full worker')
    require(data['status'] == 'input_only_capture_not_teachers' and data['mode'] == 'full'
            and data['source_freeze_sha256'] == '20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
            and data['config_sha256'] == '9ee86dbaefe04aa7e8cc28765182afb18a6ad66e7b859564d7423c708a22479c'
            and data['filtered_view_sha256'] == '7ecbff0d1ceedf26ac76414a5b186eca5d9a8fad1211f5e3ef0519ec829e2d68', 'source/config/view identity')
    expected = {r['id']: r for r in source['rows']}
    ledger = {r['id']: r for r in data['rows']}
    require(len(expected) == len(source['rows']) == len(ledger) == len(data['rows']) == 1808
            and set(expected) == set(ledger), 'exact unique unfiltered denominator')
    require(Counter(r['fold'] for r in ledger.values()) == {'train': 1414, 'validation': 394}
            and (data['all_universe_identities'], data['training_universe'], data['validation_universe'], data['selected_for_capture'])
            == (1808, 1414, 394, 1808), 'full selected/fold denominator')
    request_pins, counts, folds = {}, Counter(), {}
    for ident, row in ledger.items():
        meta = expected[ident]
        require(all(row[k] == meta[k] for k in ('id', 'business_id', 'fold', 'question_sha256')), 'metadata identity drift')
        route = row['route']; counts[route] += 1
        folds.setdefault(row['fold'], Counter())[route] += 1
        if route == 'captured_initial_transport':
            require(meta['fold'] != 'train' or meta['training_allowed'], 'excluded training context captured')
            a = row['attempt']
            require(a['attempt_index'] == a['sample_index'] == 0 and a['mode'] == 'initial'
                    and all(a[k] is None for k in ('finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'request_id', 'plan_hash')),
                    'not an initial pre-reply capture')
            require(all(re.fullmatch('[0-9a-f]{64}', a[k]) for k in ('message_hash', 'schema_hash')), 'initial telemetry hashes')
            rel = Path(row['request_file'])
            require(len(rel.parts) == 2 and rel.parts[0] == 'requests' and rel.suffix == '.json'
                    and rel.stem == digest(ident) and rel.as_posix() not in request_pins, 'unique safe ID-bound request filename')
            path = capture.parent/rel
            require(path.resolve().is_relative_to((capture.parent/'requests').resolve())
                    and sha(path) == row['request_sha256'], 'opaque request hash')
            request_pins[rel.as_posix()] = row['request_sha256']
        elif route == 'no_chat_return':
            require('request_file' not in row and 'request_sha256' not in row
                    and isinstance(row.get('status'), str) and re.fullmatch('[0-9a-f]{64}', row['errors_sha256']), 'no-chat accounting')
        elif route == 'protected_context_copy_excluded':
            require(meta['fold'] == 'train' and not meta['training_allowed'], 'unjustified protected exclusion')
        else:
            raise ValueError('unexpected full-capture route')
    request_root = capture.parent/'requests'
    require(request_root.is_dir() and not request_root.is_symlink(), 'regular request directory required')
    entries = list(request_root.rglob('*'))
    require(not any(p.is_symlink() or p.is_dir() for p in entries)
            and {p.relative_to(capture.parent).as_posix() for p in entries} == set(request_pins), 'exact regular request inventory')
    require(data['route_counts'] == dict(counts) and sum(counts.values()) == 1808
            and data['complete_selected_request_capture'] is (counts['captured_initial_transport'] == 1808), 'complete versus selected accounting')
    snapshot = data['protected_snapshot']
    require(snapshot['files'] == 522 and snapshot['unchanged'] is True
            and snapshot['before_sha256'] == snapshot['after_sha256']
            and data['forbidden_API_attempts'] == [] and data['HTTP_model_reply_answer_target_tokenizer_calls'] == 0
            and data['semantic_certification'] is False and data['token_lengths_measured'] is False
            and data['prompt_truncation'] is False, 'snapshot/API/certification boundary')
    require(before == {k: sha(p) for k, p in paths.items()}, 'metadata changed during offline analysis')
    require(all(sha(capture.parent/name) == pin for name, pin in request_pins.items()), 'request bytes changed during analysis')
    return {'status': 'PASS_INDEPENDENT_FULL_METADATA_OPAQUE_REQUEST_CLOSURE', 'actual_process': PROCESS,
            'actual_returncode': 0, 'input_pins': before, 'all_universe_identities': 1808,
            'folds': {k: dict(v) for k, v in folds.items()}, 'selected': 1808, 'route_counts': dict(counts),
            'captured': counts['captured_initial_transport'], 'complete_selected_request_capture': data['complete_selected_request_capture'],
            'exact_regular_request_inventory': True, 'opaque_request_hashes': request_pins,
            'protected_snapshot': snapshot, 'source_index_queries_reported': data['source_index_queries'],
            'forbidden_API_attempts_reported': [], 'HTTP_model_reply_answer_target_tokenizer_calls_reported': 0,
            'request_bodies_decoded_by_reviewer': 0, 'token_lengths_measured': False, 'semantic_certification': False,
            'limits': ['Request files hash-only; canonical message/schema hashes are present but not recomputed from prompt bodies.',
                       'Native522-file snapshot is receipt-checked, not rehashed natively by this analysis.',
                       'Input construction does not produce certified teachers, generated targets or model replies.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--actual-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=HERE/'analysis/FULL_RECONCILIATION_A.json')
    args = parser.parse_args(); actual, output = args.actual_dir.resolve(), args.output.resolve()
    require(output.is_relative_to(HERE/'analysis') and not output.exists()
            and not output.is_relative_to(actual), 'fresh analysis-only output disjoint from evidence required')
    report = analyze(actual)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as stream:
        json.dump(report, stream, indent=2); stream.write('\n')
    print(json.dumps({k: report[k] for k in ('status', 'all_universe_identities', 'selected', 'captured', 'route_counts', 'complete_selected_request_capture')}))


if __name__ == '__main__':
    main()
