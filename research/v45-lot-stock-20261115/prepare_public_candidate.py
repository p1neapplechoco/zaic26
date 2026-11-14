"""Prepare public source coverage with no model calls or answer references."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys

from gpu_lot_worker import table_hashes
from run_study import tree_hashes, write_json
import restore_public_inputs as restore
from build_candidate import build_candidate
from stock_arg_contract import apply_stock_arg_contract

V2_FREEZE = '50a8df66ea5931ca21f6709aed5a0c6f82461fe78495bba451a67884b16a21fe'


def validate_inputs(root):
    root = Path(root)
    receipt = json.loads((root/'input-restore.json').read_text())
    require = restore.require
    require(all(receipt.get(k) == v for k,v in {'returncode':0,'raw_files':97,'prepared_files':56,
        'question_count':1000,'business_count':14,'cache_version':8,'semantic_version':36,
        'reference_content_copied':False,'prior_predictions_copied':False}.items()), 'public restoration provenance differs')
    require(receipt['raw_manifest_sha256'] == restore.RAW_MANIFEST_SHA
        and receipt['prepared_manifest_sha256'] == restore.PREP_MANIFEST_SHA
        and receipt['raw_archive']['sha256'] == restore.RAW_SHA
        and receipt['prepared_archive']['sha256'] == restore.PREP_SHA
        and receipt['verified_not_extracted_metadata_sha256'] == restore.IGNORED_PREPARED_MEMBERS,
        'public restoration pins differ')
    require(tree_hashes(root/'public1000/split') == receipt['split_sha256']
        and len(receipt['split_sha256']) == 97, 'public raw input hashes differ')
    require(tree_hashes(root/'baseline-prepared') == receipt['baseline_prepared_sha256']
        and len(receipt['baseline_prepared_sha256']) == 56, 'baseline cache hashes differ')
    businesses = restore.validate_questions(root/'public1000/split',
        {'prepared/'+n:h for n,h in receipt['baseline_prepared_sha256'].items()}, root/'source')
    require(all(json.loads((root/'baseline-prepared/sem'/f'{b}.semantic.json').read_text())['version'] == 36
                for b in businesses), 'baseline semantic version differs')
    return receipt, sorted(businesses)


def profile_proof(base, candidate):
    a,b = deepcopy(base),deepcopy(candidate)
    certificate = b.get('capabilities',{}).pop('lot_stock',None)
    if certificate is None:
        restore.require(a == b, 'unrelated profile drift')
        return None
    old,new = a.pop('measures'),b.pop('measures')
    old_bad,new_bad = a.pop('stock_unreadable'),b.pop('stock_unreadable')
    if certificate['status'] == 'available' and not old_bad:
        valid = set(new) == set(old) | {'stock','stock_big'} and new_bad == old_bad
    elif certificate['status'] == 'error':
        valid = new == old and new_bad is True
    else:
        valid = new == old and new_bad == old_bad
    restore.require(valid and a == b, 'profile drift beyond recorded lot stock')
    return {'certificate':certificate,'old_measures':old,'new_measures':new,
            'old_stock_unreadable':old_bad,'new_stock_unreadable':new_bad}


PREPARE = r'''
import json
from pathlib import Path
import sys
source,split,prepared = map(Path,sys.argv[1:4])
sys.path.insert(0,str(source))
from src.agent.data_layer import CACHE_VERSION
from src.plan.semantic import SEM_VERSION
from src.plan.submit import prepare
assert (CACHE_VERSION,SEM_VERSION) == (8,int(sys.argv[5]))
dbs,failed = prepare(split,json.loads(sys.argv[4]),prepared,llm=None)
assert not failed and set(dbs) == set(json.loads(sys.argv[4])), failed
assert all(Path(m.__file__).resolve().is_relative_to(source.resolve()) for n,m in sys.modules.items()
    if (n == 'src' or n.startswith('src.')) and getattr(m,'__file__',None))
print(json.dumps({'status':'COMPLETE','cache_version':CACHE_VERSION,'semantic_version':SEM_VERSION,'llm_calls':0}))
'''


def prepare_public_candidate(root, python=None):
    root = Path(root).resolve()
    receipt,businesses = validate_inputs(root)
    source,prepared = root/'candidate-source',root/'candidate-prepared'
    for path in (source,prepared,root/'candidate-prepare.json',root/'preparation-parity.json',root/'public-source-coverage.json'):
        restore.require(not path.exists() and not path.is_symlink(), 'public candidate preparation must be fresh')
    protected = lambda: {'receipt':restore.sha(root/'input-restore.json'),
        'source':tree_hashes(root/'source'),'split':tree_hashes(root/'public1000/split'),
        'baseline_prepared':tree_hashes(root/'baseline-prepared')}
    before = protected()
    build_candidate(source,parent=root/'source',helper=root/'lot_stock.py')
    report = apply_stock_arg_contract(source)
    restore.require(report['source_freeze_sha256'] == V2_FREEZE, 'public candidate source differs from V2')
    source_before = tree_hashes(source)
    env = {k:v for k,v in os.environ.items() if k in {'PATH','HOME','LANG','LC_ALL','LD_LIBRARY_PATH','TMPDIR','TZ'}}
    with (root/'candidate-prepare.log').open('x') as log:
        subprocess.run([str(python or root/'env/bin/python'),'-I','-B','-c',PREPARE,str(source),
            str(root/'public1000/split'),str(prepared),json.dumps(businesses),'37'],cwd=root,
            env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    proof = {'normalized_tables':{},'profile_changes':{}}
    coverage = []
    for business in businesses:
        for relative in (f'db/{business}.duckdb',f'sem/{business}.sem.duckdb'):
            a,b = table_hashes(root/'baseline-prepared'/relative),table_hashes(prepared/relative)
            restore.require(a == b, 'normalized table drift: '+relative)
            proof['normalized_tables'][relative] = a
        a,b = [json.loads((p/'sem'/f'{business}.semantic.json').read_text())['profile']
               for p in (root/'baseline-prepared',prepared)]
        change = profile_proof(a,b)
        if change is not None: proof['profile_changes'][business] = change
        coverage.append({'business_id':business,'certificate_status':
            change['certificate']['status'] if change else 'absent',
            'added_measures':sorted(set(b['measures'])-set(a['measures']))})
    restore.require(protected() == before and tree_hashes(source) == source_before, 'protected source/input drift')
    write_json(root/'candidate-prepare.json',{'status':'COMPLETE','cache_version':8,'semantic_version':37,'llm_calls':0,
        'source_freeze_sha256':V2_FREEZE,'protected_before':before,'protected_after':protected(),
        'source':tree_hashes(source/'src'),'split':receipt['split_sha256'],
        'candidate_source':source_before,'prepared':tree_hashes(prepared,exclude_locks=True)})
    write_json(root/'preparation-parity.json',proof)
    write_json(root/'public-source-coverage.json',{'businesses':coverage})
    return coverage


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--python',type=Path)
    args = parser.parse_args()
    print(json.dumps({'businesses':prepare_public_candidate(args.root,args.python)},indent=2))
