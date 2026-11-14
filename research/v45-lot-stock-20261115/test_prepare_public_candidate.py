"""Fictional public-input and profile boundaries; no inference or answer content."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys

import pytest


HERE = Path(__file__).resolve().parent


def load(monkeypatch):
    monkeypatch.syspath_prepend(str(HERE/'runs/native-v1/support'))
    spec = importlib.util.spec_from_file_location('public_candidate_preparer',HERE/'prepare_public_candidate.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def profile():
    return {'measures':['qty','revenue'],'stock_unreadable':False,'capabilities':{},'fields':['item']}


def test_available_recorded_lot_proof_allows_only_stock_pair_and_preserves_inputs(monkeypatch):
    module = load(monkeypatch)
    base = profile(); candidate = deepcopy(base)
    candidate['capabilities']['lot_stock'] = {'status':'available','scope':'recorded_lot_universe'}
    candidate['measures'] += ['stock','stock_big']
    old = deepcopy((base,candidate))
    proof = module.profile_proof(base,candidate)
    assert proof['certificate']['status'] == 'available'
    assert set(proof['new_measures'])-set(proof['old_measures']) == {'stock','stock_big'}
    assert (base,candidate) == old


def test_invalid_lot_proof_sets_unreadable_without_advertising_stock(monkeypatch):
    module = load(monkeypatch)
    base = profile(); candidate = deepcopy(base)
    candidate['capabilities']['lot_stock'] = {'status':'error','reason':'incomplete gross allocation'}
    candidate['stock_unreadable'] = True
    assert module.profile_proof(base,candidate)['new_measures'] == base['measures']


@pytest.mark.parametrize('kind',['cost_inference','unrelated_drift','readable_invalid','unreadable_source'])
def test_profile_drift_outside_original_lot_contract_is_rejected(monkeypatch,kind):
    module = load(monkeypatch)
    base = profile(); candidate = deepcopy(base)
    candidate['capabilities']['lot_stock'] = {'status':'available'}
    candidate['measures'] += ['stock','stock_big']
    if kind == 'cost_inference': candidate['measures'].append('stock_value')
    if kind == 'unrelated_drift': candidate['fields'].append('supplier')
    if kind == 'readable_invalid': candidate['capabilities']['lot_stock']['status'] = 'error'
    if kind == 'unreadable_source': base['stock_unreadable'] = candidate['stock_unreadable'] = True
    with pytest.raises(ValueError): module.profile_proof(base,candidate)


def test_absent_fallback_requires_identical_profile(monkeypatch):
    module = load(monkeypatch)
    base = profile()
    assert module.profile_proof(base,deepcopy(base)) is None
    candidate = deepcopy(base);candidate['measures'].append('stock')
    with pytest.raises(ValueError): module.profile_proof(base,candidate)


def inputs(tmp_path,module):
    split=tmp_path/'public1000/split';baseline=tmp_path/'baseline-prepared';source=tmp_path/'source'
    split.mkdir(parents=True);baseline.mkdir();(source/'src/plan').mkdir(parents=True)
    businesses=[f'fictional_{i:02}' for i in range(14)]
    questions=[dict(id=f'q{i}',business_id=businesses[i%14],question='Fictional input?',as_of_date='2041-01-01') for i in range(1000)]
    (split/'questions.jsonl').write_text(''.join(json.dumps(q)+'\n' for q in questions))
    (split/'calendar.csv').write_text('date\n2041-01-01\n');(split/'rulebook.md').write_text('Fictional rulebook')
    for i in range(94):
        p=split/f'data/{businesses[i%14]}/source_{i}.csv';p.parent.mkdir(exist_ok=True,parents=True);p.write_text('fictional')
    for business in businesses:
        for directory,suffix in [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]:
            p=baseline/directory/(business+suffix);p.parent.mkdir(exist_ok=True)
            p.write_text(json.dumps({'version':36}) if suffix=='.semantic.json' else 'fictional cache')
    (source/'src/plan/examples.jsonl').write_text(''.join(json.dumps({'business_id':f'other{i}'})+'\n' for i in range(238)))
    r=module.restore
    receipt={'returncode':0,'raw_files':97,'prepared_files':56,'question_count':1000,'business_count':14,
             'cache_version':8,'semantic_version':36,'split_sha256':module.tree_hashes(split),
             'baseline_prepared_sha256':module.tree_hashes(baseline),'raw_manifest_sha256':r.RAW_MANIFEST_SHA,
             'prepared_manifest_sha256':r.PREP_MANIFEST_SHA,'raw_archive':{'sha256':r.RAW_SHA},
             'prepared_archive':{'sha256':r.PREP_SHA},'reference_content_copied':False,'prior_predictions_copied':False}
    receipt['verified_not_extracted_metadata_sha256']=r.IGNORED_PREPARED_MEMBERS
    (tmp_path/'input-restore.json').write_text(json.dumps(receipt))
    return receipt


def test_restored_public_inputs_are_checked_without_reading_answers(tmp_path,monkeypatch):
    module=load(monkeypatch);inputs(tmp_path,module)
    receipt,businesses=module.validate_inputs(tmp_path)
    assert len(businesses)==14 and receipt['question_count']==1000


@pytest.mark.parametrize('kind',['raw_hash','cache_hash','receipt_pin','metadata_pin','answer_field','example_overlap','cache_version'])
def test_wrong_public_restoration_cannot_reach_preparation(tmp_path,monkeypatch,kind):
    module=load(monkeypatch);receipt=inputs(tmp_path,module)
    if kind=='raw_hash': (tmp_path/'public1000/split/rulebook.md').write_text('changed')
    if kind=='cache_hash': (tmp_path/'baseline-prepared/db/fictional_00.duckdb').write_text('changed')
    if kind=='receipt_pin': receipt['prepared_manifest_sha256']='0'*64
    if kind=='metadata_pin': receipt['verified_not_extracted_metadata_sha256']={'preparation.json':'0'*64}
    if kind=='cache_version': receipt['semantic_version']=37
    if kind=='example_overlap':
        p=tmp_path/'source/src/plan/examples.jsonl';rows=p.read_text().splitlines();rows[0]=json.dumps({'business_id':'fictional_00'});p.write_text('\n'.join(rows)+'\n')
    if kind=='answer_field':
        p=tmp_path/'public1000/split/questions.jsonl';rows=[json.loads(x) for x in p.read_text().splitlines()];rows[0]['answer']='forbidden';p.write_text(''.join(json.dumps(q)+'\n' for q in rows));receipt['split_sha256']=module.tree_hashes(p.parent)
    (tmp_path/'input-restore.json').write_text(json.dumps(receipt))
    with pytest.raises(ValueError):module.validate_inputs(tmp_path)


def test_fresh_fictional_preparation_runs_isolated_and_proves_all_database_tables(tmp_path,monkeypatch):
    import os
    import shutil
    import subprocess
    module=load(monkeypatch);receipt=inputs(tmp_path,module)
    frozen=Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
    python=Path('/home/pineapple/Desktop/projects/zaic26/.venv/bin/python')
    shutil.rmtree(tmp_path/'source');(tmp_path/'source').symlink_to(frozen,target_is_directory=True)
    split=tmp_path/'public1000/split';shutil.rmtree(split/'data');shutil.rmtree(tmp_path/'baseline-prepared')
    businesses=[f'fictional_{i:02}' for i in range(14)]
    (split/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2031-03-20,4,1,1,2031,false,\n')
    rows={'sales.csv':'order_id,ordered_at,item_id,item_name,qty,unit,amount,status_raw\nS,2031-03-20,A,Amber,3,piece,30,completed\n',
          'catalog.csv':'item_id,item_name,base_unit,big_unit,factor\nA,Amber,piece,pack,4\n'}
    for business in businesses:
        folder=split/'data'/business;folder.mkdir(parents=True)
        readme='# Fictional public source\n'
        for name,text in rows.items():
            (folder/name).write_text(text)
            readme+='## Cột trong `'+name+'`\n'+''.join('- **'+c+'**: '+c+'\n' for c in text.splitlines()[0].split(','))
        readme+='## Quy ước\n- Dữ liệu có đến hết 31/03/2031.\n';(folder/'README.md').write_text(readme)
    for i in range(52):(split/'data'/businesses[i%14]/f'ignored_{i}.txt').write_text('Fictional ignored source')
    result=subprocess.run([str(python),'-I','-B','-c',module.PREPARE,str(frozen),str(split),
        str(tmp_path/'baseline-prepared'),json.dumps(businesses),'36'],cwd=tmp_path,
        env={k:v for k,v in os.environ.items() if k in {'PATH','HOME','LANG','LD_LIBRARY_PATH'}},capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    receipt['split_sha256']=module.tree_hashes(split)
    receipt['baseline_prepared_sha256']=module.tree_hashes(tmp_path/'baseline-prepared')
    (tmp_path/'input-restore.json').write_text(json.dumps(receipt))
    shutil.copyfile(HERE/'lot_stock.py',tmp_path/'lot_stock.py')
    coverage=module.prepare_public_candidate(tmp_path,python)
    assert coverage==[{'business_id':b,'certificate_status':'absent','added_measures':[]} for b in businesses]
    parity=json.loads((tmp_path/'preparation-parity.json').read_text())
    assert len(parity['normalized_tables'])==28 and parity['profile_changes']=={}
    preparation=json.loads((tmp_path/'candidate-prepare.json').read_text())
    assert preparation['protected_before']==preparation['protected_after']
    assert preparation['llm_calls']==0 and preparation['semantic_version']==37
    assert preparation['source']==module.tree_hashes(tmp_path/'candidate-source/src')
    assert preparation['split']==receipt['split_sha256']
    assert json.loads((tmp_path/'public-source-coverage.json').read_text())=={'businesses':coverage}
