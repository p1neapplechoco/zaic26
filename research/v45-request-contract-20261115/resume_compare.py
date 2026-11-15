"""Compare a fresh, closed source-only audit against immutable V45 source pins.

The historical validator is hash checked and mechanically given explicit receipt
and configuration paths. Its closure, row, pairing and exposure checks stay intact.
"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
HISTORICAL_SHA = 'a258d118230e8542ac5ef2cbeaa89e1fadd29ecd1064917beffc4ffa93bf03c8'
NATIVE_SHA = 'be75f5ee7467b301a25ac90069bd3de995af48230b31efa5a696870abe724d9c'
CANDIDATE_SHA = '987c620fabf8ea54e7b0ffc02b102819c27ea2da216105e3c90a671b7268bd0f'
CANDIDATE_FREEZE_SHA = 'c4079899d1007386fd444b3db775cda85722b6df01888261a0d712f4a734bffe'

# Only dependency plumbing changes; no validation expression is removed or relaxed.
DERIVATION = (
    ('def load_run(directory, cohort, arm, expected_config):',
     'def load_run(directory, cohort, arm, expected_config, code_receipt_path):'),
    ("read(HERE / 'NATIVE_COVERAGE_CODE.json')['runtime/native_arm.py']",
     "read(code_receipt_path)['runtime/native_arm.py']"),
    ('def compare(root):', 'def compare(root, *, code_receipt_path, config_path):'),
    ("config_path = HERE.parent / 'v45-goal/candidate-config.json'", 'config_path = Path(config_path)'),
    ("cohort, arm, config) for arm in ARMS}", "cohort, arm, config, code_receipt_path) for arm in ARMS}"),
    ("sha(HERE / 'NATIVE_COVERAGE_CODE.json')", 'sha(code_receipt_path)'),
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def historical_validator():
    path = HERE / 'compare_coverage.py'
    require(sha(path) == HISTORICAL_SHA, 'historical comparator source pin differs')
    source = path.read_text()
    for old, new in DERIVATION:
        require(source.count(old) == 1, 'historical comparator derivation is not exact')
        source = source.replace(old, new)
    namespace = {'__file__': str(path), '__name__': 'resumed_historical_coverage'}
    exec(compile(source, str(path), 'exec'), namespace)
    return namespace, hashlib.sha256(source.encode()).hexdigest()


def compare(root, *, code_receipt, config_path, baseline_freeze):
    """Validate all four arms using a fresh receipt and the original freeze/config."""
    validator, derived_sha = historical_validator()
    root, code_receipt, config_path, baseline_freeze = (
        Path(p).resolve() for p in (root, code_receipt, config_path, baseline_freeze))
    receipt = read(code_receipt)
    require(isinstance(receipt, dict) and receipt.get('runtime/native_arm.py') == NATIVE_SHA,
            'fresh receipt native_arm.py pin differs')
    require(receipt.get('CANDIDATE.json') == CANDIDATE_SHA, 'fresh receipt CANDIDATE.json pin differs')
    for name, pin in validator['HELPERS'].items():
        require(receipt.get('runtime/support/' + name) == pin, 'fresh receipt runtime helper pin differs: ' + name)
    require(sha(baseline_freeze) == validator['FREEZE_SHA'], 'original baseline freeze pin differs')
    require(sha(HERE / 'CANDIDATE.json') == CANDIDATE_SHA, 'local CANDIDATE.json pin differs')
    baseline = {name.removeprefix('src/'): pin for name, pin in read(baseline_freeze).items()
                if name.startswith('src/')}
    candidate = read(HERE / 'CANDIDATE.json')
    require(candidate['baseline_freeze_sha256'] == validator['FREEZE_SHA']
            and candidate['configuration_sha256'] == validator['CONFIG_SHA']
            and candidate['corpus_sha256'] == validator['POOL_SHA']
            and candidate['production_files'] == 60 and candidate['cache_version'] == 8
            and candidate['semantic_version'] == 36, 'candidate declared lineage pins differ')
    sources = {'baseline': baseline,
               'candidate': {name.removeprefix('src/'): pin for name, pin in candidate['files_sha256'].items()}}
    require(len(sources['baseline']) == 58 and len(sources['candidate']) == 60,
            'declared source map inventory differs')

    result = validator['compare'](root, code_receipt_path=code_receipt, config_path=config_path)
    for cohort in validator['COHORTS']:
        for arm in validator['ARMS']:
            manifest = read(root / 'runs' / f'{cohort}-{arm}' / 'study.json')
            protected = manifest['protected_before']
            require(protected['source'] == sources[arm], f'{cohort}-{arm} protected source map differs')
            if arm == 'candidate':
                fixed, source = protected['fixed'], Path(manifest['source_root'])
                require(fixed.get(str(source / 'candidate.json')) == CANDIDATE_SHA
                        and fixed.get(str(source / 'source-freeze.json')) == CANDIDATE_FREEZE_SHA,
                        'candidate snapshot manifest/freeze pins differ')
    result['resumed_audit'] = {
        'native_arm_sha256': NATIVE_SHA,
        'baseline_freeze_sha256': sha(baseline_freeze),
        'candidate_manifest_sha256': CANDIDATE_SHA,
        'candidate_source_freeze_sha256': CANDIDATE_FREEZE_SHA,
        'configuration_sha256': sha(config_path),
        'historical_comparator_sha256': HISTORICAL_SHA,
        'derived_comparator_sha256': derived_sha,
        'resume_comparator_sha256': sha(Path(__file__)),
    }
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--code-receipt', type=Path, required=True)
    parser.add_argument('--config-path', type=Path, required=True)
    parser.add_argument('--baseline-freeze', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(compare(args.root, code_receipt=args.code_receipt, config_path=args.config_path,
                             baseline_freeze=args.baseline_freeze), ensure_ascii=False, indent=2, allow_nan=False))
