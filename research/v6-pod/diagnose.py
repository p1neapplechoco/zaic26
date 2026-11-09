"""Sanitized diagnostics and paired business bootstrap for completed V6 DEV only."""
import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path
import random
import time

HELPER = Path(__file__).resolve().parents[1] / 'v5-submission/diagnose.py'
_spec = importlib.util.spec_from_file_location('v5_diagnostics', HELPER)
old = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(old)
from src.plan.run_identity import require_dev_validation


def cluster_bootstrap(paired):
    """Resample paired businesses rather than treating questions as independent.

    >>> before = {str(i): dict(n=10, correct=8, wrong=1) for i in range(20)}
    >>> paired = {'before': {'per_business': before}, 'after': {'per_business': {k: dict(v, correct=9) for k,v in before.items()}}}
    >>> result = cluster_bootstrap(paired)
    >>> result['delta_PA'], result['interval_95']
    (0.1, [0.1, 0.1])
    """
    before, after = (paired[k]['per_business'] for k in ('before', 'after'))
    if before.keys() != after.keys() or len(before) != 20:
        raise ValueError('bootstrap requires the same 20 paired DEV businesses')
    clusters = []
    for key in sorted(before):
        a, b = before[key], after[key]
        if type(a['n']) is not int or a['n'] <= 0 or a['n'] != b['n']:
            raise ValueError('paired business question counts differ or are empty')
        clusters.append((b['correct'] - b['wrong'] - a['correct'] + a['wrong'], a['n']))
    rng, values = random.Random(20261109), []
    for _ in range(20000):
        draw = rng.choices(clusters, k=20)
        values.append(sum(delta for delta, _ in draw) / sum(n for _, n in draw))
    return {'delta_PA': sum(d for d, _ in clusters) / sum(n for _, n in clusters),
            'interval_95': [old.quantile(values, .025), old.quantile(values, .975)],
            'businesses': 20, 'resamples': 20000, 'seed': 20261109,
            'method': 'paired business-cluster percentile bootstrap; nearest empirical quantiles',
            'limitations': 'Exploratory interval from one fixed-seed decoding pair and the source bundle. '
                           'It cannot quantify decoding stochasticity or establish causal effects of individual changes.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=Path('/marimo/zaic26/outputs/v6-newpod'))
    out = parser.parse_args().output_dir
    gate_path = out / 'dev-gate.json'
    gate = json.loads(gate_path.read_text())
    if gate.get('status') != 'complete':
        raise ValueError('a completed full DEV gate is required')
    reports, outcomes, details, sources = {}, {}, {}, {}
    for arm in ('control', 'candidate'):
        rid = gate['run_ids'][arm]
        if not isinstance(rid, str) or len(rid) != 64 or any(c not in '0123456789abcdef' for c in rid):
            raise ValueError('gate run ID must be a SHA256 identity')
        folder = out / f'{arm}-study' / arm / rid
        manifest = json.loads((folder / 'dev.run.json').read_text())
        validation = json.loads((folder / 'dev_validation.json').read_text())
        require_dev_validation(rid, validation)
        if manifest.get('run_id') != rid or manifest != validation['identity']:
            raise ValueError('gate run ID, manifest and validation differ')
        outcomes[arm], details[arm] = {}, {}
        reports[arm] = old.arm_report(folder / 'dev.jsonl', outcomes[arm], details[arm])
        side = 'before' if arm == 'control' else 'after'
        if reports[arm] is None or any(v != gate['paired'][side]['all'].get(k) for k,v in reports[arm]['metrics'].items()):
            raise ValueError('completed arm metrics differ from the DEV gate')
        sources[arm] = {'run_id': rid, 'manifest_sha256': old.file_digest(folder / 'dev.run.json'),
                        'validation_sha256': old.file_digest(folder / 'dev_validation.json'),
                        'implementation_digest': old.digest(manifest['implementation'])}
    if outcomes['control'].keys() != outcomes['candidate'].keys():
        raise ValueError('paired DEV IDs differ')
    transitions = dict(Counter(f"{before}->{outcomes['candidate'][qid]}" for qid,before in outcomes['control'].items()))
    if transitions != gate['paired']['transitions']:
        raise ValueError('paired transitions differ from the DEV gate')
    paired = {'transitions': transitions, 'net_points_vs_control': gate['paired']['net_points'],
              'regression_diagnosis': old.regression_report(details['control'], details['candidate'], outcomes['control'], outcomes['candidate'])}
    report = {'generated_at': time.time(), 'scope': 'Completed DEV only; aggregate diagnostics; no HOLDOUT or public labels read',
              'diagnostic_script_sha256': old.file_digest(Path(__file__)), 'helper_sha256': old.file_digest(HELPER),
              'dev_gate_sha256': old.file_digest(gate_path), 'source_freeze_sha256': gate['freeze_sha256'],
              'source_identities': sources, 'arms': reports, 'paired_vs_control': {'candidate': paired},
              'business_cluster_bootstrap': cluster_bootstrap(gate['paired'])}
    temporary = out / 'dev-diagnostics.json.tmp'
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    temporary.replace(out / 'dev-diagnostics.json')
    print(json.dumps({'output': str(out / 'dev-diagnostics.json'), 'business_cluster_bootstrap': report['business_cluster_bootstrap']}, indent=2))


if __name__ == '__main__':
    main()
