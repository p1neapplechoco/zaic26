"""Fictional source certification and answer-free retrieval export guards."""
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

HERE = Path(__file__).resolve().parent


def builder():
    path = HERE / 'build_teachers.py'
    assert path.exists(), 'the source-certified stock teacher builder is not implemented'
    spec = importlib.util.spec_from_file_location('stock_teacher_builder_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_independent_raw_row_oracle_has_reviewed_integer_results():
    module = builder()
    assert [module.reference(w, w['plan'])[0] for w in module.worlds()] == [
        {'type':'number','answer':39}, {'type':'list','answer':[2,15]},
        {'type':'list','answer':[3,0]}, {'type':'list','answer':[5,2]}]


@pytest.fixture(scope='module')
def certified(tmp_path_factory):
    module = builder()
    output = tmp_path_factory.mktemp('stock-teachers') / 'certified'
    module.build(output)
    return module, output


def test_four_rows_preserve_original_pool_bytes_and_have_no_answer_fields(certified):
    module, output = certified
    base = module.BASE.read_bytes()
    combined = (output / 'examples.jsonl').read_bytes()
    assert combined.startswith(base) and len(combined.splitlines()) == 242
    added = [json.loads(line) for line in combined[len(base):].splitlines()]
    assert len(added) == 4 and all(set(row) == {'business_id','question','as_of_date','plan'} for row in added)
    assert [row['plan']['measure'] for row in added] == ['stock','stock_big','stock_big','stock_big']
    assert all(row['business_id'].startswith('fictional_stock_') and 'items' not in row['plan'] for row in added)
    manifest = module.read(output / 'manifest.json')
    assert manifest['base_bytes_unchanged'] and manifest['n_examples'] == 2
    assert manifest['model_calls'] == manifest['training_runs'] == 0
    assert all(module.sha(output / name) == pin for name,pin in manifest['files_sha256'].items())


def test_native_certificate_covers_mutants_boundaries_and_source_perturbations(certified):
    module, output = certified
    receipt = module.read(output / 'certification.json')
    assert receipt['native_process_exit'] == 0 and receipt['certified_count'] == 4
    assert receipt['source_freeze_sha256'] == module.V2_SHA and receipt['source_file_count'] == 59
    assert all(case['capability_status'] == 'available' and case['reference_matches'] for case in receipt['cases'])
    assert all(len(case['mutants']) == 2 and all(m['executable'] and m['differs'] for m in case['mutants']) for case in receipt['cases'])
    for case in receipt['cases']:
        expected={'receipt_plus_one':'changed','cancelled_and_expiry':'same','reverse_rows':'same'}
        if case['id']=='fictional_stock_cutoff_2047': expected['future_movements']='same'
        assert {p['variant']:p['relation'] for p in case['perturbations']} == expected
    assert sum(c['nested_list_rejected'] for c in receipt['cases']) == 3


def test_partial_returns_expiry_and_historical_cutoff_have_separate_raw_witnesses(certified):
    module, output = certified
    receipt = module.read(output / 'certification.json')
    assert all(c['receipt_lot_witnesses'] and c['allocation_witnesses'] for c in receipt['cases'])
    assert all(c['reference_sha256'] == c['execution_sha256'] for c in receipt['cases'])
    assert all(c['request_sha256'] and c['profile_sha256'] and c['source_bundle_sha256'] for c in receipt['cases'])


@pytest.mark.parametrize('name', ['examples.jsonl','split/data/fictional_stock_base_2037/Lots.csv','certification.json'])
def test_changed_pool_raw_source_or_certificate_is_rejected_before_use(certified, tmp_path, name):
    module, original = certified
    output=tmp_path/'copy'
    shutil.copytree(original,output)
    target=output/name
    target.write_bytes(target.read_bytes()+b'\n')
    with pytest.raises(AssertionError,match='closure'):
        module.verify(output,module.BASE)


def test_nested_output_is_not_the_authored_flat_stock_request():
    module=builder()
    world=module.worlds()[1]
    assert module.request_matches(world,world['plan'])
    assert not module.request_matches(world,{'type':'list','items':[world['plan']]})


def test_remote_verifier_needs_no_original_absolute_paths(certified, monkeypatch):
    module, output=certified
    monkeypatch.setattr(module,'BASE',Path('/unavailable/original-examples.jsonl'))
    monkeypatch.setattr(module,'POLICY',Path('/unavailable/rulebook.md'))
    assert module.verify(output)['row_count']==242
