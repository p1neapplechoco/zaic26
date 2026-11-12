"""Run the unchanged offline pytest selection in one frozen native capsule."""
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / 'GATE_INPUTS.json').read_bytes())
WORK = HERE / 'candidate'
OUT = HERE / 'out'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(name, value):
    with (OUT / name).open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')


def snapshot():
    entries = list(WORK.rglob('*'))
    assert not any(p.is_symlink() for p in entries)
    return {p.relative_to(WORK).as_posix(): sha(p) for p in entries
            if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}


def process(pid):
    fields = Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()
    return {'pid': pid, 'pgid': int(fields[2]), 'proc_start_ticks': int(fields[19])}


def utc():
    return datetime.now(timezone.utc).isoformat()


def case_id(case):
    return (case.get('classname', ''), case.get('name', ''))


def main():
    assert not OUT.exists() and sys.prefix == '/marimo/zaic26-evaluation-venv'
    assert SPEC['original_tests_and_support_unchanged'] is True
    assert version('duckdb') == '1.5.4' and version('pytest') == '9.2.0'
    assert sha(HERE / 'SOURCE_FREEZE.json') == SPEC['source_freeze_sha256']
    assert snapshot() == SPEC['capsule_files']
    assert not any(p.is_symlink() for p in WORK.rglob('*'))
    source = json.loads((HERE / 'SOURCE_FREEZE.json').read_bytes())
    assert len(source) == 59 and all(SPEC['capsule_files'][n] == pin for n, pin in source.items())
    expected = json.loads((HERE / 'BASELINE_CASES.json').read_bytes())
    assert sha(HERE / 'BASELINE_CASES.json') == SPEC['baseline_cases_sha256']
    baseline = {tuple(x) for x in expected['original_4010_case_ids']}
    expected_skips = {tuple(x['id']): x['reason'] for x in expected['skips']}
    assert len(baseline) == 4010 and len(expected_skips) == 13
    assert sha(HERE / 'EXPECTED_CASES.json') == SPEC['expected_cases_sha256']
    expected_ids = {tuple(x) for x in json.loads((HERE / 'EXPECTED_CASES.json').read_bytes())['cases']}
    assert len(expected_ids) == SPEC['expected_selected_cases']
    assert sum(x[0] == 'tests.test_plan_calendar_day_count' for x in expected_ids) == 49
    assert sha(HERE / 'TEST_FIXTURE_RESTORE.json') == SPEC['test_fixture_restore_sha256']
    fixtures = json.loads((HERE / 'TEST_FIXTURE_RESTORE.json').read_bytes())
    assert fixtures['status'] == 'PINNED_UNIT_TEST_FIXTURES_RESTORED_NO_MODEL_IMPORT' and len(fixtures['files']) == 14
    assert fixtures['cache_root'] == '/marimo/goal096-native-cpu-fixtures-v1/hub'
    assert all(Path(n).is_relative_to(Path(fixtures['cache_root'])) for n in fixtures['files'])
    fixture_before = {n: sha(n) for n in fixtures['files']}
    assert fixture_before == {n: pin['sha256'] for n, pin in fixtures['files'].items()}
    OUT.mkdir()
    cache = HERE / 'scratch'
    cache.mkdir()
    before = snapshot()
    write('SOURCE_BEFORE.json', before)
    write('FIXTURES_BEFORE.json', fixture_before)
    write('environment.json', dict(python=sys.version, executable=sys.executable,
        packages={n: version(n) for n in ('pytest', 'duckdb', 'numpy', 'pandas', 'xgrammar', 'openai')}))
    argv = [sys.executable, '-B', '-m', 'pytest', '-q', '--basetemp', str(cache / 'pytest-tmp'),
            '--junitxml', str(OUT / 'full.xml'), '-o', 'cache_dir=' + str(cache / 'pytest-cache')]
    child_env = dict(os.environ)
    child_env.pop('PYTHONPATH', None)
    child_env.pop('PYTEST_ADDOPTS', None)
    child_env['HF_HUB_OFFLINE'] = child_env['TRANSFORMERS_OFFLINE'] = '1'
    child_env['HF_HUB_CACHE'] = fixtures['cache_root']
    child_env['PYTHONPYCACHEPREFIX'] = str(cache / 'fresh-pycache')
    assert not Path(child_env['PYTHONPYCACHEPREFIX']).exists()
    with (OUT / 'full.log').open('xb') as log:
        child = subprocess.Popen(argv, cwd=WORK, stdin=subprocess.DEVNULL, stdout=log,
                                 stderr=subprocess.STDOUT, env=child_env, start_new_session=True)
        launch = dict(process(child.pid), supervisor=process(os.getpid()), argv=argv,
                      cwd=str(WORK), started_utc=utc(), source_freeze_sha256=SPEC['source_freeze_sha256'],
                      capsule_inventory_sha256=sha(HERE / 'GATE_INPUTS.json'))
        write('launch.json', launch)
        rc = child.wait()
    after = snapshot()
    fixture_after = {n: sha(n) for n in fixtures['files']}
    write('SOURCE_AFTER.json', after)
    write('FIXTURES_AFTER.json', fixture_after)
    cases = ET.parse(OUT / 'full.xml').findall('.//testcase') if (OUT / 'full.xml').exists() else []
    ids = {case_id(c) for c in cases}
    skips = {case_id(c): c.find('skipped').get('message', '') for c in cases if c.find('skipped') is not None}
    failures = [case_id(c) for c in cases if c.find('failure') is not None]
    errors = [case_id(c) for c in cases if c.find('error') is not None]
    summary = (OUT / 'full.log').read_text(errors='replace')[-5000:]
    deselected_matches = re.findall(r'(\d+) deselected', summary)
    deselected = int(deselected_matches[-1]) if deselected_matches else None
    original_retained = baseline <= ids
    unchanged = before == after == SPEC['capsule_files']
    passed = rc == 0 and cases and not failures and not errors and unchanged and original_retained and skips == expected_skips and deselected == 1 and len(ids) == len(cases) and ids == expected_ids and fixture_before == fixture_after
    result = dict(status='passed' if passed else 'failed', returncode=rc,
                  pid=launch['pid'], proc_start_ticks=launch['proc_start_ticks'],
                  started_utc=launch['started_utc'], finished_utc=utc(),
                  source_freeze_sha256=SPEC['source_freeze_sha256'], selected_cases=len(cases),
                  passed=len(cases) - len(skips) - len(failures) - len(errors), skipped=len(skips),
                  failures=len(failures), errors=len(errors), deselected=deselected,
                  source_before_after_unchanged=unchanged, original_4010_case_ids_preserved=original_retained,
                  exact_13_skip_ids_and_reasons_preserved=skips == expected_skips,
                  exact_candidate_case_ids_preserved=ids == expected_ids,
                  test_fixtures_before_after_unchanged=fixture_before == fixture_after,
                  failed_cases=failures, error_cases=errors)
    write('result.json', result)
    if not passed:
        print(json.dumps(result), flush=True)
        raise SystemExit(1)
    evidence = {name: dict(path=str(OUT / name), sha256=sha(OUT / name)) for name in
                ('launch.json', 'result.json', 'full.log', 'full.xml', 'SOURCE_BEFORE.json', 'SOURCE_AFTER.json')}
    receipt = dict(status='PASS_NATIVE_FULL_CPU_GATE', candidate_name=SPEC['candidate_name'],
                   source_freeze_sha256=SPEC['source_freeze_sha256'], returncode=rc,
                   native_duckdb_version=version('duckdb'), **{k: result[k] for k in
                   ('selected_cases', 'passed', 'skipped', 'failures', 'errors', 'deselected',
                    'source_before_after_unchanged', 'original_4010_case_ids_preserved',
                    'exact_13_skip_ids_and_reasons_preserved')},
                   new_skips_or_assertion_edits=0, evidence=evidence,
                   candidate_commit=SPEC['candidate_commit'], capsule_inventory_sha256=sha(HERE / 'GATE_INPUTS.json'),
                   original_tests_and_support_unchanged=SPEC['original_tests_and_support_unchanged'],
                   baseline_cases_sha256=SPEC['baseline_cases_sha256'], worker_sha256=sha(__file__))
    receipt['exact_candidate_case_ids_preserved'] = True
    receipt['expected_cases_sha256'] = SPEC['expected_cases_sha256']
    receipt['test_fixture_restore_sha256'] = SPEC['test_fixture_restore_sha256']
    receipt['test_fixtures_before_after_unchanged'] = True
    write('FULL_GATE.json', receipt)
    print(json.dumps(receipt), flush=True)


if __name__ == '__main__':
    main()
