"""Cold V56 source preparation only; no questions, answers, models or old caches."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys

ROOT = Path('/marimo/zaic26-v56-grounding')
BASE = Path('/marimo/goal096-v56-preparation-control-v1')
FREEZE = '20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
ARCHIVE = '9e1dc5c58e42c03d86679a590b0ec71fdf372c03f9d0f0ab29595449eb2f3afa'
FULL = '92d2ffabeb6317d0f13691e4bec666a0d7937717f8dfa0a776030b3e042be5a0'
CONFIG = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
SPECS = {
    'public': dict(split='/marimo/zaic26-v6/data/public_test', work='/marimo/goal096-v56-public14-cold-v1',
        raw='/marimo/goal096-v53-recovery/raw-input-freeze.json', raw_sha256='15e676f2697cb236c25a3fd29ac5384f0d2f123d2211cb43f75d88e9aac896dd',
        questions_sha256='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832', businesses=14, raw_files=97, prepared_files=56),
    'train': dict(split='/marimo/goal096-v53-recovery/train30-raw/data/train', work='/marimo/goal096-v56-train30-cold-v1',
        raw='/marimo/goal096-v54-dev24-bank/proofs/raw30-manifest.json', raw_sha256='a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7',
        questions_sha256='b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1', businesses=30, raw_files=161, prepared_files=120),
}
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


def main(dataset):
    spec = SPECS[dataset]; split, work = Path(spec['split']), Path(spec['work'])
    require(not work.exists() and not work.is_symlink(), 'new cold WORK required; never adopt or resume')
    sys.addaudithook(no_question_bodies)
    freeze_path = ROOT/'research/v56-goal/source-freeze.json'
    require(sha(freeze_path) == FREEZE, 'V56 source freeze pin')
    source = json.loads(freeze_path.read_bytes())
    require(len(source) == 232 and sum(n.startswith('src/') for n in source) == 59, 'complete V56 source closure')
    require(all(sha(ROOT/n) == pin for n, pin in source.items()), 'frozen source bytes')
    full_path = BASE/'proofs/VERIFICATION.json'; require(sha(full_path) == FULL, 'actual full gate proof')
    full = json.loads(full_path.read_bytes())
    require(full['source_freeze_sha256'] == FREEZE and full['archive_sha256'] == ARCHIVE
        and full['full']['returncode'] == full['full']['failures'] == full['full']['errors'] == 0, 'full source gate PASS required')
    archive_path = BASE/'proofs/candidate-v56-grounding.tar.xz'; require(sha(archive_path) == ARCHIVE, 'actual source archive pin')
    require(sha(ROOT/'research/v56-goal/candidate-config.json') == CONFIG, 'unchanged config')
    deps_path = BASE/'proofs/PREPARATION_DEPENDENCIES.json'
    require(sha(deps_path) == '2ad2e7734396794236974c0e9e9efcb63177630b1aa21d63f87f15d46fcbec42', 'exact preparation dependency proof file')
    deps = json.loads(deps_path.read_bytes())
    require(len(deps) == 27 and all(source.get(n) == pin for n, pin in deps.items()), 'exact V56 preparation dependency bytes')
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
    require(Path(src.__file__).resolve().parent == ROOT/'src' and DATA_VERSION == '8:36', 'selected CACHE8 SEM36 source')
    state(dataset, 'cold_preparing_sources', businesses=len(businesses), model_calls=0, question_payloads_decoded=0)
    databases, failed = prepare(split, businesses, work, llm=None)
    prepared = prepared_snapshot(work)
    require(not failed and set(databases) == set(businesses) and len(prepared) == spec['prepared_files'], 'preparation incomplete')
    require(not any((work/'metadata').rglob('*.json')), 'no model metadata cards')
    ready_path = ROOT/'research/v45-goal/runner_readiness.py'
    ready_spec = importlib.util.spec_from_file_location('v56_source_readiness', ready_path)
    ready = importlib.util.module_from_spec(ready_spec); ready_spec.loader.exec_module(ready)
    readiness = ready.validate_prepared(split, work, businesses)
    require(set(readiness) == set(businesses) and prepared_snapshot(work) == prepared, 'readiness changed or omitted context')
    require(snapshot(split, expected) == before and all(sha(ROOT/n) == pin for n, pin in source.items()), 'source/raw changed during preparation')
    require(sha(freeze_path) == FREEZE and sha(full_path) == FULL and sha(archive_path) == ARCHIVE
        and sha(raw_path) == spec['raw_sha256'] and sha(deps_path) == '2ad2e7734396794236974c0e9e9efcb63177630b1aa21d63f87f15d46fcbec42', 'proof bytes changed')
    receipt = dict(status='native_'+dataset+'_sources_prepared_no_inference', source_freeze_sha256=FREEZE,
        source_archive_sha256=ARCHIVE, full_gate_sha256=FULL, config_sha256=CONFIG,
        raw_inputs_sha256=expected, raw_manifest_sha256=spec['raw_sha256'], businesses=businesses,
        databases={b: str(p) for b, p in databases.items()}, readiness={b: str(p) for b, p in readiness.items()},
        failed=failed, prepared_files=prepared, preparation_dependencies=deps, source_before_after_unchanged=True,
        raw_before_after_unchanged=True, cold=True, old_cache_adopted=False, preparation_llm_calls=0,
        metadata_cards_supplied=False, model_calls=0, question_payloads_decoded=0, reference_files_opened=0,
        cache_version=8, semantic_version=36, duckdb_version=version('duckdb'), worker_sha256=sha(__file__))
    dump(work/'PREPARATION.json', receipt)
    state(dataset, 'complete', businesses=len(businesses), prepared_artifacts=len(prepared), model_calls=0,
        preparation_receipt_sha256=sha(work/'PREPARATION.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('dataset', choices=SPECS)
    args = parser.parse_args()
    try: main(args.dataset)
    except Exception as error:
        state(args.dataset, 'failed', error_type=type(error).__name__)
        raise
