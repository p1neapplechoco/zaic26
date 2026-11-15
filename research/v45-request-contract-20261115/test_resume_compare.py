"""Fictional resumed audits must bind fresh runtime and immutable source maps."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
NATIVE_SHA = 'be75f5ee7467b301a25ac90069bd3de995af48230b31efa5a696870abe724d9c'
OLD_NATIVE_SHA = '261665dd4f9e63705b56f62d5ebd15d0b9226ccd8bba4c18cb0331bd241822ff'


def module_at(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


historical = module_at(HERE / 'test_compare_coverage.py', 'historical_coverage_tests')
coverage = historical.coverage


def implementation(path=HERE / 'resume_compare.py'):
    assert path.is_file(), 'resumed coverage comparator is not implemented'
    return module_at(path, 'fictional_resumed_coverage_comparison')


@pytest.fixture
def resumed(coverage, tmp_path):
    freeze_path = tmp_path / 'original-freeze.json'
    freeze_path.write_bytes((HERE.parent / 'v45-goal/source-freeze.json').read_bytes())
    baseline = {n.removeprefix('src/'): pin for n, pin in json.loads(freeze_path.read_text()).items()
                if n.startswith('src/')}
    candidate = json.loads((HERE / 'CANDIDATE.json').read_text())
    config_path = tmp_path / 'original-config.json'
    config_path.write_bytes((HERE.parent / 'v45-goal/candidate-config.json').read_bytes())
    receipt = json.loads((HERE / 'NATIVE_COVERAGE_CODE.json').read_text())
    receipt['runtime/native_arm.py'] = NATIVE_SHA
    code_receipt = tmp_path / 'fresh-code-receipt.json'
    historical.write(code_receipt, receipt)
    for cohort in ('train100', 'public1000'):
        for arm in ('baseline', 'candidate'):
            def bind(manifest, rows):
                protected = manifest['protected_before']
                protected['source'] = (deepcopy(baseline) if arm == 'baseline' else
                    {n.removeprefix('src/'): pin for n, pin in candidate['files_sha256'].items()})
                protected['fixed']['/runtime/native_arm.py'] = NATIVE_SHA
                if arm == 'candidate':
                    protected['fixed'][manifest['source_root'] + '/candidate.json'] = historical.sha(HERE / 'CANDIDATE.json')
                    protected['fixed'][manifest['source_root'] + '/source-freeze.json'] = 'c4079899d1007386fd444b3db775cda85722b6df01888261a0d712f4a734bffe'
                manifest['protected_after'] = deepcopy(protected)
            historical.mutate(coverage, bind, arm=arm, cohort=cohort)
    return dict(root=coverage, code_receipt=code_receipt, config_path=config_path, baseline_freeze=freeze_path)


def reseal(resumed, change, arm):
    for cohort in ('train100', 'public1000'):
        def apply(manifest, rows):
            change(manifest, rows)
            manifest['protected_after'] = deepcopy(manifest['protected_before'])
        historical.mutate(resumed['root'], apply, arm=arm, cohort=cohort)


def test_fresh_native_pin_and_exact_source_maps_pass(resumed):
    result = implementation().compare(**resumed)
    assert result['status'] == 'PASS_SOURCE_ONLY_PAIRED_COVERAGE'
    assert result['consumed_exposure_count'] == 0
    assert result['cohorts']['train100']['unchanged_without_new_proof'] == 100
    assert result['cohorts']['public1000']['question_count'] == 1000
    assert result['coverage_code_pins_sha256'] == historical.sha(resumed['code_receipt'])
    assert result['resumed_audit']['native_arm_sha256'] == NATIVE_SHA
    assert 'quality' not in result


@pytest.mark.parametrize('target', ['receipt', 'runtime', 'both'])
def test_historical_runtime_cannot_pass_fresh_audit(resumed, target):
    if target in {'receipt', 'both'}:
        receipt = json.loads(resumed['code_receipt'].read_text())
        receipt['runtime/native_arm.py'] = OLD_NATIVE_SHA
        historical.write(resumed['code_receipt'], receipt)
    if target in {'runtime', 'both'}:
        for arm in ('baseline', 'candidate'):
            reseal(resumed, lambda m, rs: m['protected_before']['fixed'].__setitem__('/runtime/native_arm.py', OLD_NATIVE_SHA), arm)
    with pytest.raises(ValueError, match='native_arm|runtime'):
        implementation().compare(**resumed)


@pytest.mark.parametrize('arm', ['baseline', 'candidate'])
@pytest.mark.parametrize('mutation', ['hash', 'filename'])
def test_resealed_same_count_source_map_mutations_are_rejected(resumed, arm, mutation):
    def change(manifest, rows):
        source = manifest['protected_before']['source']
        if mutation == 'hash':
            source['plan/intent.py'] = 'f' * 64
        else:
            source['plan/unrelated.py'] = source.pop('plan/intent.py')
    reseal(resumed, change, arm)
    with pytest.raises(ValueError, match='source map'):
        implementation().compare(**resumed)


@pytest.mark.parametrize('name', ['candidate.json', 'source-freeze.json'])
def test_candidate_snapshot_must_bind_declared_manifest_and_freeze(resumed, name):
    reseal(resumed, lambda m, rs: m['protected_before']['fixed'].__setitem__(m['source_root'] + '/' + name, 'e' * 64), 'candidate')
    with pytest.raises(ValueError, match='candidate'):
        implementation().compare(**resumed)


def test_receipt_cannot_select_another_candidate_manifest(resumed):
    receipt = json.loads(resumed['code_receipt'].read_text())
    receipt['CANDIDATE.json'] = 'e' * 64
    historical.write(resumed['code_receipt'], receipt)
    with pytest.raises(ValueError, match='CANDIDATE'):
        implementation().compare(**resumed)


@pytest.mark.parametrize('name', ['baseline_freeze', 'config_path'])
def test_explicit_original_input_paths_are_hash_verified(resumed, name):
    resumed[name].write_text(resumed[name].read_text() + '\n')
    with pytest.raises(ValueError, match='freeze|configuration'):
        implementation().compare(**resumed)


@pytest.mark.parametrize('target', ['worker', 'arm', 'cohort', 'prompt', 'schema'])
def test_original_terminal_closure_and_pairing_checks_remain_mandatory(resumed, target):
    root = resumed['root']
    if target == 'worker':
        historical.write(root / 'worker-exit.json', {'returncode': 1, 'pid': 123})
    elif target == 'arm':
        exits = json.loads((root / 'arm-exits.json').read_text())
        exits.pop('public1000-baseline')
        historical.write(root / 'arm-exits.json', exits)
    else:
        def change(manifest, rows):
            if target == 'cohort':
                rows.pop()
            elif target == 'prompt':
                rows[0]['request']['messages'][0]['content'] = 'Unproved changed prompt'
            else:
                historical.add_proof(rows[0])
                rows[0]['request']['kwargs']['response_format']['json_schema']['schema']['type'] = 'array'
        historical.mutate(root, change)
    with pytest.raises(ValueError):
        implementation().compare(**resumed)


def test_original_actual_exposure_counting_is_preserved(resumed):
    def change(manifest, rows):
        historical.add_proof(rows[0])
        rows[0]['request']['messages'][0]['content'] += ' Period total proved.'
        historical.add_proof(rows[1])
    historical.mutate(resumed['root'], change)
    result = implementation().compare(**resumed)
    assert result['consumed_exposure_count'] == 1
    assert result['cohorts']['train100']['consumed_exposure_ids'] == ['fictional_train100_0']
    assert result['cohorts']['train100']['unconsumed_proof_ids'] == ['fictional_train100_1']


def test_changed_historical_validator_is_rejected_before_derivation(resumed, tmp_path):
    isolated = tmp_path / 'isolated'
    isolated.mkdir()
    for name in ('resume_compare.py', 'compare_coverage.py', 'CANDIDATE.json'):
        (isolated / name).write_bytes((HERE / name).read_bytes())
    source = isolated / 'compare_coverage.py'
    source.write_text(source.read_text().replace("closed['returncode'] == 0", "closed['returncode'] == 1"))
    with pytest.raises(ValueError, match='historical comparator'):
        implementation(isolated / 'resume_compare.py').compare(**resumed)


def test_cli_requires_explicit_receipt_config_and_baseline_freeze(resumed):
    command = [sys.executable, str(HERE / 'resume_compare.py'), str(resumed['root'])]
    missing = subprocess.run(command, capture_output=True, text=True)
    assert missing.returncode == 2
    for flag in ('code-receipt', 'config-path', 'baseline-freeze'):
        assert '--' + flag in missing.stderr
    for name in ('code_receipt', 'config_path', 'baseline_freeze'):
        command.extend(['--' + name.replace('_', '-'), str(resumed[name])])
    complete = subprocess.run(command, capture_output=True, text=True)
    assert complete.returncode == 0, complete.stderr
    assert json.loads(complete.stdout)['status'] == 'PASS_SOURCE_ONLY_PAIRED_COVERAGE'
    assert 'Fictional revenue?' not in complete.stdout
