"""Source-only fixtures for the stock pair's typed argument contract."""
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from stock_arg_contract import apply_stock_arg_contract


HERE = Path(__file__).resolve().parent
PYTHON = Path('/home/pineapple/Desktop/projects/zaic26/.venv/bin/python')
V1_SHA = '04f43c2f3dad467c4fc31d1fdeba0d57fbf25128e3c0a5d75a823ff61754f4b5'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope='module')
def original(tmp_path_factory):
    spec = importlib.util.spec_from_file_location('original_lot_builder', HERE/'build_candidate.py')
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    path = tmp_path_factory.mktemp('stock-args-v1')/'source'
    builder.build_candidate(path)
    assert sha(path/'source-freeze.json') == V1_SHA
    return path


@pytest.fixture(scope='module')
def patched(original, tmp_path_factory):
    path = tmp_path_factory.mktemp('stock-args-v2')/'source'
    shutil.copytree(original, path)
    report = apply_stock_arg_contract(path)
    return path, report


CHECK_PLANS = r'''
import copy
import json
from pathlib import Path
from jsonschema import Draft202012Validator
from src.plan import schema, json_schema

plans = json.loads(__import__('sys').argv[1])
out = []
for plan in plans:
    original = copy.deepcopy(plan)
    try:
        schema.validate(plan)
        runtime = True
    except schema.PlanError:
        runtime = False
    record = {'runtime': runtime, 'unchanged':plan == original, 'surfaces':[]}
    for extended in (False, True):
        try:
            json_schema.validate_surface(plan, extended_tools=extended)
            surface = True
        except schema.PlanError:
            surface = False
        record['surfaces'].append({'surface':surface, 'schemas':[
            Draft202012Validator(builder({'stock_big','revenue','qty'}, set(), extended_tools=extended)).is_valid(plan)
            for builder in (json_schema.build_plan_json_schema,json_schema.build_decoder_json_schema)]})
    out.append(record)
print(json.dumps(out))
'''


def check_plans(source, plans):
    result = subprocess.run([str(PYTHON),'-c',CHECK_PLANS,json.dumps(plans)],cwd=source,
        env={**os.environ,'PYTHONPATH':str(source),'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_only_argument_maps_change_and_derivation_retains_original_lot_proof(original, patched):
    source, report = patched
    before = json.loads((original/'source-freeze.json').read_text())
    after = json.loads((source/'source-freeze.json').read_text())
    assert set(before) == set(after) and len(after) == 59
    assert {k for k in after if after[k] != before[k]} == {'src/plan/schema.py','src/plan/json_schema.py'}
    assert report['source_freeze_sha256'] == sha(source/'source-freeze.json')
    derivation = json.loads((source/'DERIVATION.json').read_text())
    assert set(derivation['changes']) == {'src/plan/semantic.py','src/plan/compiler.py','src/plan/lot_stock.py','src/plan/schema.py','src/plan/json_schema.py'}
    assert derivation['semantic_version'] == 37
    assert derivation['source_files'] == after
    assert derivation['stock_argument_contract']['parent_candidate_source_freeze_sha256'] == V1_SHA
    assert sha(source/'research/v45-goal/candidate-config.json') == sha(original/'research/v45-goal/candidate-config.json')
    assert sha(source/'src/plan/examples.jsonl') == sha(original/'src/plan/examples.jsonl')
    assert all(sha(source/name) == digest for name,digest in after.items())


def test_pair_arguments_are_rejected_in_runtime_core_and_extended_decoders(original, patched):
    source, _ = patched
    plans = [dict(type='list',measure='stock_big',args=args) for args in
             ({'per_day':True},{'per_day':False},{'sold_before':True},{'sold_before':False},
              {'unit':'pack','per_day':True,'sold_before':True})]
    assert all(result['runtime'] and all(s['surface'] and all(s['schemas']) for s in result['surfaces'])
               for result in check_plans(original, plans))
    for result in check_plans(source, plans):
        assert result == {'runtime':False,'unchanged':True,'surfaces':[
            {'surface':False,'schemas':[False,False]}, {'surface':False,'schemas':[False,False]}]}


def test_pair_unit_and_default_larger_unit_remain_accepted(patched):
    source, _ = patched
    plans = [dict(type='list',measure='stock_big',args=args) for args in ({},{'unit':'pack'})]
    plans.append({'type':'list','measure':'stock_big'})
    for result in check_plans(source, plans):
        assert result == {'runtime':True,'unchanged':True,'surfaces':[
            {'surface':True,'schemas':[True,True]}, {'surface':True,'schemas':[True,True]}]}


def test_flow_daily_scaling_and_quantity_sold_population_remain_accepted(original, patched):
    source, _ = patched
    period = {'kind':'month','month':'2031-03'}
    plans = [dict(type='number',measure=m,args={'per_day':True},period=period) for m in ('revenue','qty')]
    plans.append(dict(type='table',measure='qty',by='item',args={'sold_before':True},period=period))
    expected = check_plans(original, plans)
    assert check_plans(source, plans) == expected
    assert all(result['runtime'] and all(s['surface'] and all(s['schemas']) for s in result['surfaces']) for result in expected)


SOURCE_PLANS = r'''
import json
from pathlib import Path
from src.plan import schema, json_schema
plans = [json.loads(line)['plan'] for line in Path('src/plan/examples.jsonl').read_text().splitlines() if line.strip()]
results = []
for plan in plans:
    record = []
    try:
        schema.validate(plan)
        record.append(True)
    except schema.PlanError:
        record.append(False)
    for extended in (False, True):
        try:
            json_schema.validate_surface(plan,extended_tools=extended)
            record.append(True)
        except schema.PlanError:
            record.append(False)
    results.append(record)
print(json.dumps(results))
'''


def test_all_frozen_example_source_plans_keep_their_validation_result(original, patched):
    results = []
    for source in (original,patched[0]):
        result = subprocess.run([str(PYTHON),'-c',SOURCE_PLANS],cwd=source,
            env={**os.environ,'PYTHONPATH':str(source),'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,text=True)
        assert result.returncode == 0, result.stderr
        results.append(json.loads(result.stdout))
    assert len(results[0]) == 238
    assert results[0] == results[1]


@pytest.mark.parametrize('tamper',['source','manifest','configuration'])
def test_wrong_v1_inputs_fail_before_any_patch(original, tmp_path, tamper):
    source = tmp_path/'source'
    shutil.copytree(original,source)
    target = source/({'source':'src/plan/lot_stock.py','manifest':'source-freeze.json',
                      'configuration':'research/v45-goal/candidate-config.json'}[tamper])
    target.write_bytes(target.read_bytes()+b'\n')
    tracked = {name:sha(source/name) for name in ('src/plan/schema.py','src/plan/json_schema.py','source-freeze.json','DERIVATION.json')}
    with pytest.raises(ValueError):
        apply_stock_arg_contract(source)
    assert {name:sha(source/name) for name in tracked} == tracked


def test_patched_capsule_cannot_be_silently_rebased(patched):
    source, _ = patched
    before = sha(source/'source-freeze.json')
    with pytest.raises(ValueError):
        apply_stock_arg_contract(source)
    assert sha(source/'source-freeze.json') == before
