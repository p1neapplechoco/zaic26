"""Cold V69 source preparation only; no questions, answers, models or old caches."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys

ROOT = Path('/marimo/PENDING_V69_SOURCE')
BASE = Path('/marimo/goal096-v69-preparation-control-v1')
FREEZE = None
ARCHIVE = None
FULL = None
CONFIG = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
SPECS = {
    'public': dict(split='/marimo/zaic26-v6/data/public_test', work='/marimo/goal096-v69-public14-cold-v1',
        raw='/marimo/goal096-v69-preparation-control-v1/proofs/PUBLIC_RAW.json', raw_sha256='15e676f2697cb236c25a3fd29ac5384f0d2f123d2211cb43f75d88e9aac896dd',
        questions_sha256='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832', businesses=14, raw_files=97, prepared_files=56),
    'train': dict(split='/marimo/goal096-v53-recovery/train30-raw/data/train', work='/marimo/goal096-v69-train30-cold-v1',
        raw='/marimo/goal096-v69-preparation-control-v1/proofs/TRAIN_RAW.json', raw_sha256='a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7',
        questions_sha256='b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1', businesses=30, raw_files=161, prepared_files=120),
}
BINDING = None
EXPECTED60 = '8d416fc18403be6c6d089053fb6178f894e24f7f7f7a6e12bd97b3625d61b7b0'
DEPENDENCIES = '4e722d6c47f88a720ad067c2b88b79cc04d749cdfbad5438cd47225d778f4893'
HASHING = None
sys.dont_write_bytecode = True


def require(value, reason):
    if not value: raise RuntimeError(reason)


def sha(path):
    global HASHING
    path = Path(path); require(path.is_file() and not path.is_symlink(), 'regular pinned input')
    previous, HASHING = HASHING, path.resolve()
    try:
        with path.open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()
    finally: HASHING = previous


def dump(path, value):
    encoded = json.dumps(value, indent=2, allow_nan=False, default=str).encode()
    with Path(path).open('xb') as stream: stream.write(encoded+b'\n')


def state(dataset, phase, **extra):
    path = BASE/(dataset+'-status.json'); temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(dict(phase=phase, updated_utc=datetime.now(timezone.utc).isoformat(), **extra), default=str))
    temporary.replace(path)


def no_question_bodies(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0]))
        if path.name in {'questions.jsonl', 'answers.jsonl', 'examples.jsonl'} and HASHING != path.resolve():
            raise RuntimeError('question/answer/demo body read forbidden')
    if event == 'socket.getaddrinfo' or event == 'socket.connect' and getattr(args[0], 'family', None) != socket.AF_UNIX:
        raise RuntimeError('external network forbidden during source preparation')


def snapshot(root, expected):
    root = Path(root)
    require(not any(p.is_symlink() for p in root.rglob('*')), 'input symlink')
    files = {p.relative_to(root).as_posix(): p for p in root.rglob('*') if p.is_file()}
    require(set(files) == set(expected), 'raw inventory changed before content reads')
    actual = {name: sha(path) for name, path in files.items()}
    require(actual == expected, 'raw inventory or bytes changed')
    return actual


def prepared_snapshot(work):
    return {p.relative_to(work).as_posix(): sha(p) for family in ('db', 'sem', 'metadata')
            for p in (work/family).rglob('*') if p.is_file()}


"""Read-only startup checks and value-free source report for cold SEM38 builds."""

def bind_proofs():
 global ROOT,FREEZE,ARCHIVE,FULL
 binding_path=BASE/'BINDING.json';require(sha(binding_path)==BINDING,'actual cold preparation binding pin');b=json.loads(binding_path.read_bytes())
 require(b['status']=='ACTUAL_V69_COLD_BINDING_AFTER_NATIVE_FULL_GATE' and b['source_commit']=='4d3065b0baa075bb918c85ebcad03f44f7c7697e'
  and b['cache_version']==8 and b['semantic_version']==38 and b['model_calls']==0,'native full gate before cold preparation')
 ROOT=Path(b['source_root']);FREEZE=b['source_freeze_sha256'];ARCHIVE=b['archive_sha256'];FULL=b['full_gate_sha256']
 freeze_path=Path(b['source_freeze_path']);require(sha(freeze_path)==FREEZE,'actual V69 source freeze')
 source=json.loads(freeze_path.read_bytes());expected_path=BASE/'proofs/SOURCE_EXPECTED60.json';require(sha(expected_path)==EXPECTED60,'reviewed exact V69 source60 proof')
 require(source==json.loads(expected_path.read_bytes()) and len(source)==60 and all(sha(ROOT/n)==pin for n,pin in source.items()),'exact reviewed V69 source bytes')
 actual={p.relative_to(ROOT).as_posix() for p in (ROOT/'src').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
 require(actual==set(source),'complete60 source inventory')
 full_path=Path(b['full_gate_path']);require(sha(full_path)==FULL,'actual native V69 full gate pin');full=json.loads(full_path.read_bytes())
 require(full['status']=='PASS_NATIVE_FULL_CPU_GATE' and full['candidate_name']=='V69-thinking-budget' and full['source_freeze_sha256']==FREEZE
  and type(full['returncode']) is int and full['returncode']==0 and full['native_duckdb_version']=='1.5.4'
  and full['failures']==full['errors']==0 and full['source_before_after_unchanged'] is True
  and full.get('candidate_commit')=='4d3065b0baa075bb918c85ebcad03f44f7c7697e'
  and (full.get('selected_cases'),full.get('passed'),full.get('skipped'),full.get('deselected'))==(4521,4508,13,1),'native full gate before cold preparation')
 archive_path=Path(b['archive_path']);require(sha(archive_path)==ARCHIVE=='08701975ba38216f9fb64f40194898167deb795f8694298c38e8aacbf838542b','actual V69 source/archive pin')
 config_path=Path(b['config_path']);require(sha(config_path)==CONFIG,'unchanged public config')
 deps_path=BASE/'proofs/PREPARATION_DEPENDENCIES.json';require(sha(deps_path)==DEPENDENCIES,'reviewed new27 dependencies')
 deps=json.loads(deps_path.read_bytes());require(len(deps)==27 and all(source[n]==pin for n,pin in deps.items()),'new preparation dependency closure')
 return source,freeze_path,full_path,archive_path,deps_path,deps,{binding_path:BINDING,expected_path:EXPECTED60,config_path:CONFIG}

def source_report(work,businesses):
 report={}
 for business in businesses:
  raw=json.loads((work/'db'/(business+'.meta.json')).read_bytes());sem=json.loads((work/'sem'/(business+'.semantic.json')).read_bytes())
  require(sem['version']==38 and sem['status']=='ok','fresh successful SEM38 profile required')
  roles={}
  for table in sem['roles'].values():
   for role in table.values():roles[role]=roles.get(role,0)+1
  tables=[t for t in raw['tables'] if t['name']!='calendar'];profile=sem['profile'];capabilities={}
  for name,value in profile.get('capabilities',{}).items():
   capabilities[name]={'status':value.get('status')}
   for key in ('rows','valid_rows'):
    if type(value.get(key)) is int:capabilities[name][key]=value[key]
  report[business]=dict(raw_tables=len(tables),raw_rows=sum(t['rows'] for t in tables),source_identities=len(raw.get('source_identities',[])),unmatched_declared_sources=len(raw.get('unmatched_declared_sources',[])),semantic_version=38,semantic_status=sem['status'],checks=len(sem['checks']),passed_checks=sum(c['passed'] is True for c in sem['checks']),role_counts=roles,capabilities=capabilities,source_errors=len(profile.get('source_errors',[])),metadata_conflicts=len(profile.get('metadata_conflicts',[])))
 return report


def main(dataset):
    spec = SPECS[dataset]; split, work = Path(spec['split']), Path(spec['work'])
    require(not work.exists() and not work.is_symlink(), 'new cold WORK required; never adopt or resume')
    require(BINDING is not None, 'native full gate before cold preparation; binding pending')
    sys.addaudithook(no_question_bodies)
    source,freeze_path,full_path,archive_path,deps_path,deps,proof_pins = bind_proofs()
    raw_path = Path(spec['raw']); require(sha(raw_path) == spec['raw_sha256'], 'raw manifest pin')
    raw = json.loads(raw_path.read_bytes())
    expected = raw['public_test'] if dataset == 'public' else {n: row['sha256'] for n, row in raw['files'].items()}
    expected = dict(expected); expected['questions.jsonl'] = spec['questions_sha256']
    require(len(expected) == spec['raw_files'] and 'answers.jsonl' not in expected, 'raw source population')
    before = snapshot(split, expected)
    businesses = sorted(p.name for p in (split/'data').iterdir() if p.is_dir())
    require(len(businesses) == spec['businesses'], 'complete business population')
    if dataset == 'train': require(businesses == raw['businesses'], 'TRAIN30 manifest membership')
    from importlib.metadata import version
    require(version('duckdb') == '1.5.4', 'native DuckDB1.5.4 required')
    require(not any(n == 'src' or n.startswith('src.') for n in sys.modules), 'fresh child source imports')
    sys.path.insert(0, str(ROOT)); sys.pycache_prefix = str(BASE/(dataset+'-unused-bytecode'))
    require(not Path(sys.pycache_prefix).exists(), 'fresh source bytecode namespace')
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1')
    import src
    from src.agent.llm import LLMClient
    def no_model(*args, **kwargs): raise RuntimeError('model construction forbidden')
    LLMClient.__init__ = no_model
    from src.plan.submit import prepare, DATA_VERSION
    require(Path(src.__file__).resolve().parent == ROOT/'src' and DATA_VERSION == '8:38', 'selected CACHE8 SEM38 source')
    state(dataset, 'cold_preparing_sources', businesses=len(businesses), model_calls=0, question_payloads_decoded=0)
    databases, failed = prepare(split, businesses, work, llm=None)
    prepared = prepared_snapshot(work)
    require(not failed and set(databases) == set(businesses) and len(prepared) == spec['prepared_files'], 'preparation incomplete')
    require(not any((work/'metadata').rglob('*.json')), 'no model metadata cards')
    ready_path = BASE/'readiness.py'
    require(sha(ready_path) == 'b2acd3fdf0728f2821b14d3f823140ddaef702efa5a715c09966e8536da31366', 'SEM38 readonly readiness helper')
    ready_spec = importlib.util.spec_from_file_location('v56_source_readiness', ready_path)
    ready = importlib.util.module_from_spec(ready_spec); ready_spec.loader.exec_module(ready)
    readiness = ready.validate_prepared(split, work, businesses)
    require(set(readiness) == set(businesses) and prepared_snapshot(work) == prepared, 'readiness changed or omitted context')
    require(snapshot(split, expected) == before and all(sha(ROOT/n) == pin for n, pin in source.items()), 'source/raw changed during preparation')
    require(sha(freeze_path) == FREEZE and sha(full_path) == FULL and sha(archive_path) == ARCHIVE
        and sha(raw_path) == spec['raw_sha256'] and sha(deps_path) == DEPENDENCIES and all(sha(p)==pin for p,pin in proof_pins.items()), 'proof bytes changed')
    report_path = work/'SOURCE_REPORT.json'; dump(report_path, source_report(work,businesses))
    require(prepared_snapshot(work) == prepared, 'source report must not mutate prepared artifacts')
    receipt = dict(status='native_'+dataset+'_sources_prepared_no_inference', source_freeze_sha256=FREEZE,
        source_archive_sha256=ARCHIVE, full_gate_sha256=FULL, config_sha256=CONFIG,
        raw_inputs_sha256=expected, raw_manifest_sha256=spec['raw_sha256'], businesses=businesses,
        databases={b: str(p) for b, p in databases.items()}, readiness={b: str(p) for b, p in readiness.items()},
        failed=failed, prepared_files=prepared, preparation_dependencies=deps, source_before_after_unchanged=True,
        raw_before_after_unchanged=True, cold=True, old_cache_adopted=False, preparation_llm_calls=0,
        metadata_cards_supplied=False, model_calls=0, question_payloads_decoded=0, reference_files_opened=0,
        cache_version=8, semantic_version=38, source_report_sha256=sha(report_path), duckdb_version=version('duckdb'), worker_sha256=sha(__file__))
    dump(work/'PREPARATION.json', receipt)
    state(dataset, 'complete', businesses=len(businesses), prepared_artifacts=len(prepared), model_calls=0,
        preparation_receipt_sha256=sha(work/'PREPARATION.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('dataset', choices=SPECS)
    parser.add_argument('--binding-sha256', required=True)
    args = parser.parse_args()
    BINDING = args.binding_sha256
    try: main(args.dataset)
    except Exception as error:
        state(args.dataset, 'failed', error_type=type(error).__name__)
        raise
