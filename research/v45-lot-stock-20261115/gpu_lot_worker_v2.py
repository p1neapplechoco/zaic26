"""Prepare and compare frozen V45 and a lot-stock argument-contract derivative on one owned GPU."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'support'))
from gpu_worker import initialize, save, sha


def table_hashes(path):
    import duckdb
    result = {}
    con = duckdb.connect(str(path), read_only=True)
    try:
        for (name,) in con.execute('SHOW TABLES').fetchall():
            quoted = '"' + name.replace('"', '""') + '"'
            schema = con.execute('DESCRIBE SELECT * FROM ' + quoted).fetchall()
            h, n = hashlib.sha256(), 0
            cursor = con.execute('SELECT * FROM ' + quoted + ' ORDER BY ALL')
            while rows := cursor.fetchmany(4096):
                for row in rows:
                    h.update((json.dumps(row, ensure_ascii=False, default=str, allow_nan=False) + '\n').encode())
                    n += 1
            result[name] = {'schema': schema, 'rows': n, 'sha256': h.hexdigest()}
    finally:
        con.close()
    return result


def preparation_parity():
    receipt = json.loads((ROOT / 'input-restore.json').read_text())
    before, after = ROOT / 'baseline-prepared', ROOT / 'candidate-prepared'
    for name, expected in receipt['baseline_prepared_sha256'].items():
        assert sha(before / name) == expected, name
    proof = {'normalized_tables': {}, 'profile_changes': {}}
    businesses = sorted({json.loads(line)['business_id'] for line in
        (ROOT / 'train100/split/questions.jsonl').read_text().splitlines()})
    for business in businesses:
        for rel in ['db/' + business + '.duckdb', 'sem/' + business + '.sem.duckdb']:
            a, b = table_hashes(before / rel), table_hashes(after / rel)
            assert a == b, 'normalized table drift: ' + rel
            proof['normalized_tables'][rel] = a
        a = json.loads((before / 'sem' / (business + '.semantic.json')).read_text())['profile']
        b = json.loads((after / 'sem' / (business + '.semantic.json')).read_text())['profile']
        certificate = b.get('capabilities', {}).pop('lot_stock', None)
        if certificate is None:
            assert a == b, 'unrelated profile drift: ' + business
            continue
        base_measures, new_measures = a.pop('measures'), b.pop('measures')
        base_bad, new_bad = a.pop('stock_unreadable'), b.pop('stock_unreadable')
        if certificate['status'] == 'available' and not base_bad:
            assert set(new_measures) == set(base_measures) | {'stock', 'stock_big'} and new_bad == base_bad
        elif certificate['status'] == 'error':
            assert new_measures == base_measures and new_bad is True
        else:
            assert new_measures == base_measures and new_bad == base_bad
        assert a == b, 'profile drift beyond recorded stock: ' + business
        proof['profile_changes'][business] = {'certificate': certificate, 'old_measures': base_measures,
            'new_measures': new_measures, 'old_stock_unreadable': base_bad, 'new_stock_unreadable': new_bad}
    save(ROOT, 'preparation-parity.json', proof)


def main():
    for name, expected in json.loads((ROOT / 'code-inputs.json').read_text()).items():
        assert sha(ROOT / name) == expected, name
    initialize(ROOT)
    from build_candidate import build_candidate
    build_candidate(ROOT / 'candidate-source', parent=ROOT / 'source', helper=ROOT / 'lot_stock.py')
    from stock_arg_contract import apply_stock_arg_contract
    save(ROOT, 'stock-argument-contract.json', apply_stock_arg_contract(ROOT / 'candidate-source'))
    save(ROOT, 'state.json', {'phase': 'preparing_candidate', 'questions_per_arm': 100})
    with (ROOT / 'candidate-prepare.log').open('a') as log:
        subprocess.run([str(ROOT / 'env/bin/python'), '-u', str(ROOT / 'run_arm.py'),
            '--arm', 'candidate', '--prepare-only'], stdout=log, stderr=subprocess.STDOUT, check=True)
    preparation_parity()
    save(ROOT, 'state.json', {'phase': 'loading_model', 'questions_per_arm': 100})
    source, weights = ROOT / 'source', ROOT / 'models/gemma'
    spec = importlib.util.spec_from_file_location('frozen_lot_model_owner', source / 'docker/predict.py')
    owner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(owner)
    with owner.model_resources(ROOT / 'model-logs') as (client, seconds):
        owned = []
        for directory in Path('/proc').iterdir():
            if not directory.name.isdigit():
                continue
            try:
                argv = (directory / 'cmdline').read_bytes().decode().strip('\0').split('\0')
                parent = next(s.split()[1] for s in (directory / 'status').read_text().splitlines() if s.startswith('PPid:'))
                if parent == str(os.getpid()) and 'vllm.entrypoints.cli.main' in argv and str(weights) in argv:
                    owned.append({'pid': int(directory.name), 'start_ticks': (directory / 'stat').read_text().split()[21], 'argv': argv})
            except (FileNotFoundError, ProcessLookupError):
                continue
        assert len(owned) == 1, owned
        save(ROOT, 'model-launch.json', {**owned[0], 'expected_model_root': str(weights),
            'served': client.check_model(str(weights)), 'load_seconds': seconds,
            'assets_ready_sha256': sha(ROOT / 'assets-ready.json'),
            'model_owner_sha256': sha(source / 'docker/predict.py')})
        save(ROOT, 'state.json', {'phase': 'paired_inference', 'questions_per_arm': 100})
        children, logs = {}, []
        try:
            for arm in ['baseline', 'candidate']:
                log = (ROOT / (arm + '-inference.log')).open('a')
                logs.append(log)
                children[arm] = subprocess.Popen([str(ROOT / 'env/bin/python'), '-u', str(ROOT / 'run_arm.py'),
                    '--arm', arm], stdout=log, stderr=subprocess.STDOUT)
            results = {arm: {'pid': child.pid, 'returncode': child.wait()} for arm, child in children.items()}
            save(ROOT, 'arm-exits.json', results)
            assert all(row['returncode'] == 0 for row in results.values()), results
        finally:
            for child in children.values():
                if child.poll() is None:
                    child.terminate()
                    child.wait()
            for log in logs:
                log.close()
        client.check_model(str(weights))
    save(ROOT, 'state.json', {'phase': 'COMPLETE', 'questions_per_arm': 100, 'model_service_cleaned_up': True})


if __name__ == '__main__':
    began = time.monotonic()
    try:
        main()
    except BaseException as error:
        save(ROOT, 'state.json', {'phase': 'FAILED', 'error_type': type(error).__name__, 'error': str(error)})
        raise
    finally:
        save(ROOT, 'worker-finish.json', {'wall_s': time.monotonic() - began})
